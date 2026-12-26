"""Reproduce the Railway environment with synthetic values and no network calls."""

import os
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.dialog import Dialog
from app.main import create_app
from app.store import Store

LIVE = {
    "MODE": "live",
    "APP_ENV": "production",
    "ENABLE_SALES": "no",
    "BOT_TOKEN": "fixture-bot",
    "MARKETAPP_TOKEN": "fixture-provider",
    "ADMIN_ID": "123",
    "SUPPORT_USERNAME": "@test_support",
    "APP_URL": "https://test-gifts.up.railway.app/",
    "WEB_URL": "",
    "OPERATOR_WALLET": "0:" + "2" * 64,
    "STARS_PER_TON": "100",
    "UZS_PER_TON": "20000",
    "MAX_RENT_NANO": "2000000000",
    "MAX_EXTRA_NANO": "100000000",
}


class StartupTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ, LIVE | {"DB_FILE": directory + "/orders.db"}, clear=True
            )
        )

    def test_railway_launch_with_at_username(self):
        app = create_app()
        cfg = app.state.store.cfg
        self.assertEqual(cfg.support, "test_support")
        self.assertFalse(cfg.can_buy(cfg.admin))
        self.assertEqual(cfg.gateways(), [])
        with TestClient(app, base_url=cfg.url) as client:
            health = client.get("http://healthcheck.railway.app/health")
            self.assertEqual(health.status_code, 200)
            self.assertEqual(health.json(), {"ok": True, "mode": "live"})
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/v1/me").status_code, 401)
            self.assertEqual(client.get("https://other.example/").status_code, 403)
            self.assertEqual(
                client.get("http://test-gifts.up.railway.app/").status_code, 403
            )

    def test_bot_help_adds_only_one_at_sign(self):
        bot = Mock()
        Dialog(bot, Store(Settings()), None, 381).command("/help")
        text = bot.call.call_args.kwargs["text"]
        self.assertIn("@test_support", text)
        self.assertNotIn("@@", text)

    def test_support_forms_and_invalid_inputs(self):
        for name in ("test_support", " @test_support ", "@Test_Support"):
            with self.subTest(name=name):
                cfg = replace(Settings(), support=name)
                cfg.check()
                self.assertEqual(cfg.support, name.strip().removeprefix("@"))
        for name in ("", "@", "@@test_support", "@ab", "test/support", "a" * 33):
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValueError, "SUPPORT_USERNAME"),
            ):
                replace(Settings(), support=name).check()

    def test_railway_hostname_and_pilot_spacing(self):
        os.environ.update(APP_URL=" Test-Gifts.up.railway.app/ ", PILOT_IDS="123, 456")
        cfg = Settings()
        cfg.check()
        self.assertEqual(cfg.url, "https://test-gifts.up.railway.app")
        self.assertEqual(cfg.pilot, "123,456")
        self.assertFalse(cfg.can_buy(456))
        for url in (
            "http://example.org",
            "https://example.org/path",
            "https://example.org@evil.com",
        ):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "APP_URL"):
                replace(cfg, url=url).check()
        for ids in ("123, *", "1 23", "123,,456", " * "):
            with self.subTest(ids=ids), self.assertRaisesRegex(ValueError, "PILOT_IDS"):
                replace(cfg, pilot=ids).check()

    def test_configuration_errors_name_fields_and_never_echo_values(self):
        os.environ.update(
            OPERATOR_WALLET="invalid-private-value",
            SUPPORT_USERNAME="@a",
            MAX_RENT_NANO="0",
            UZS_PER_TON="0",
        )
        with self.assertRaises(ValueError) as failure:
            create_app()
        message = str(failure.exception)
        for key in (
            "OPERATOR_WALLET",
            "SUPPORT_USERNAME",
            "MAX_RENT_NANO",
            "UZS_PER_TON",
        ):
            self.assertIn(key, message)
        for value in (
            "invalid-private-value",
            "@a",
            LIVE["BOT_TOKEN"],
            LIVE["MARKETAPP_TOKEN"],
        ):
            self.assertNotIn(value, message)

    def test_invalid_number_is_redacted(self):
        os.environ["ADMIN_ID"] = "not-a-number-should-not-appear"
        with self.assertRaisesRegex(ValueError, "ADMIN_ID") as failure:
            Settings().check()
        self.assertNotIn(os.environ["ADMIN_ID"], str(failure.exception))

    def test_live_still_requires_credentials_rates_limits_and_separate_web_origin(self):
        for field in (
            "ADMIN_ID",
            "BOT_TOKEN",
            "MARKETAPP_TOKEN",
            "APP_URL",
            "OPERATOR_WALLET",
            "STARS_PER_TON",
            "UZS_PER_TON",
            "MAX_RENT_NANO",
            "MAX_EXTRA_NANO",
        ):
            with (
                self.subTest(field=field),
                patch.dict(os.environ, {field: ""}),
                self.assertRaisesRegex(ValueError, field),
            ):
                Settings().check()
        with (
            patch.dict(os.environ, {"WEB_URL": LIVE["APP_URL"]}),
            self.assertRaisesRegex(ValueError, "WEB_URL"),
        ):
            Settings().check()
        with patch.dict(os.environ, {"MODE": "demo"}), self.assertRaises(ValueError):
            create_app()
