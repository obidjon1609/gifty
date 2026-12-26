import hashlib
import time
import unittest
from dataclasses import replace
from unittest.mock import patch

import jwt
import test_gifty as old
from api_client import TestClient
from cryptography.hazmat.primitives.asymmetric import rsa

from app.bot import monitor
from app.main import create_app
from app.web_login import ISSUER


class V2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        f = self.f = old.Suite()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.cfg = replace(
            f.cfg,
            web_url="https://shop.example.org",
            client_id="123",
            click_id="12345",
            click_service="4567",
            click_secret="fixture",
            payme_id="merchant",
            payme_key="fixture",
            fee_uzs=0,
        )
        self.api = create_app(self.cfg, f.market, f.tg, f.reader)
        self.web = TestClient(
            self.api, base_url=self.cfg.web_url, headers={"origin": self.cfg.web_url}
        )
        self.mini = TestClient(self.api, base_url=self.cfg.url, headers=f.headers())
        self.demo = TestClient(
            create_app(old.Settings(mode="demo", sales=False, db=f.cfg.db + ".demo"))
        )
        self.idem = {"Idempotency-Key": "request-foobar-001"}

    def login(self, bad=False, uid=old.USER):
        nonce = self.web.get("/v1/web/login").json()["nonce"]
        claims = {
            "iss": ISSUER,
            "aud": self.cfg.client_id,
            "sub": "tguser",
            "iat": old.CLOCK(),
            "exp": old.CLOCK() + 60,
            "id": uid,
            "nonce": "invalid" if bad else nonce,
        }
        token = jwt.encode(claims, self.key, algorithm="RS256")
        with patch("app.web_login.KEYS.get_signing_key_from_jwt") as keys:
            keys.return_value.key = self.key.public_key()
            res = self.web.post("/v1/web/login", json={"id_token": token})
            self.assertEqual(res.status_code, 401 if bad else 200, res.text)
            self.assertEqual(
                self.web.post("/v1/web/login", json={"id_token": token}).status_code,
                401,
            )

    def reserve(self, method=None):
        self.login()
        self.web.get("/v1/gifts").raise_for_status()
        data = {"item": old.ITEM, "days": 2, "total": 4000}
        if method:
            data["method"] = method
        res = self.web.post("/v1/orders", json=data, headers=self.idem)
        self.assertEqual(res.status_code, 200, res.text)
        r = res.json()
        self.assertEqual(r["method"], method or "click")
        self.assertEqual(r["currency"], "UZS")
        self.assertEqual(r["status"], "reserved")
        self.oid = r["id"]
        self.assertEqual(
            self.web.post("/v1/orders", json=data, headers=self.idem).json()["id"],
            self.oid,
        )
        self.assertEqual(self.mini.get("/v1/orders").json()[0]["invoice"], None)
        return r

    def status(self):
        return self.web.get("/v1/orders").json()[0]["status"]

    def test_discounts_and_rounding(self):
        g = self.demo.get("/v1/gifts").json()["items"][0]
        for d, p, n in [
            (1, 0, 10000),
            (15, 0, 150000),
            (16, 15, 136000),
            (25, 15, 212500),
            (26, 20, 208000),
            (50, 20, 400000),
            (51, 25, 382500),
        ]:
            x = self.demo.post("/v1/quote", json={"item": g["id"], "days": d}).json()[
                "prices"
            ]
            self.assertEqual((x["UZS"]["discount_percent"], x["UZS"]["total"]), (p, n))
            self.assertEqual(x["XTR"]["discount_percent"], p)
        self.assertEqual(x["XTR"]["total"], 1339)
        self.assertEqual(
            self.demo.post("/v1/quote", json={"item": g["id"], "days": 91}).status_code,
            422,
        )
        data = {"item": g["id"], "days": 51, "total": 382499}
        self.assertEqual(
            self.demo.post("/v1/orders", headers=self.idem, json=data).status_code, 409
        )
        data.update(total=382500)
        r = self.demo.post("/v1/orders", headers=self.idem, json=data).json()
        self.assertEqual((r["method"], r["breakdown"]["discount"]), ("click", 127500))

    def test_filters(self):
        params = {
            "gift_type": "Plush Pepe",
            "model": "Emerald Plush",
            "backdrop": "Electric Indigo",
            "pattern": "High Heels",
            "days": 51,
            "min_uzs": 9900,
            "max_uzs": 10000,
        }
        r = self.demo.get("/v1/gifts", params=params).json()
        self.assertEqual([g["id"] for g in r["items"]], ["PlushPepe-22"])
        self.assertIn("Pumpkin", r["facets"]["model"])
        self.assertEqual(
            self.demo.get("/v1/gifts/PlushPepe-22").json()["symbol"], "High Heels"
        )
        self.assertEqual(
            self.demo.get("/v1/gifts", params=params | {"max_uzs": 9999}).json()[
                "items"
            ],
            [],
        )
        self.assertEqual(
            self.demo.get("/v1/gifts", params=params | {"min_uzs": 10001}).status_code,
            422,
        )
        self.assertEqual(
            self.demo.get("/v1/gifts", params=params | {"symbol": "Fake"}).status_code,
            422,
        )

    def test_provider_fields_and_missing_traits(self):
        self.assertIsNone(self.mini.get("/v1/gifts").json()["items"][0]["model"])
        self.f.raw["attributes"] = [
            {"trait_type": k, "value": v}
            for k, v in [("Model", "Ice"), ("Backdrop", "Blue"), ("Symbol", "Snow")]
        ]
        r = self.mini.get(
            "/v1/gifts", params={"pattern": "Snow", "backdrop": "Blue", "model": "Ice"}
        ).json()
        g = r["items"][0]
        self.assertEqual(
            [
                g[k]
                for k in (
                    "gift_type",
                    "serial",
                    "model",
                    "backdrop",
                    "pattern",
                    "symbol",
                )
            ],
            ["Star Box", "12", "Ice", "Blue", "Snow", "Snow"],
        )
        self.assertEqual(g["source"], "marketapp")
        self.assertNotIn("daily_uzs", g)
        self.assertEqual(self.f.db.cached(old.ITEM)["daily_uzs"], 2000)

    def test_web_login_admin_account_is_never_mini_app_admin(self):
        self.login(uid=old.ADMIN)
        self.assertFalse(self.web.get("/v1/me").json()["admin"])
        for path in self.api.openapi()["paths"]:
            if path.startswith("/v1/operator/"):
                target = path.format(oid="o", ref=1, category="gifts")
                for verb in ("get", "post"):
                    if verb in self.api.openapi()["paths"][path]:
                        self.assertEqual(
                            self.web.request(verb, target).status_code, 403, target
                        )
        self.assertEqual(
            self.web.get("/v1/me", headers=self.f.headers(old.ADMIN)).status_code, 403
        )
        self.assertEqual(
            self.web.post(
                "/v1/auth/telegram",
                headers={"X-Telegram-Init-Data": self.f.init_data(old.ADMIN)},
            ).status_code,
            403,
        )

    def test_origin_and_channels(self):
        self.assertEqual(
            self.web.get("/v1/me", headers=self.f.headers()).status_code, 401
        )
        self.login(True)
        self.login()
        self.assertEqual(self.mini.get("/v1/me").json()["methods"], ["stars"])
        self.assertEqual(self.web.get("/v1/me").json()["methods"], ["click", "payme"])
        self.assertEqual(
            self.web.post(
                "/v1/orders", headers=self.idem, json=self.f.order | {"method": "stars"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.mini.post(
                "/v1/orders", json=self.f.order | {"method": "payme"}
            ).status_code,
            403,
        )
        self.assertEqual(self.mini.post("/payments/click").status_code, 404)
        self.assertEqual(self.mini.post("/payments/payme").status_code, 404)
        self.assertEqual(
            self.web.post(
                "/v1/web/logout", headers={"origin": self.cfg.url}
            ).status_code,
            403,
        )
        self.assertEqual(self.web.post("/v1/web/logout").status_code, 200)
        self.assertEqual(self.web.get("/v1/me").status_code, 401)

    def click(self, ref="", amount="4000.00", err="0", secret=None):
        tx = "512345"
        action = "1" if ref else "0"
        stamp = "2026-12-25 10:00:00"
        service = self.cfg.click_service
        msg = (
            tx
            + service
            + (secret or self.cfg.click_secret)
            + self.oid
            + str(ref)
            + amount
            + action
            + stamp
        )
        fields = {
            "click_trans_id": tx,
            "service_id": service,
            "merchant_trans_id": self.oid,
            "amount": amount,
            "action": action,
            "sign_time": stamp,
            "error": err,
            "sign_string": hashlib.md5(msg.encode(), usedforsecurity=False).hexdigest(),
        }
        if ref:
            fields["merchant_prepare_id"] = str(ref)
        return self.web.post("/payments/click", data=fields).json()

    def test_click_prepare_complete(self):
        r = self.reserve()
        self.assertIn("my.click.uz", r["invoice"])
        self.web.get("/?orders=1")
        self.assertEqual(self.click(secret="wrong")["error"], -1)
        self.assertEqual(self.click(amount="1.00")["error"], -2)
        self.assertEqual(self.status(), "reserved")
        ref = self.click()["merchant_prepare_id"]
        self.assertEqual(self.click()["merchant_prepare_id"], ref)
        self.assertEqual(self.click(ref + 1)["error"], -6)
        self.assertEqual(self.click(ref, amount="3999.99")["error"], -2)
        self.assertEqual(self.status(), "checkout")
        self.assertEqual(self.click(ref)["error"], 0)
        self.assertEqual(self.status(), "paid")
        self.assertEqual(self.click(ref)["error"], -4)
        self.assertEqual(
            self.mini.post(
                "/v1/operator/" + self.oid + "/refund",
                headers=self.f.headers(old.ADMIN),
            ).status_code,
            409,
        )
        monitor(self.api.state.store, self.f.market, self.f.tg)
        monitor(self.api.state.store, self.f.market, self.f.tg)
        self.assertEqual(self.f.calls.count("sendMessage"), 1)
        self.assertEqual(
            self.mini.post(
                "/v1/operator/" + self.oid + "/prepare",
                headers=self.f.headers(old.ADMIN),
            ).status_code,
            200,
        )
        self.assertEqual(self.status(), "signing")

    def test_click_cancel(self):
        self.reserve("click")
        ref = self.click()["merchant_prepare_id"]
        self.assertEqual(self.click(ref, err="-1")["error"], -9)
        self.assertEqual(self.status(), "cancelled")
        self.assertEqual(self.click(ref)["error"], -9)

    def payme(self, method, **changes):
        x = {
            "id": "a" * 24,
            "time": int(time.time() * 1000),
            "account": {"order_id": self.oid},
            "amount": 400000,
        }
        return self.web.post(
            "/payments/payme",
            auth=(self.cfg.payme_login, self.cfg.payme_key),
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": x | changes},
        ).json()

    def test_payme_all_six_methods(self):
        r = self.reserve("payme")
        self.assertIn("checkout.paycom.uz", r["invoice"])
        self.assertEqual(
            self.web.post("/payments/payme", json={}).json()["error"]["code"], -32504
        )
        self.assertEqual(self.click()["error"], -5)
        self.assertEqual(
            self.payme("CheckPerformTransaction", amount=4000)["error"]["code"], -31001
        )
        self.assertTrue(self.payme("CheckPerformTransaction")["result"]["allow"])
        a = self.payme("CreateTransaction")
        self.assertEqual(a["result"]["state"], 1)
        self.assertEqual(self.payme("CreateTransaction"), a)
        self.assertEqual(
            self.payme("CreateTransaction", id="b" * 24)["error"]["code"], -31008
        )
        self.assertEqual(self.status(), "checkout")
        b = self.payme("PerformTransaction")
        self.assertEqual(b["result"]["state"], 2)
        self.assertEqual(self.payme("PerformTransaction"), b)
        self.assertEqual(self.status(), "paid")
        self.assertEqual(self.payme("CheckTransaction")["result"]["state"], 2)
        rows = self.payme(
            "GetStatement", **{"from": 0, "to": (old.CLOCK() + 10) * 1000}
        )["result"]["transactions"]
        self.assertEqual([p["amount"] for p in rows], [400000])
        self.assertEqual(
            self.payme("CancelTransaction", reason=5)["result"]["state"], -2
        )
        self.assertEqual(self.status(), "refunded")
        self.assertEqual(self.payme("PerformTransaction")["error"]["code"], -31008)

    def test_expiry(self):
        self.reserve("payme")
        self.payme("CreateTransaction")
        with self.api.state.store.db() as c:
            c.execute("update orders set expires=0")
        self.assertEqual(self.payme("PerformTransaction")["error"]["code"], -31008)
        self.assertEqual(self.status(), "expired")
        self.assertEqual(self.payme("CheckTransaction")["result"]["reason"], 4)

    def test_payme_through_rental_and_display(self):
        self.reserve("payme")
        self.payme("CreateTransaction")
        self.payme("PerformTransaction")
        path = "/v1/operator/" + self.oid
        admin = self.f.headers(old.ADMIN)
        self.assertEqual(
            self.mini.post(path + "/prepare", headers=admin).status_code, 200
        )
        self.assertEqual(
            self.payme("CancelTransaction", reason=5)["error"]["code"], -31007
        )
        self.f.evidence(self.oid, self.mini)
        self.f.rented = [
            dict(self.f.raw, duration=2 * old.DAY, end_time=old.CLOCK() + 2 * old.DAY)
        ]
        self.assertEqual(
            self.mini.post(path + "/reconcile", headers=admin).json()["status"],
            "active",
        )
        self.assertEqual(
            self.web.post("/v1/profile/connect", json={"consent": True}).json()[
                "status"
            ],
            "waiting",
        )
        self.assertEqual(
            self.web.post(
                "/v1/orders/" + self.oid + "/display", json={"consent": True}
            ).json()["status"],
            "shown",
        )
        self.assertEqual(self.mini.get("/v1/orders").json()[0]["status"], "shown")

    def test_tariff_and_separate_service_fee(self):
        from app.pricing import quote

        cfg = replace(self.cfg, fee_uzs=2700, fee=4)
        g = {"daily_uzs": 10000, "daily_xtr": 35, "min": 1, "max": 90}
        self.assertEqual(quote(g, 51, "UZS", cfg)["total"], 385200)
        self.assertEqual(quote(g, 51, "XTR", cfg)["total"], 1343)
        sample = self.demo.get("/v1/gifts?sort_by=price_per_day").json()["items"]
        prices = [g["daily_uzs"] for g in sample]
        self.assertEqual(prices, sorted(prices))
        r = self.demo.post(
            "/v1/quote?currency=UZS", json={"item": sample[0]["id"], "days": 1}
        )
        self.assertEqual(list(r.json()["prices"]), ["UZS"])
        self.assertEqual(self.demo.get("/v1/gifts?max_xtr=1").json()["items"], [])
