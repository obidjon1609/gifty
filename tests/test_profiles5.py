"""Limits and customer consent with a local clock and fake external identities."""

import json
import unittest
from unittest.mock import patch

import fixture
import httpx
import test_gifty as old

from app import profiles
from app.provider import Market, Problem

U = old.USER
CONSENT = {"consent": True}


class Profiles(unittest.TestCase):
    def setUp(self):
        f = self.f = fixture.Sandbox()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.book()
        self.assertTrue(f.settle(f.oid))
        f.activate(f.oid)
        self.db = f.db
        self.now = old.CLOCK() + 1
        timer = patch("app.profiles.time.time", side_effect=lambda: self.now)
        timer.start()
        self.addCleanup(timer.stop)
        self.sent = []
        self.answers = []

    def provider(self, req):
        ref = dict(req.url.params) if req.method == "GET" else json.loads(req.content)
        self.sent.append((req.url.path, ref))
        if not self.answers:
            return httpx.Response(
                200, json={"status": "waiting", "link": "https://t.me/oauth?mock"}
            )
        return self.answers.pop(0)

    def session(self, uid=U, op="connect"):
        return profiles.session(
            self.db, Market(self.f.cfg, httpx.MockTransport(self.provider)), uid, op
        )

    def extra(self, uid):
        # Independent active mock orders, no sharing of wallet or profile identity.
        with self.db.db() as c:
            c.execute(
                """insert into orders(id,uid,item,status,end,gift,days,total,created,expires,idem)
                select ?,?,?,status,end,gift,days,total,created,expires,idem from orders where id=?""",
                (str(uid), uid, "0:" + format(uid, "064x"), self.f.oid),
            )

    def test_no_consent_no_connection_or_display_and_no_other_customer(self):
        f = self.f
        connect = "/v1/profile/connect"
        display = "/v1/orders/" + f.oid + "/display"
        for body in (
            {},
            {"consent": False},
            {"consent": True, "customer_id": "another"},
            {"consent": 1},
        ):
            for path in (connect, display):
                self.assertEqual(
                    f.web.post(path, json=body, headers=f.headers()).status_code, 422
                )
        self.assertEqual(
            f.web.post(display, json=CONSENT, headers=f.headers(77)).status_code, 404
        )
        self.assertEqual(
            f.web.post(display, json=CONSENT, headers=f.headers()).status_code, 403
        )
        self.assertFalse(any("/tg/" in p for p in f.calls))
        self.extra(77)
        self.session()
        self.session(77)
        self.answers = [
            httpx.Response(200, json={"status": "confirmed", "telegram": {"id": U}})
        ]
        with self.assertRaises(Problem) as bad:
            self.session(77, "status")
        self.assertEqual(bad.exception.code, 403)
        self.assertEqual(
            [x[1] for x in self.sent],
            [
                {"customer_id": "unit:381"},
                {"customer_id": "unit:77"},
                {"customer_id": "unit:77"},
            ],
        )
        self.answers = [
            httpx.Response(200, json={"status": "confirmed", "telegram": {"id": U}})
        ]
        self.assertEqual(self.session(U, "status")["status"], "confirmed")
        with self.db.db() as c:
            self.assertEqual(
                dict(c.execute("select uid,state from profiles")),
                {77: "closed", U: "confirmed"},
            )
            self.assertFalse(any("oauth" in x for x in c.iterdump()))

    def test_wait_consumed_refresh_confirmed_and_status_interval(self):
        self.session()
        self.answers = [
            httpx.Response(200, json={"status": "consumed"}),
            httpx.Response(
                200, json={"status": "refresh", "link": "https://t.me/oauth?new"}
            ),
            httpx.Response(200, json={"status": "confirmed", "telegram": {"id": U}}),
        ]
        self.assertEqual(self.session(U, "status")["status"], "consumed")
        with self.assertRaises(Problem) as blocked:
            self.session(U, "status")
        self.assertEqual(blocked.exception.code, 429)
        self.now += 90
        self.assertEqual(self.session(U, "status")["link"], "https://t.me/oauth?new")
        self.now += 2
        self.assertEqual(self.session(U, "status")["status"], "confirmed")
        with self.db.db() as c:
            self.assertEqual(
                c.execute("select attempts from profiles").fetchone()[0], 0
            )
            self.assertEqual(
                c.execute(
                    "select count(*) from permits where kind='connect'"
                ).fetchone()[0],
                0,
            )

    def test_repeated_link_and_five_unconfirmed_per_token(self):
        self.session()
        self.session()
        for uid in range(41, 46):
            self.extra(uid)
        for uid in range(41, 45):
            self.session(uid)
        with self.assertRaises(Problem) as limit:
            self.session(45)
        self.assertEqual(limit.exception.retry, 600)
        self.now += 601
        self.assertEqual(self.session(45)["status"], "waiting")

    def test_cooldowns_and_400_stops_polling(self):
        for wait in [120, 300, 900, 1800, 3600]:
            self.session()
            self.answers = [
                httpx.Response(400, json={"detail": "Login declined in Telegram."})
            ]
            with self.assertRaises(Problem):
                self.session(U, "status")
            before = len(self.sent)
            with self.assertRaises(Problem):
                self.session(U, "status")
            with self.assertRaises(Problem) as blocked:
                self.session()
            self.assertEqual(blocked.exception.retry, wait)
            self.assertEqual(len(self.sent), before)
            self.now += wait

    def test_unused_link_timeout_and_single_refresh(self):
        self.session()
        self.now += 120
        with self.assertRaises(Problem) as expiry:
            self.session(U, "status")
        self.assertEqual(expiry.exception.code, 400)
        self.session()
        for state in ("consumed", "refresh", "consumed"):
            payload = {"status": state}
            if state == "refresh":
                payload["link"] = "https://t.me/oauth?new"
            self.answers = [httpx.Response(200, json=payload)]
            self.now += 2
            self.session(U, "status")
        self.now += 91
        with self.assertRaises(Problem) as expiry:
            self.session(U, "status")
        self.assertEqual(expiry.exception.code, 400)

    def test_retry_after_global_and_customer_limited(self):
        self.extra(41)
        self.answers = [httpx.Response(503, headers={"Retry-After": "83"})]
        for uid in [U, 41]:
            with self.assertRaises(Problem) as throttle:
                self.session(uid)
            self.assertEqual(throttle.exception.retry, 83)
        self.assertEqual(len(self.sent), 1)
        self.now += 84
        self.answers = [
            httpx.Response(
                429,
                headers={"Retry-After": "45"},
                json={"detail": "Too many connection attempts for this customer."},
            )
        ]
        for _ in range(2):
            with self.assertRaises(Problem) as throttle:
                self.session(U)
            self.assertEqual(throttle.exception.retry, 45)
        self.assertEqual(self.session(41)["status"], "waiting")
        self.assertEqual(len(self.sent), 3)

    def test_display_retry_limit_and_duplicate_consent(self):
        f = self.f
        path = "/v1/orders/" + f.oid + "/display"
        self.session()

        def send():
            return f.web.post(path, json=CONSENT, headers=f.headers())

        original = f.market.client
        attempts = []

        def proxy(req):
            if req.url.path.endswith("/display/"):
                attempts.append(json.loads(req.content))
                return httpx.Response(503, headers={"Retry-After": "4"})
            return f.provider(req)

        with patch.object(
            f.market,
            "client",
            httpx.Client(
                base_url=original.base_url,
                headers=original.headers,
                transport=httpx.MockTransport(proxy),
            ),
        ):
            for _ in range(3):
                self.assertEqual(send().headers["retry-after"], "4")
                self.assertEqual(send().status_code, 429)
                self.now += 5
            last = send()
            self.assertEqual(last.status_code, 429)
            self.assertGreater(int(last.headers["retry-after"]), 3500)
        self.assertEqual(attempts, [{"customer_id": "unit:381"}] * 3)
        self.now += 3601
        self.assertEqual(send().json()["status"], "shown")
        self.assertEqual(send().status_code, 409)

    def test_expired_session_requires_fresh_login(self):
        f = self.f
        self.session()
        original = f.market.client

        def proxy(req):
            if req.url.path.endswith("/display/"):
                return httpx.Response(
                    400,
                    json={
                        "detail": "Telegram session expired. Connect Telegram again."
                    },
                )
            return f.provider(req)

        with patch.object(
            f.market,
            "client",
            httpx.Client(
                base_url=original.base_url,
                headers=original.headers,
                transport=httpx.MockTransport(proxy),
            ),
        ):
            path = "/v1/orders/" + f.oid + "/display"
            self.assertEqual(
                f.web.post(path, json=CONSENT, headers=f.headers()).status_code, 400
            )
            self.assertEqual(
                f.web.post(path, json=CONSENT, headers=f.headers()).status_code, 403
            )
        self.now += 3 * old.DAY
        self.assertEqual(f.db.get(f.oid)["status"], "finished")
        self.assertEqual(
            f.web.post(path, json=CONSENT, headers=f.headers()).status_code, 409
        )
