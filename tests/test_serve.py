import unittest
from types import SimpleNamespace

from app.serve import background, environment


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
