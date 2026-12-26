"""Black-box HTTP controls. No service endpoints or secrets are used."""

import hashlib
import hmac
import json
import os
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from unittest.mock import patch
from urllib.parse import urlencode

import fixture
import test_gifty as old
from fastapi.testclient import TestClient

from app import access, bot, webhook
from app.config import Settings
from app.main import create_app

USER, ADMIN, OTHER = old.USER, old.ADMIN, 382
HEAD = "X-Telegram-Init-Data"
AUTH = access.EXCHANGE
OP = "/v1/operator/"
ORDER = "/v1/orders"
CONSENT = {"consent": True}


def signed(token, uid=USER, **extra):
    values = {
        "auth_date": str(int(time.time())),
        "query_id": uuid.uuid4().hex,
        "user": json.dumps({"id": uid}),
    }
    values.update(extra)
    check = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    return urlencode(
        values | {"hash": hmac.new(key, check.encode(), hashlib.sha256).hexdigest()}
    )


def rid(headers):
    return headers | {"X-Request-ID": uuid.uuid4().hex}


class Security(unittest.TestCase):
    def setUp(self):
        f = self.f = fixture.Sandbox()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.cfg = replace(f.cfg, pilot="*")
        self.client = self.make(self.cfg)

    def make(self, cfg):
        f = self.f
        c = TestClient(create_app(cfg, f.market, f.tg, f.reader), base_url=cfg.url)
        self.addCleanup(c.close)
        return c

    def launch(self, data):
        return self.client.post(AUTH, headers={HEAD: data})

    def login(self, uid=USER):
        res = self.launch(signed(self.cfg.token, uid))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers["cache-control"], "no-store")
        return {"Authorization": "Bearer " + res.json()["access_token"]}

    def test_forged_init_data_and_malformed_signed_claims(self):
        good = signed(self.cfg.token)
        for invalid in (
            "",
            good[:-1] + ("a" if good[-1] != "a" else "b"),
            good.replace(str(USER) + "%7D", str(ADMIN) + "%7D"),
            signed("different-mock-bot"),
            good + "&hash=bad",
            good + "&user=bad",
            good + "&%75ser=x",
            good + "&field=%WW",
            good + "&field=%FF",
            signed(self.cfg.token, user='{"id":381,"id":123}'),
            signed(self.cfg.token, user="[]"),
            signed(self.cfg.token, True),
            signed(self.cfg.token, 0),
            signed(self.cfg.token, -5),
            signed(self.cfg.token, 2**53),
            signed(self.cfg.token, "123"),
            signed(self.cfg.token, user='{"id":381,"is_bot":true}'),
            signed(self.cfg.token, query_id="x\nuser=123"),
            "x" * 8200,
        ):
            response = self.launch(invalid)
            self.assertEqual(response.status_code, 401)
            self.assertNotIn("access_token", response.text)
            if invalid:
                self.assertNotIn(invalid, response.text)
        self.assertEqual(
            self.client.post(AUTH, headers=[(HEAD, good), (HEAD, good)]).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                AUTH, headers={HEAD: good}, json={"admin": True}
            ).status_code,
            422,
        )
        self.assertEqual(self.client.get(ORDER, headers={HEAD: good}).status_code, 401)
        self.assertEqual(self.launch(good).status_code, 200)

    def test_auth_date_boundaries_and_telegram_signature_field(self):
        t = int(time.time())
        with patch("app.telegram.time.time", return_value=t):
            for age, expected in [
                (0, 200),
                (299, 200),
                (300, 401),
                (3600, 401),
                (-30, 200),
                (-31, 401),
            ]:
                res = self.launch(
                    signed(
                        self.cfg.token, auth_date=str(t - age), signature="signed-field"
                    )
                )
                self.assertEqual(res.status_code, expected)
            for stamp in ("", str(t) + ".0", "+" + str(t), " " + str(t), "9" * 18):
                self.assertEqual(
                    self.launch(signed(self.cfg.token, auth_date=stamp)).status_code,
                    401,
                )
            good = signed(self.cfg.token, signature="A")
            self.assertEqual(
                self.launch(good.replace("signature=A", "signature=B")).status_code, 401
            )

    def test_launch_replay_concurrent_reordered_and_persistent(self):
        raw = signed(self.cfg.token)
        reordered = "&".join(reversed(raw.replace("%7B", "%7b").split("&")))
        with ThreadPoolExecutor(6) as pool:
            statuses = list(
                pool.map(lambda x: self.launch(x).status_code, [raw, reordered] * 3)
            )
        self.assertEqual(sorted(statuses), [200] + [409] * 5)
        other = self.make(self.cfg)
        self.assertEqual(other.post(AUTH, headers={HEAD: reordered}).status_code, 409)
        with self.f.db.db() as c:
            self.assertEqual(
                c.execute("select count(*) from mini_session").fetchone()[0], 1
            )
            self.assertNotIn(raw, "\n".join(c.iterdump()))

    def test_session_expiry_revocation_role_rotation_and_no_plaintext(self):
        user = self.login()
        admin = self.login(ADMIN)
        with self.f.db.db() as c:
            dump = "\n".join(c.iterdump())
            self.assertNotIn(admin["Authorization"][7:], dump)
            self.assertNotIn(user["Authorization"][7:], dump)
        for h in (
            {},
            {"Authorization": user["Authorization"] + "1"},
            {"Authorization": "Bearer unavailable"},
        ):
            self.assertEqual(self.client.get(ORDER, headers=h).status_code, 401)
        rotated = self.make(replace(self.cfg, admin=USER))
        for h in (admin, user):
            self.assertEqual(rotated.get(OP + "panel", headers=h).status_code, 401)
        self.assertEqual(self.client.get(OP + "panel", headers=admin).status_code, 200)
        with patch("app.access.time.time", return_value=time.time() + 901):
            self.assertEqual(
                self.client.get(OP + "panel", headers=admin).status_code, 401
            )
            self.assertEqual(self.client.get(ORDER, headers=user).status_code, 200)
        with patch("app.access.time.time", return_value=time.time() + 3601):
            self.assertEqual(self.client.get(ORDER, headers=user).status_code, 401)
        self.assertEqual(
            self.client.post("/v1/auth/logout", headers=rid(user)).status_code, 200
        )
        self.assertEqual(self.client.get(ORDER, headers=user).status_code, 401)

    def test_host_transport_origin_mixed_channels_and_no_leaks(self):
        h = self.login()
        for bad, status in [
            ({"Host": "wrong.example"}, 403),
            ({"Origin": "https://other.invalid"}, 403),
            ({"Sec-Fetch-Site": "cross-site"}, 403),
            ({HEAD: "bad"}, 401),
            ({"Cookie": "__Host-gifty=mock"}, 401),
        ]:
            self.assertEqual(
                self.client.get(ORDER, headers=h | bad).status_code, status
            )
        self.assertEqual(
            self.client.get(
                self.cfg.url.replace("https:", "http:") + ORDER,
                headers=h | {"X-Forwarded-Proto": "https"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(ORDER, headers=list(h.items()) * 2).status_code, 400
        )
        response = self.client.post(
            ORDER, headers=rid(h), json={"customer_id": "must-never-reflect"}
        )
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("must-never-reflect", response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_no_production_bypass_or_remote_demo(self):
        h = self.login(ADMIN)
        for name in (*access.HINTS, "X-Demo-ID"):
            for base in [{}, h]:
                self.assertEqual(
                    self.client.get(
                        OP + "panel", headers=base | {name: str(ADMIN)}
                    ).status_code,
                    401,
                )
        for path in ("/v1/demo/reset", ORDER + "/a/demo", "/sandbox/bot"):
            self.assertEqual(self.client.post(path, headers=rid(h)).status_code, 404)
        demo = Settings(mode="demo", db=self.cfg.db + ".local")
        for cfg in (
            replace(self.cfg, mode=""),
            replace(self.cfg, mode="dev"),
            replace(self.cfg, telegram_test=True),
            replace(self.cfg, mode="demo", sales=False),
            replace(self.cfg, token=""),
            replace(self.cfg, admin=True),
        ):
            with self.assertRaises(ValueError):
                cfg.check()
        with (
            patch.dict(os.environ, {"APP_ENV": "production"}),
            self.assertRaises(ValueError),
        ):
            demo.check()
        with (
            patch.dict(os.environ, {"DEV_BYPASS": "true"}),
            self.assertRaises(ValueError),
        ):
            self.cfg.check()
        demo_app = create_app(demo)
        for remote, host, hints in [
            ("192.0.2.1", "127.0.0.1", {}),
            ("127.0.0.1", "example.org", {}),
            ("127.0.0.1", "localhost", {"X-Forwarded-For": "127.0.0.1"}),
        ]:
            with TestClient(
                demo_app, base_url="http://" + host, client=(remote, 3456)
            ) as local:
                self.assertEqual(local.get(ORDER, headers=hints).status_code, 403)

    def test_two_customers_orders_and_swapped_cancel_ids(self):
        f = self.f
        f.book()
        a, b, op = self.login(), self.login(OTHER), self.login(ADMIN)
        path = ORDER + "/" + f.oid
        for h in (b, op):
            self.assertEqual(self.client.get(ORDER, headers=h).json(), [])
            self.assertEqual(self.client.get(path, headers=h).status_code, 404)
            self.assertEqual(
                self.client.post(path + "/cancel", headers=rid(h)).status_code, 404
            )
            self.assertEqual(
                self.client.post(
                    path + "/display", headers=rid(h), json=CONSENT
                ).status_code,
                404,
            )
        for hint in ("uid", "user_id", "customer_id", "role", "admin", "owner_id"):
            self.assertEqual(
                self.client.get(path, params={hint: USER}, headers=b).status_code, 400
            )
            self.assertEqual(
                self.client.post(
                    path + "/cancel", json={hint: OTHER}, headers=rid(a)
                ).status_code,
                422,
            )
        self.assertEqual(self.client.get(path, headers=a).json()["id"], f.oid)
        new_id = "0:" + "3" * 64
        with patch.dict(f.raw, nft_address=new_id, nft_name="Star Box #15"):
            self.client.get("/v1/gifts", headers=b).raise_for_status()
            res = self.client.post(
                ORDER,
                headers=rid(b) | {"Idempotency-Key": "request00001"},
                json=f.order | {"item": new_id},
            )
            self.assertEqual(res.status_code, 200)
        second = ORDER + "/" + res.json()["id"]
        self.assertNotEqual(path, second)
        self.assertEqual(self.client.get(second, headers=a).status_code, 404)
        self.assertEqual(
            self.client.post(second + "/cancel", headers=rid(a)).status_code, 404
        )
        self.assertEqual(
            self.client.post(second + "/cancel", headers=rid(b)).status_code, 200
        )
        self.assertEqual(f.db.get(f.oid)["status"], "reserved")
        self.assertEqual(
            self.client.post(path + "/cancel", headers=rid(a)).status_code, 200
        )

    def test_display_owner_consent_foreign_profile_and_replay(self):
        f = self.f
        f.active()
        a, b, op = self.login(), self.login(OTHER), self.login(ADMIN)
        path = ORDER + "/" + f.oid + "/display"
        before = len(f.calls)
        for h in (b, op):
            self.assertEqual(
                self.client.post(path, headers=rid(h), json=CONSENT).status_code, 404
            )
            self.assertEqual(
                self.client.post(
                    "/v1/profile/connect", headers=rid(h), json=CONSENT
                ).status_code,
                409,
            )
        for key in ("uid", "customer_id", "telegram_id", "order_id"):
            self.assertEqual(
                self.client.post(
                    path, headers=rid(a), json=CONSENT | {key: OTHER}
                ).status_code,
                422,
            )
        self.assertEqual(len(f.calls), before)
        self.client.post(
            "/v1/profile/connect", headers=rid(a), json=CONSENT
        ).raise_for_status()
        f.owner = OTHER
        self.assertEqual(
            self.client.post(path, headers=rid(a), json=CONSENT).status_code, 403
        )
        self.assertFalse(any(k.endswith("/display/") for k in f.calls))
        f.owner = USER
        cooldown = self.client.post("/v1/profile/connect", headers=rid(a), json=CONSENT)
        self.assertEqual(cooldown.status_code, 429)
        self.assertGreater(int(cooldown.headers["retry-after"]), 0)
        with patch("app.profiles.time.time", return_value=time.time() + 121):
            self.client.post(
                "/v1/profile/connect", headers=rid(a), json=CONSENT
            ).raise_for_status()
            headers = rid(a)
            self.assertEqual(
                self.client.post(path, headers=headers, json=CONSENT).status_code, 200
            )
            self.assertEqual(
                self.client.post(path, headers=headers, json=CONSENT).status_code, 409
            )
            self.assertEqual(
                self.client.post(path, headers=rid(a), json=CONSENT).status_code, 409
            )
        self.assertEqual(sum(k.endswith("/display/") for k in f.calls), 1)

    def test_replayed_write_separate_from_order_idempotency(self):
        c = self.client
        a = self.login()
        c.get("/v1/gifts", headers=a).raise_for_status()
        h = a | {"Idempotency-Key": "same-order-00001"}
        self.assertEqual(c.post(ORDER, headers=h, json=self.f.order).status_code, 400)
        same = rid(h)

        def post(_):
            return c.post(ORDER, headers=same, json=self.f.order)

        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(post, range(4)))
        self.assertEqual(sorted(r.status_code for r in results), [200, 409, 409, 409])
        oid = next(r for r in results if r.status_code == 200).json()["id"]
        self.assertEqual(
            c.post(ORDER, headers=rid(h), json=self.f.order).json()["id"], oid
        )
        self.assertEqual(self.f.calls.count("createInvoiceLink"), 1)
        self.assertEqual(
            self.make(self.cfg)
            .post(ORDER, headers=same, json=self.f.order)
            .status_code,
            409,
        )

    def test_every_operator_route_is_closed_by_default(self):
        f = self.f
        f.book()
        c = self.client
        routes = [r for r in c.app.routes if getattr(r, "path", "").startswith(OP)]
        self.assertEqual(len(routes), 13)
        before = len(f.calls)
        for r in routes:
            path = r.path.format(oid=f.oid, ref=1, category="gifts")
            for method in r.methods:
                for h, status in [
                    ({}, 401),
                    (self.login(), 403),
                    (self.login(OTHER), 403),
                ]:
                    response = c.request(method, path, headers=rid(h))
                    self.assertEqual(response.status_code, status, path)
        self.assertEqual(len(f.calls), before)
        self.assertEqual(f.db.get(f.oid)["status"], "reserved")
        self.assertEqual(
            c.get(OP + "orders", headers=self.login(ADMIN)).status_code, 200
        )

    def test_admin_sessions_revision_and_replay(self):
        a, b = self.login(ADMIN), self.login(ADMIN)
        c = self.client
        panel = c.get(OP + "panel", headers=a).json()
        body = {
            "version": panel["version"],
            "settings": panel["settings"] | {"maintenance": True},
        }
        h = rid(a)
        self.assertEqual(c.post(OP + "settings", headers=h, json=body).status_code, 200)
        self.assertEqual(c.post(OP + "settings", headers=h, json=body).status_code, 409)
        self.assertEqual(
            c.post(OP + "settings", headers=rid(b), json=body).status_code, 409
        )
        now = c.get(OP + "panel", headers=b).json()
        self.assertEqual(now["version"], panel["version"] + 1)
        self.assertEqual(now["history"][0]["uid"], ADMIN)
        self.assertEqual(
            c.post(
                OP + "settings", headers=rid(b), json=body | {"admin_id": OTHER}
            ).status_code,
            422,
        )
        self.assertEqual(
            c.get(OP + "panel", headers=self.login(OTHER)).status_code, 403
        )

    def webhook_client(self):
        cfg = replace(
            self.cfg,
            transport="webhook",
            webhook_secret=uuid.uuid4().hex + uuid.uuid4().hex,
        )
        return self.make(cfg), {webhook.HEADER: cfg.webhook_secret}

    def message(self, number=1, uid=USER, **extra):
        return {
            "update_id": number,
            "message": {
                "chat": {"type": "private", "id": uid},
                "from": {"id": uid},
                "text": "/start",
                **extra,
            },
        }

    def test_webhook_opt_in_header_and_transport_exclusion(self):
        client, headers = self.webhook_client()
        data = self.message()
        self.assertEqual(
            self.client.post(webhook.PATH, json=data, headers=headers).status_code, 404
        )
        for secret in ("", "not-a-valid-hook", "!" * 34, "A" * 32):
            with self.assertRaises(ValueError):
                replace(self.cfg, transport="webhook", webhook_secret=secret).check()
        with self.assertRaises(ValueError):
            replace(self.cfg, webhook_secret=headers[webhook.HEADER]).check()
        with (
            patch.object(bot, "Settings", return_value=client.app.state.store.cfg),
            patch.object(bot, "Telegram") as telegram,
            self.assertRaises(SystemExit),
        ):
            bot.main()
        telegram.assert_not_called()
        for h in (
            {},
            {webhook.HEADER: "wrong"},
            self.login(ADMIN),
            {HEAD: self.f.init_data()},
        ):
            res = client.post(webhook.PATH, headers=h, json=data)
            self.assertEqual(res.status_code, 403)
            self.assertNotIn(headers[webhook.HEADER], res.text)
        self.assertEqual(
            client.post(
                webhook.PATH, headers=list(headers.items()) * 2, json=data
            ).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                webhook.PATH + "?secret_token=ignored", headers=headers, json=data
            ).status_code,
            403,
        )
        self.assertEqual(client.get(webhook.PATH, headers=headers).status_code, 405)
        self.assertFalse(self.f.sent)
        self.assertNotIn(headers[webhook.HEADER], repr(client.app.state.store.cfg))
        self.assertNotIn(headers[webhook.HEADER], json.dumps(client.app.openapi()))

    def test_webhook_payload_checks_and_private_chat_binding(self):
        client, h = self.webhook_client()
        send = lambda u: client.post(webhook.PATH, headers=h, json=u)
        for u in (
            {},
            {"update_id": False, "message": {}},
            self.message() | {"callback_query": {}},
            {"update_id": 2, "pre_checkout_query": {"from": {"id": 1}}},
            self.message(successful_payment={}),
            self.message(text=[]),
        ):
            self.assertEqual(send(u).status_code, 400)
        for u in (
            self.message(chat={"type": "private", "id": ADMIN}),
            self.message(chat={"type": "group", "id": USER}),
            self.message(uid=True),
            self.message(chat={"type": "private"}),
        ):
            self.assertEqual(send(u).status_code, 403)
        self.assertEqual(
            client.post(webhook.PATH, headers=h, content=b"{}").status_code, 415
        )
        for raw, status in [
            (b"{", 400),
            (b'{"update_id":1,"update_id":2}', 400),
            (b"x" * 65537, 413),
        ]:
            self.assertEqual(
                client.post(
                    webhook.PATH,
                    headers=h | {"Content-Type": "application/json"},
                    content=raw,
                ).status_code,
                status,
            )
        self.assertFalse(self.f.sent)
        self.assertEqual(send(self.message()).status_code, 200)

    def test_webhook_atomic_duplicate_tamper_and_restart(self):
        client, h = self.webhook_client()
        u = self.message()
        with ThreadPoolExecutor(5) as pool:
            results = list(
                pool.map(
                    lambda _: client.post(webhook.PATH, headers=h, json=u), range(5)
                )
            )
        self.assertTrue(all(r.status_code in (200, 503) for r in results))
        self.assertEqual(
            sum(r.status_code == 200 and not r.json()["duplicate"] for r in results), 1
        )
        self.assertEqual(len(self.f.sent), 1)
        changed = self.message(uid=ADMIN, text="/admin")
        self.assertEqual(
            client.post(webhook.PATH, headers=h, json=changed).status_code, 409
        )
        after = self.make(client.app.state.store.cfg)
        self.assertTrue(after.post(webhook.PATH, headers=h, json=u).json()["duplicate"])
        self.assertEqual(len(self.f.sent), 1)
        with self.f.db.db() as db:
            self.assertEqual(
                db.execute(
                    "select count(*) from telegram_updates where done=1"
                ).fetchone()[0],
                1,
            )
            self.assertNotIn(h[webhook.HEADER], "\n".join(db.iterdump()))

    def test_webhook_admin_callback_bound_to_actual_operator(self):
        c, h = self.webhook_client()
        c.post(
            webhook.PATH, headers=h, json=self.message(52, ADMIN, text="/set fee 7")
        ).raise_for_status()
        key = fixture.click(self.f.sent[-1][1], "Saqlash")
        admin = self.login(ADMIN)

        def invoke(number, uid):
            update = {
                "update_id": number,
                "callback_query": {
                    "id": str(number),
                    "data": key,
                    "from": {"id": uid},
                    "message": {"chat": {"type": "private", "id": uid}},
                },
            }
            return c.post(webhook.PATH, headers=h, json=update)

        def panel():
            return c.get(OP + "panel", headers=admin).json()

        start = panel()["version"]
        invoke(53, OTHER).raise_for_status()
        self.assertEqual(panel()["version"], start)
        invoke(54, ADMIN).raise_for_status()
        self.assertTrue(invoke(54, ADMIN).json()["duplicate"])
        invoke(55, ADMIN).raise_for_status()
        self.assertEqual(panel()["version"], start + 1)
        self.assertEqual(panel()["settings"]["fee"], 7)

    def test_webhook_stars_receipt_and_refund_are_owner_scoped(self):
        f = self.f
        f.book()
        c, h = self.webhook_client()
        query = {"update_id": 30, "pre_checkout_query": f.q}
        message = self.message(31, successful_payment=f.payment)
        self.assertEqual(c.post(webhook.PATH, json=query).status_code, 403)
        self.assertEqual(f.db.get(f.oid)["status"], "reserved")
        c.post(webhook.PATH, headers=h, json=query).raise_for_status()
        self.assertEqual(f.db.get(f.oid)["status"], "checkout")
        self.assertTrue(c.post(webhook.PATH, headers=h, json=query).json()["duplicate"])
        self.assertEqual(f.calls.count("answerPreCheckoutQuery"), 1)
        self.assertEqual(c.post(webhook.PATH, json=message).status_code, 403)
        self.assertEqual(f.db.get(f.oid)["status"], "checkout")
        c.post(webhook.PATH, headers=h, json=message).raise_for_status()
        self.assertEqual(f.db.get(f.oid)["status"], "paid")
        self.assertTrue(
            c.post(webhook.PATH, headers=h, json=message).json()["duplicate"]
        )
        c.post(
            webhook.PATH, headers=h, json=message | {"update_id": 32}
        ).raise_for_status()
        self.assertEqual(len(f.db.orders(USER)), 1)
        with patch.object(f.tg, "call", return_value=False):
            self.assertNotEqual(f.operator("refund").status_code, 200)
        for number, uid, status in [(33, OTHER, "refunding"), (34, USER, "refunded")]:
            c.post(
                webhook.PATH,
                headers=h,
                json=self.message(number, uid, refunded_payment=f.payment),
            ).raise_for_status()
            self.assertEqual(f.db.get(f.oid)["status"], status)

    def test_webhook_interruption_no_late_precheckout_or_command_replay(self):
        c, h = self.webhook_client()
        f = self.f
        f.book()
        data = {"update_id": 73, "pre_checkout_query": f.q}
        with patch.object(
            webhook, "handle", side_effect=webhook.Problem("offline", 503)
        ):
            self.assertEqual(
                c.post(webhook.PATH, headers=h, json=data).status_code, 503
            )
            self.assertEqual(
                c.post(webhook.PATH, headers=h, json=self.message(74)).status_code, 503
            )
        self.assertEqual(c.post(webhook.PATH, headers=h, json=data).status_code, 503)
        with patch("app.webhook.time.time", return_value=time.time() + 91):
            self.assertTrue(
                c.post(webhook.PATH, headers=h, json=data).json()["expired"]
            )
            self.assertEqual(
                c.post(webhook.PATH, headers=h, json=self.message(74)).status_code, 503
            )
        self.assertEqual(f.calls.count("answerPreCheckoutQuery"), 0)
        self.assertEqual(f.db.get(f.oid)["status"], "reserved")

    def test_webhook_interrupted_success_receipt_idempotent_recovery(self):
        c, h = self.webhook_client()
        f = self.f
        f.book()
        c.post(
            webhook.PATH, headers=h, json={"update_id": 80, "pre_checkout_query": f.q}
        ).raise_for_status()
        update = self.message(81, successful_payment=f.payment)
        with patch.object(
            webhook, "handle", side_effect=webhook.Problem("offline", 503)
        ):
            self.assertEqual(
                c.post(webhook.PATH, headers=h, json=update).status_code, 503
            )
        self.assertEqual(c.post(webhook.PATH, headers=h, json=update).status_code, 503)
        with patch("app.webhook.time.time", return_value=time.time() + 91):
            self.assertEqual(
                c.post(webhook.PATH, headers=h, json=update).status_code, 200
            )
        self.assertTrue(
            c.post(webhook.PATH, headers=h, json=update).json()["duplicate"]
        )
        self.assertEqual(f.db.get(f.oid)["status"], "paid")
        self.assertEqual(
            f.db.get(f.oid)["charge"], f.payment["telegram_payment_charge_id"]
        )

    def test_anonymous_customer_routes_no_identity_or_side_effects(self):
        routes = self.client.app.openapi()["paths"]
        checked = []
        for path, ops in routes.items():
            if not path.startswith("/v1/") or path.startswith(
                ("/v1/operator/", "/v1/auth/", "/v1/web/")
            ):
                continue
            for verb in ("get", "post"):
                if verb not in ops:
                    continue
                address = path.format(
                    oid="o",
                    ref=1,
                    item="i",
                    address=old.ITEM,
                    action="connect",
                    category="usernames",
                )
                res = self.client.request(verb, address)
                self.assertEqual(res.status_code, 401, (verb, address))
                checked.append(address)
        self.assertGreaterEqual(len(checked), 14)
        self.assertEqual(self.f.calls, [])
