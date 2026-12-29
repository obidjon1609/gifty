import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace

import httpx

from app.config import Settings
from app.provider import Problem
from app.serve import background, environment
from app.telegram import Telegram


class ServeTests(unittest.TestCase):
    def test_processes_follow_mode_and_transport(self):
        for mode, transport, expected in (
            ("live", "polling", ["app.bot", "app.worker"]),
            ("live", "webhook", ["app.worker"]),
            ("demo", "polling", []),
        ):
            with self.subTest(mode=mode, transport=transport):
                cfg = SimpleNamespace(mode=mode, transport=transport)
                self.assertEqual(background(cfg), expected)

    def test_proxy_is_trusted_only_on_railway_and_never_overrides(self):
        self.assertNotIn("FORWARDED_ALLOW_IPS", environment({}))
        railway = {"RAILWAY_ENVIRONMENT_ID": "x"}
        self.assertEqual(environment(railway)["FORWARDED_ALLOW_IPS"], "*")
        chosen = railway | {"FORWARDED_ALLOW_IPS": "10.0.0.1"}
        self.assertEqual(environment(chosen)["FORWARDED_ALLOW_IPS"], "10.0.0.1")


class TelegramErrorTests(unittest.TestCase):
    def test_token_is_trimmed(self):
        self.assertEqual(Settings(token=' "123:abc"\n').token, "123:abc")

    def test_rejection_logs_the_code_without_the_token(self):
        def reply(request):
            return httpx.Response(401, json={"ok": False, "error_code": 401})

        tg = Telegram(Settings(token="123:secret"), httpx.MockTransport(reply))
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(Problem):
            tg.call("getWebhookInfo")
        self.assertIn("getWebhookInfo | xato=401", out.getvalue())
        self.assertNotIn("secret", out.getvalue())
