import hashlib
import hmac
import json
import tempfile
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from unittest.mock import patch
from urllib.parse import urlencode

import httpx
import trace_sample
from api_client import TestClient

from app.bot import handle
from app.config import DAY, Settings
from app.main import create_app
from app.provider import Market, Problem
from app.telegram import Telegram

USER = 381
ADMIN = 123
ITEM = "0:" + "1" * 64


def CLOCK():
    return int(time.time())


class Suite(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = Settings(
            mode="live",
            db=tmp.name + "/test.db",
            token="bot-fixture",
            url="https://example.org",
            provider="fixture",
            admin=ADMIN,
            wallet="0:" + "2" * 64,
            support="test_support",
            rate=100,
            uzs_rate=20000,
            fee=2,
            overhead=100000000,
            sales=True,
            pilot="381",
            max_nano=2000000000,
            namespace="unit",
        )
        self.calls = []
        self.rented = []
        self.owner = USER
        self.value = "204000000"
        self.raw = {
            "nft_address": ITEM,
            "is_sellable_during_rent": False,
            "nft_name": "Star Box #12",
            "min_duration": DAY,
            "max_duration": DAY * 10,
            "price_per_day": "100000000",
            "attributes": [],
            "owner": "0:" + "7" * 64,
            "listed_at": None,
            "discount_per_day": 0,
        }
        self.market = Market(self.cfg, httpx.MockTransport(self.provider))
        self.tg = Telegram(self.cfg, httpx.MockTransport(self.telegram))
        self.reader = trace_sample.Reader()
        self.web = TestClient(create_app(self.cfg, self.market, self.tg, self.reader))
        self.db = self.web.app.state.store
        self.order = {"item": ITEM, "days": 2, "total": 22}

    def provider(self, req):
        self.assertEqual(req.headers["Authorization"], "fixture")
        path = req.url.path
        self.calls.append(path)
        if path.endswith("/gifts/"):
            self.assertEqual(req.url.params.get("include_sellable"), "false")
            body = {
                "items": [self.raw, dict(self.raw, is_sellable_during_rent=True)],
                "cursor": None,
            }
        elif path.endswith("/pay/"):
            self.assertEqual(
                json.loads(req.content),
                {
                    "duration": 2 * DAY,
                    "price_per_day": "100000000",
                    "sale_during_rent": False,
                },
            )
            body = {
                "transaction": {
                    "validUntil": CLOCK() + 120,
                    "messages": [
                        {"address": ITEM, "amount": self.value, "payload": None}
                    ],
                }
            }
        elif path.endswith("/my-rented/"):
            body = {"items": self.rented, "cursor": None}
        elif path.endswith("/tg/connect/"):
            self.assertEqual(json.loads(req.content), {"customer_id": "unit:381"})
            body = {"status": "waiting", "link": "https://t.me/oauth?fixture"}
        elif path.endswith("/tg/status/"):
            self.assertEqual(req.url.params["customer_id"], "unit:381")
            body = {"status": "confirmed", "telegram": {"id": self.owner}}
        elif path.endswith("/display/"):
            self.assertEqual(json.loads(req.content), {"customer_id": "unit:381"})
            body = {
                "status": "ok",
                "slug": "StarBox-12",
                "displayed": "fixture",
                "message": "OK",
            }
        else:
            raise AssertionError(path)
        return httpx.Response(200, json=body)

    def telegram(self, req):
        method = req.url.path.rsplit("/", 1)[-1]
        self.calls.append(method)
        if method == "createInvoiceLink":
            x = json.loads(req.content)
            self.assertEqual(x["prices"], [{"label": "Ijara", "amount": 22}])
            self.assertEqual(x["currency"], "XTR")
        return httpx.Response(
            200,
            json={
                "ok": True,
                "result": "https://t.me/$example"
                if method == "createInvoiceLink"
                else True,
            },
        )

    def init_data(self, uid=USER, age=0):
        fields = {
            "auth_date": str(CLOCK() - age),
            "user": json.dumps({"id": uid}),
            "query_id": uuid.uuid4().hex,
        }
        s = "\n".join(k + "=" + fields[k] for k in sorted(fields))
        secret = hmac.digest(b"WebAppData", self.cfg.token.encode(), "sha256")
        fields["hash"] = hmac.new(secret, s.encode(), hashlib.sha256).hexdigest()
        return urlencode(fields)

    def headers(self, uid=USER, age=0, key="request00001"):
        data = self.init_data(uid, age)
        response = self.web.post(
            "/v1/auth/telegram", headers={"X-Telegram-Init-Data": data}
        )
        if age:
            self.assertEqual(response.status_code, 401)
            return {"X-Telegram-Init-Data": data}
        self.assertEqual(response.status_code, 200, response.text)
        return {
            "Authorization": "Bearer " + response.json()["access_token"],
            "Idempotency-Key": key,
        }

    def book(self):
        r = self.web.get("/v1/gifts", headers=self.headers())
        self.assertEqual(len(r.json()["items"]), 1)
        res = self.web.post("/v1/orders", headers=self.headers(), json=self.order)
        self.assertEqual(res.status_code, 200, res.text)
        self.oid = res.json()["id"]
        self.q = {
            "id": "checkout1",
            "currency": "XTR",
            "total_amount": 22,
            "invoice_payload": self.oid,
        }
        self.q["from"] = {"id": USER}
        self.payment = {
            "currency": "XTR",
            "total_amount": 22,
            "invoice_payload": self.oid,
            "telegram_payment_charge_id": "abc",
        }
        return res.json()

    def operator(self, op, who=ADMIN):
        return self.web.post(
            "/v1/operator/" + self.oid + "/" + op, headers=self.headers(who), json={}
        )

    def paid(self):
        self.book()
        handle({"pre_checkout_query": self.q}, self.tg, self.db, self.market)
        update = {
            "message": {
                "chat": {"type": "private", "id": USER},
                "from": {"id": USER},
                "successful_payment": self.payment,
            }
        }
        handle(update, self.tg, self.db)
        handle(update, self.tg, self.db)
        self.assertEqual(self.db.get(self.oid)["status"], "paid")
        self.assertEqual(self.calls.count("sendMessage"), 2)

    def evidence(self, oid=None, web=None):
        oid = oid or self.oid
        self.reader.rows["traces/" + trace_sample.HASH] = trace_sample.transfer(
            self.cfg.wallet, ITEM, int(self.value)
        )
        res = (web or self.web).post(
            "/v1/operator/" + oid + "/proof",
            json={"tx_hash": trace_sample.HASH},
            headers=self.headers(ADMIN),
        )
        self.assertEqual(res.status_code, 200, res.text)

    def active(self):
        self.paid()
        self.assertEqual(self.operator("prepare").status_code, 200)
        self.assertEqual(self.operator("reconcile").json()["status"], "signing")
        self.rented = [dict(self.raw, duration=DAY * 2, end_time=CLOCK() + DAY * 2)]
        self.assertEqual(self.operator("reconcile").json()["status"], "signing")
        self.evidence()
        self.assertEqual(self.operator("reconcile").json()["status"], "active")

    def test_live_user_proof_and_expiry(self):
        self.assertEqual(self.web.get("/v1/orders").status_code, 401)
        self.assertEqual(
            self.web.get("/v1/orders", headers=self.headers(age=4000)).status_code, 401
        )
        bad = {"X-Telegram-Init-Data": self.init_data() + "&hash=no"}
        self.assertEqual(self.web.get("/v1/orders", headers=bad).status_code, 401)
        self.assertEqual(
            self.web.get("/v1/operator/orders", headers=self.headers()).status_code, 403
        )
        self.assertNotIn(
            "operator_wallet",
            {
                k: v
                for k, v in self.web.get("/v1/me", headers=self.headers())
                .json()
                .items()
                if v
            },
        )
        self.assertEqual(
            self.web.post("/v1/demo/reset", headers=self.headers()).status_code, 404
        )

    def test_catalog_quotes_rules(self):
        self.web.get("/v1/gifts", headers=self.headers())
        for fields in [
            {"total": 1},
            {"days": 11, "total": 112},
            {"days": 1.2},
            {"uid": ADMIN},
            {"nano": 1},
        ]:
            res = self.web.post(
                "/v1/orders", json=self.order | fields, headers=self.headers()
            )
            self.assertIn(res.status_code, [409, 422])
        self.assertNotIn("createInvoiceLink", self.calls)

    def test_concurrent_reservations(self):
        # Exercise 12 eligible customers. Ineligible customers are checked separately.
        self.db.cfg = replace(self.cfg, pilot=",".join(str(i) for i in range(1, 13)))
        self.db.catalog(self.market)

        def attempt(i):
            try:
                self.db.reserve(i + 1, ITEM, 2, "x" * 15, 22)
                return 1
            except Problem:
                return 0

        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(sum(pool.map(attempt, range(12))), 1)

    def test_same_request_one_invoice(self):
        self.book()
        res = self.web.post("/v1/orders", headers=self.headers(), json=self.order)
        self.assertEqual(res.json()["id"], self.oid)
        self.assertEqual(self.calls.count("createInvoiceLink"), 1)
        self.assertEqual(
            self.web.post(
                "/v1/orders",
                headers=self.headers(),
                json=dict(self.order, days=3, total=32),
            ).status_code,
            409,
        )

    def test_confirmation_and_isolation(self):
        self.book()
        self.assertEqual(self.operator("prepare").status_code, 409)
        self.assertEqual(self.operator("prepare", USER).status_code, 403)
        self.assertEqual(self.web.get("/v1/orders", headers=self.headers(2)).json(), [])
        self.assertEqual(
            self.web.post(
                "/v1/orders/" + self.oid + "/cancel", headers=self.headers(2)
            ).status_code,
            404,
        )
        for bad in [{"currency": "USD"}, {"total_amount": 1}, {"from": {"id": 888}}]:
            self.assertFalse(self.db.checkout(self.q | bad))
        self.assertTrue(self.db.checkout(self.q))
        self.assertFalse(self.db.checkout(dict(self.q, id="other")))
        self.assertEqual(
            self.db.payment(USER, dict(self.payment, total_amount=1)), "review"
        )
        self.assertEqual(self.operator("prepare").status_code, 409)
        self.assertFalse(any(p.endswith("/pay/") for p in self.calls))

    def test_end_to_end_account_binding(self):
        self.active()
        self.assertEqual(
            self.web.post(
                "/v1/profile/connect", headers=self.headers(), json={"consent": True}
            ).json()["status"],
            "waiting",
        )
        path = "/v1/orders/" + self.oid + "/display"
        self.assertEqual(
            self.web.post(path, headers=self.headers(900)).status_code, 404
        )
        self.owner = 1234
        self.assertEqual(
            self.web.post(
                path, headers=self.headers(), json={"consent": True}
            ).status_code,
            403,
        )
        self.assertFalse(any(p.endswith("/display/") for p in self.calls))
        self.owner = USER
        self.assertEqual(
            self.web.post(
                "/v1/profile/connect", headers=self.headers(), json={"consent": True}
            ).status_code,
            429,
        )
        with patch("app.profiles.time.time", return_value=CLOCK() + 123):
            self.web.post(
                "/v1/profile/connect", headers=self.headers(), json={"consent": True}
            ).raise_for_status()
        self.assertEqual(
            self.web.post(path, headers=self.headers(), json={"consent": True}).json()[
                "status"
            ],
            "shown",
        )
        self.assertEqual(
            self.web.post(
                path, headers=self.headers(), json={"consent": True}
            ).status_code,
            409,
        )
        self.assertEqual(self.operator("refund").status_code, 409)
        with patch("app.store.now", return_value=CLOCK() + 3 * DAY):
            self.assertEqual(self.db.get(self.oid)["status"], "finished")

    def test_expired_reservation(self):
        self.book()
        with patch("app.store.now", return_value=CLOCK() + 601):
            self.assertFalse(self.db.checkout(self.q))
            self.assertEqual(self.db.get(self.oid)["status"], "expired")

    def test_wrong_provider_duration_not_active(self):
        self.paid()
        self.operator("prepare")
        self.rented = [dict(self.raw, duration=DAY, end_time=CLOCK() + DAY)]
        self.assertEqual(self.operator("reconcile").json()["status"], "review")

    def test_reject_unbounded_operator_amount(self):
        self.paid()
        self.value = "50000000000"
        self.assertEqual(self.operator("prepare").status_code, 409)
        self.assertEqual(self.db.get(self.oid)["status"], "paid")

    def test_signed_is_not_active_or_refundable(self):
        self.paid()
        tx = self.operator("prepare").json()
        self.assertEqual(tx["from"], self.cfg.wallet)
        self.assertEqual(self.operator("prepare").status_code, 409)
        self.assertEqual(self.operator("refund").status_code, 409)
        self.assertEqual(self.operator("reconcile").json()["status"], "signing")
        self.assertEqual(
            self.web.post(
                "/v1/profile/connect", headers=self.headers(), json={"consent": True}
            ).status_code,
            409,
        )

    def test_refund_once(self):
        self.paid()
        self.assertEqual(self.operator("refund").json()["status"], "refunded")
        self.assertEqual(self.operator("refund").status_code, 409)
        self.assertEqual(self.calls.count("refundStarPayment"), 1)

    def test_local_app(self):
        cfg = Settings(mode="demo", sales=False, db=self.cfg.db + ".demo")
        web = TestClient(create_app(cfg))
        for url in [
            "/",
            "/assets/gifts/PlushPepe-22.png",
            "/assets/app.js",
            "/assets/logo.png",
            "/health",
            "/docs",
            "/openapi.json",
        ]:
            self.assertEqual(web.get(url).status_code, 200, url)
        g = web.get("/v1/gifts").json()["items"][0]
        row = web.post(
            "/v1/orders",
            json={
                "item": g["id"],
                "days": 3,
                "total": 3 * g["daily"],
                "method": "stars",
            },
            headers={"Idempotency-Key": "abcdef123456"},
        ).json()
        self.assertEqual(
            web.post("/v1/orders/" + row["id"] + "/demo").json()["status"], "active"
        )
        self.assertEqual(
            web.post("/v1/orders/" + row["id"] + "/display").json()["status"], "shown"
        )
        self.assertEqual(web.post("/v1/demo/reset").status_code, 200)
        self.assertEqual(web.get("/v1/orders").json(), [])

    def test_sales_off(self):
        cfg = replace(self.cfg, sales=False)
        web = TestClient(create_app(cfg, self.market, self.tg))
        self.assertEqual(
            web.post("/v1/orders", headers=self.headers(), json=self.order).status_code,
            403,
        )

    def test_pilot_blocks_unapproved_user(self):
        self.assertFalse(
            self.web.get("/v1/me", headers=self.headers(999)).json()["sales"]
        )
        self.assertEqual(
            self.web.post(
                "/v1/orders", headers=self.headers(999), json=self.order
            ).status_code,
            403,
        )

    def test_provider_throttle_respected(self):
        def unavailable(_):
            return httpx.Response(503, headers={"Retry-After": "42"})

        provider = Market(self.cfg, httpx.MockTransport(unavailable))
        with self.assertRaises(Problem) as exc:
            provider.account(USER, "connect")
        self.assertEqual(exc.exception.retry, 42)

    def test_untrusted_oauth_url_not_forwarded(self):
        def bad(_):
            return httpx.Response(
                200, json={"status": "waiting", "link": "https://example.org/oauth"}
            )

        with self.assertRaises(Problem):
            Market(self.cfg, httpx.MockTransport(bad)).account(USER, "connect")

    def test_bot_launch_and_support(self):
        sent = []

        def handler(req):
            sent.append(json.loads(req.content))
            return httpx.Response(200, json={"ok": True, "result": {}})

        tg = Telegram(self.cfg, httpx.MockTransport(handler))
        for command in ("/start", "/orders", "/terms", "/paysupport"):
            handle(
                {
                    "message": {
                        "chat": {"type": "private", "id": USER},
                        "from": {"id": USER},
                        "text": command,
                    }
                },
                tg,
                self.db,
            )
        self.assertEqual(len(sent), 4)
        self.assertEqual(
            sent[0]["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"],
            self.cfg.url,
        )
        self.assertIn(self.cfg.support, sent[3]["text"])

    def test_no_environment_mix(self):
        with self.assertRaises(RuntimeError):
            create_app(Settings(mode="demo", db=self.cfg.db))


if __name__ == "__main__":
    unittest.main()
