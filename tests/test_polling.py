"""Exercise the production poller with local Bot API replies and an isolated DB."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import httpx

from app import bot
from app.config import Settings
from app.store import Store
from app.telegram import Telegram


class EndOfScript(Exception):
    pass


def ok(result):
    return httpx.Response(200, json={"ok": True, "result": result})


def rejected(status, **extra):
    return httpx.Response(
        status,
        json={
            "ok": False,
            "error_code": status,
            "description": "private details",
            **extra,
        },
    )


class PollingTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.cfg = Settings(
            mode="live",
            token="  123:fixture-token\n",
            db=folder + "/db",
            url="https://example.org",
            support="test_support",
            admin=123,
            rate=100,
            uzs_rate=20000,
            max_nano=2000000000,
        )
        self.db = Store(self.cfg)
        self.calls = []
        self.sleeps = []
        self.output = io.StringIO()

    def run_script(self, *replies):
        responses = iter(replies)

        def mock(request):
            method = request.url.path.rsplit("/", 1)[-1]
            self.assertEqual(request.url.path, "/bot123:fixture-token/" + method)
            self.calls.append((method, json.loads(request.content)))
            item = next(responses, None)
            if item is None:
                raise EndOfScript
            if isinstance(item, Exception):
                raise item
            return item

        tg = Telegram(self.cfg, httpx.MockTransport(mock))
        with (
            tg.http,
            redirect_stdout(self.output),
            patch.object(bot.time, "sleep", side_effect=self.sleeps.append),
            self.assertRaises(EndOfScript),
        ):
            bot.poll(tg, self.db, None)
        self.log = self.output.getvalue()
        for private in ("fixture-token", "private details", "secret.invalid"):
            self.assertNotIn(private, self.log)
        return [method for method, _ in self.calls]

    def test_transient_boot_failure_recovers_and_answers_start(self):
        start = {
            "update_id": 37,
            "message": {
                "from": {"id": 381},
                "chat": {"id": 381, "type": "private"},
                "text": "/start",
            },
        }
        # Run the real chat handler synchronously so the test sees the reply.
        with patch.object(
            bot._chats[381 % 4], "submit", side_effect=lambda f, *a: f(*a)
        ):
            methods = self.run_script(
                httpx.ReadTimeout("private details"),
                httpx.Response(502, text="bad gateway"),
                ok({"url": ""}),
                ok([start]),
                rejected(404),
                ok(True),
                httpx.ConnectError("private details"),
                ok([]),
            )
        self.assertEqual(
            methods,
            ["getWebhookInfo"] * 3
            + [
                "getUpdates",
                "sendRichMessage",
                "sendMessage",
                "getUpdates",
                "getUpdates",
                "getUpdates",
            ],
        )
        self.assertEqual(self.sleeps, [2, 4, 2])
        self.assertIn("Gifty", self.calls[5][1]["text"])
        self.assertEqual(self.calls[5][1]["chat_id"], 381)
        self.assertEqual(
            [b["offset"] for m, b in self.calls if m == "getUpdates"], [0, 38, 38, 38]
        )
        with self.db.db() as c:
            self.assertEqual(c.execute("select offset from poll").fetchone()[0], 38)
        self.assertEqual(self.log.count("getUpdates OK"), 2)

    def test_webhook_is_not_removed_and_polling_waits(self):
        methods = self.run_script(
            ok({"url": "https://secret.invalid/path"}), ok({"url": ""}), ok([])
        )
        self.assertEqual(
            methods, ["getWebhookInfo", "getWebhookInfo", "getUpdates", "getUpdates"]
        )
        self.assertEqual(self.sleeps, [60])
        self.assertIn("Webhook faol", self.log)

    def test_conflict_rechecks_webhook_and_keeps_saved_offset(self):
        with self.db.db() as c:
            c.execute("insert into poll values(1,123)")
        methods = self.run_script(
            ok({"url": ""}),
            rejected(409),
            ok({"url": "https://secret.invalid/"}),
            ok({"url": ""}),
            ok([]),
        )
        self.assertEqual(
            methods,
            [
                "getWebhookInfo",
                "getUpdates",
                "getWebhookInfo",
                "getWebhookInfo",
                "getUpdates",
                "getUpdates",
            ],
        )
        self.assertEqual(
            [b["offset"] for m, b in self.calls if m == "getUpdates"], [123, 123, 123]
        )
        self.assertEqual(self.sleeps, [10, 60])
        self.assertIn("409", self.log)

    def test_auth_and_rate_limits_do_not_restart_or_leak(self):
        methods = self.run_script(
            rejected(401),
            rejected(404),
            rejected(429, parameters={"retry_after": 95}),
            ok({"url": ""}),
            ok([]),
        )
        self.assertEqual(methods, ["getWebhookInfo"] * 4 + ["getUpdates"] * 2)
        self.assertEqual(self.sleeps, [60, 60, 95])
        self.assertIn("BOT_TOKEN", self.log)
        self.assertIn("429", self.log)
        self.assertIn("getUpdates OK", self.log)

    def test_invalid_replies_fail_closed_with_bounded_backoff(self):
        methods = self.run_script(
            ok({}),
            ok(None),
            ok({"url": ""}),
            ok({}),
            ok([None]),
            ok([{}]),
            rejected(429, parameters="unexpected"),
            httpx.Response(500),
            ok([]),
        )
        self.assertEqual(methods, ["getWebhookInfo"] * 3 + ["getUpdates"] * 7)
        self.assertEqual(self.sleeps, [2, 4, 8, 16, 32, 60, 60])
        self.assertEqual(self.log.count("getUpdates OK"), 1)
