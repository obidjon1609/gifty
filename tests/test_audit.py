"""Offline cross-channel checks. All additional HTTP calls are local or MockTransport."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

import fixture
import httpx
import test_gifty as old
import test_v2 as v2
from fixture import body, buttons, click

from app import control
from app.dialog import LABELS
from app.provider import Problem

ADMIN, USER, ITEM = old.ADMIN, old.USER, old.ITEM
OP = "/v1/operator/"
EDITS = {
    "rate": 120,
    "uzs_rate": 28000,
    "fee": 4,
    "fee_uzs": 50,
    "max_days": 60,
    "maintenance": True,
    "paused": True,
    "rich": False,
    "emoji_id": "12345678",
    "welcome": "Salom <b> &",
    "help_text": "Sinov yordami",
    "banner": "Xabar",
    "maintenance_text": "Pauza",
}


class Audit(unittest.TestCase):
    def setUp(self):
        f = self.f = fixture.Sandbox()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.h = f.headers
        self.web = f.web

    def panel(self):
        return self.web.get(OP + "panel", headers=self.h(ADMIN)).json()

    def save(self, **changes):
        p = self.panel()
        return self.web.post(
            OP + "settings",
            headers=self.h(ADMIN),
            json={"version": p["version"], "settings": p["settings"] | changes},
        )

    def listing(self, **changes):
        data = {
            "version": self.panel()["version"],
            "item": ITEM,
            "hidden": False,
        } | changes
        res = self.web.post(OP + "listing", headers=self.h(), json=data)
        self.assertEqual(res.status_code, 403)
        return self.web.post(OP + "listing", headers=self.h(ADMIN), json=data)

    def test_control_access_and_history_each_field(self):
        self.assertEqual(set(EDITS), set(self.panel()["settings"]))
        for field, value in EDITS.items():
            with self.subTest(field=field):
                p = self.panel()
                data = {
                    "version": p["version"],
                    "settings": p["settings"] | {field: value},
                }
                for headers, status in [
                    (self.h(), 403),
                    ({}, 401),
                    (self.h(ADMIN, 4000), 401),
                ]:
                    self.assertEqual(
                        self.web.post(
                            OP + "settings", headers=headers, json=data
                        ).status_code,
                        status,
                    )
                self.assertEqual(self.panel()["version"], p["version"])
                self.save(**{field: value}).raise_for_status()
                state = self.panel()
                self.assertEqual(state["settings"][field], value)
                self.assertEqual(state["history"][0]["uid"], ADMIN)
                self.assertEqual(
                    state["history"][0]["changes"][field], [p["settings"][field], value]
                )
                self.assertEqual(
                    self.web.post(
                        OP + "settings", headers=self.h(ADMIN), json=data
                    ).status_code,
                    409,
                )

    def test_admin_routes_reject_customer_and_unsigned(self):
        self.f.book()
        for action in [
            "panel",
            "orders",
            "listing",
            "settings",
            *[self.f.oid + "/" + s for s in ("prepare", "reconcile", "refund")],
        ]:
            method = "GET" if action in ("panel", "orders") else "POST"
            for headers, expected in [
                (self.h(), 403),
                ({"X-Demo-ID": str(ADMIN)}, 401),
            ]:
                self.assertEqual(
                    self.web.request(method, OP + action, headers=headers).status_code,
                    expected,
                    action,
                )
        self.assertEqual(self.f.db.get(self.f.oid)["status"], "reserved")

    def test_invalid_settings_cannot_widen_access(self):
        for bad in [
            {"admin": USER},
            {"sales": True},
            {"pilot": "*"},
            {"fee": -1},
            {"max_days": 366},
            {"paused": "yes"},
            {"emoji_id": "?"},
            {"rate": False},
            {"welcome": "ab\ncd"},
            {"help_text": ""},
        ]:
            self.assertEqual(self.save(**bad).status_code, 422, bad)
        self.assertEqual(self.panel()["version"], 0)

    def test_custom_prices_hide_show_reset_and_cap(self):
        self.assertEqual(self.listing(hidden=True).status_code, 404)
        self.web.get("/v1/gifts", headers=self.h())
        self.listing(daily_uzs=1200, daily_xtr=35).raise_for_status()
        self.save(max_days=25).raise_for_status()
        g = self.f.db.cached(ITEM)
        self.assertEqual((g["daily_uzs"], g["daily_xtr"], g["max"]), (1200, 35, 25))
        self.assertEqual(
            self.web.post(
                "/v1/orders", headers=self.h(), json=self.f.order
            ).status_code,
            409,
        )
        self.listing(hidden=True).raise_for_status()
        self.assertFalse(self.web.get("/v1/gifts", headers=self.h()).json()["items"])
        self.assertEqual(
            self.web.post(
                "/v1/orders", headers=self.h(), json=self.f.order
            ).status_code,
            403,
        )
        self.listing().raise_for_status()
        self.assertEqual(self.f.db.cached(ITEM)["daily_xtr"], 10)

    def test_pause_before_payment_and_honour_paid_price(self):
        f = self.f
        f.book()
        for k in ("paused", "maintenance"):
            self.save(**{k: True}).raise_for_status()
            self.assertFalse(f.db.checkout(f.q))
            self.assertFalse(self.web.get("/v1/me", headers=self.h()).json()["sales"])
            self.assertIsNone(
                self.web.get("/v1/orders", headers=self.h()).json()[0]["invoice"]
            )
            self.assertEqual(
                self.web.post(
                    "/v1/orders", headers=self.h(key="another-000001"), json=f.order
                ).status_code,
                403,
            )
            self.save(**{k: False}).raise_for_status()
        self.listing(hidden=True).raise_for_status()
        self.assertFalse(f.db.checkout(f.q))
        self.listing().raise_for_status()
        self.assertTrue(f.db.checkout(f.q))
        self.save(maintenance=True, fee=90, rate=550).raise_for_status()
        self.assertEqual(f.db.payment(USER, f.payment), "paid")
        self.assertEqual(f.db.get(f.oid)["total"], 22)
        f.activate(f.oid)

    def test_bot_admin_each_setting_preview_confirm_and_replay(self):
        f = self.f
        self.assertEqual(set(LABELS), set(EDITS))
        self.assertIn("Faqat operator", body(f.msg("/admin")))
        self.assertIn("Gifty boshqaruvi", body(f.msg("/admin", ADMIN)))
        for field, value in EDITS.items():
            with self.subTest(field=field):
                arg = ("on" if value else "off") if isinstance(value, bool) else value
                cmd = f"/set {field} {arg}"
                self.assertIn("Faqat operator", body(f.msg(cmd)))
                key = click(f.msg(cmd, ADMIN), "Saqlash")
                self.assertIn("tegishli emas", body(f.msg(key)))
                self.assertNotEqual(self.panel()["settings"][field], value)
                self.assertIn("Saqlandi", body(f.msg(key, ADMIN)))
                self.assertIn("Yangilang", body(f.msg(key, ADMIN)))
                self.assertEqual(self.panel()["settings"][field], value)
        self.assertIn(
            "o‘zgarishlar", body(f.msg(click(f.msg("/admin", ADMIN), "Tarix"), ADMIN))
        )

    def test_bot_rich_legacy_and_no_duplicate_on_uncertainty(self):
        f = self.f
        self.save(welcome="<b> &").raise_for_status()
        m = f.msg("/start")
        self.assertEqual(f.sent[-1][0], "sendRichMessage")
        self.assertIn("&lt;b&gt; &amp;", body(m))
        self.assertIn("<tg-emoji", body(m))
        self.assertIn("icon_custom_emoji_id", buttons(m)[0])
        self.assertTrue(
            all(len(b.get("callback_data", "x").encode()) <= 64 for b in buttons(m))
        )
        for errors in ([400], [404], [404, 400]):
            f.responses = list(errors)
            m = f.msg("/start")
            self.assertEqual(len(f.sent), len(errors) + 1)
            self.assertEqual(f.sent[-1][0], "sendMessage")
            self.assertNotIn("tg-emoji", body(m))
            self.assertTrue(
                all(
                    "style" not in b and "icon_custom_emoji_id" not in b
                    for b in buttons(m)
                )
            )
            self.assertTrue(click(m, "Ijara takliflari"))
            if len(errors) == 2:
                self.assertNotIn("parse_mode", m)
                self.assertFalse(any("web_app" in b for b in buttons(m)))
        for problem in ("timeout", 429, 500):
            f.responses = [problem]
            f.msg("/start")
            self.assertEqual(len(f.sent), 1)
        self.save(emoji_id="").raise_for_status()
        self.assertNotIn("tg-emoji", body(f.msg("/start")))
        self.save(rich=False).raise_for_status()
        f.msg("/start")
        self.assertEqual(f.sent[0][0], "sendMessage")

    def test_emoji_denied_rich_still_available_and_alert_legacy(self):
        f = self.f
        f.responses = ["emoji"]
        m = f.msg("/start")
        self.assertEqual([x[0] for x in f.sent], ["sendRichMessage"] * 2)
        self.assertNotIn("tg-emoji", body(m))
        self.assertNotIn("icon_custom_emoji_id", buttons(m)[0])
        self.assertIn("style", buttons(m)[0])
        f.responses = [400]
        f.tg.send(USER, "Sinov")
        self.assertNotIn("reply_markup", f.sent[-1][1])
        self.assertIn("/orders", f.sent[-1][1]["text"])

    def test_disconnect_asks_owner_and_checks_response(self):
        f = self.f
        with patch.object(
            f.market, "account", return_value={"status": "disconnected"}
        ) as account:
            confirm = click(f.msg("/disconnect"), "Bog‘lanishni uzish")
            f.msg(confirm, ADMIN)
            account.assert_not_called()
            self.assertIn("uzildi", body(f.msg(confirm)))
            self.assertIn("eskirgan", body(f.msg(confirm)))
            account.assert_called_once_with(USER, "disconnect")
        with patch.object(f.market, "account", return_value={"status": "waiting"}):
            self.assertIn(
                "tasdiqlanmadi",
                body(f.msg(click(f.msg("/disconnect"), "Bog‘lanishni uzish"))),
            )

    def test_bot_payment_to_display_and_duplicate_callback(self):
        f = self.f
        offers = f.msg(click(f.msg("/start"), "Ijara takliflari"))
        self.assertIn("Marketapp", body(offers))
        choice = f.msg(click(offers, "Star Box"))
        self.assertIn("Ice", body(choice))
        confirm = click(f.msg("/days 2"), "Band qilish")
        receipt = f.msg(confirm)
        self.assertTrue(
            any(b.get("url") == "https://t.me/$sandbox" for b in buttons(receipt))
        )
        f.msg(confirm)
        self.assertEqual(f.calls.count("createInvoiceLink"), 1)
        oid = f.db.orders(USER)[0]["id"]
        self.assertTrue(f.settle(oid))
        f.activate(oid)
        r = f.msg(click(f.msg("/orders"), "Star Box"))
        wait = f.msg(click(r, "Profilga ulash"))
        consent = f.msg(click(wait, "Holatni tekshirish"))
        show = click(consent, "Profilga joylash")
        self.assertIn("tasdiqlandi", body(f.msg(show)))
        f.msg(show)
        self.assertEqual(sum(x.endswith("/display/") for x in f.calls), 1)
        self.assertEqual(f.db.get(oid)["status"], "shown")

    def test_bot_cancel_and_group_and_expired_buttons(self):
        f = self.f
        self.assertFalse(f.msg("/admin", ADMIN, "group"))
        choose = click(f.msg("/rent"), "Star Box")
        f.msg(choose)
        self.assertEqual(f.sent[0][0], "answerCallbackQuery")
        c = click(f.msg("/days 2"), "Band qilish")
        f.msg(click(f.msg(c), "Bekor qilish"))
        self.assertEqual(f.db.orders(USER)[0]["status"], "cancelled")
        with f.db.db() as conn:
            conn.execute("update actions set expires=0")
        self.assertIn("eskirgan", body(f.msg(choose)))

    def test_bot_and_api_discount_boundaries(self):
        f = self.f
        f.msg(click(f.msg("/rent"), "Star Box"))
        for days, pct, expected in [
            (1, 0, 12),
            (15, 0, 152),
            (16, 15, 138),
            (25, 15, 215),
            (26, 20, 210),
            (50, 20, 402),
            (51, 25, 385),
        ]:
            msg = body(f.msg("/days " + str(days)))
            self.assertIn(f"Jami · {expected} ⭐", msg)
            self.assertIn(f"Chegirma {pct}%", msg)
            r = self.web.post(
                "/v1/quote", headers=self.h(), json={"item": ITEM, "days": days}
            ).json()
            self.assertEqual(r["prices"]["XTR"]["total"], expected)
            self.assertEqual(set(r["prices"]), {"XTR"})
            self.assertEqual(r["methods"], ["stars"])
        self.assertNotIn("Band qilish", body(f.msg("/days 91")))

    def test_chain_not_bookable_without_matching_listing(self):
        f = self.f
        r = self.web.get("/v1/ton/nfts?limit=1", headers=self.h()).json()
        self.assertEqual(r["indexed"], 33024)
        target = r["items"][0]
        self.assertNotIn("daily_xtr", target)
        self.assertEqual(target["source"], "tonapi")
        self.assertEqual(self.listing(item=target["id"], hidden=True).status_code, 404)
        res = self.web.post(
            "/v1/orders", headers=self.h(), json=f.order | {"item": target["id"]}
        )
        self.assertEqual(res.status_code, 409)
        menu = f.msg("/catalog")
        self.assertIn("33024", body(menu))
        info = f.msg(buttons(menu)[0]["callback_data"])
        self.assertNotIn("Band qilish", str(info))
        self.assertIn("topilmadi", body(f.msg(click(info, "Taklifni tekshirish"))))
        self.assertNotIn("createInvoiceLink", f.calls)

    def test_changed_offer_missing_duplicate_malformed_or_timeout(self):
        f = self.f
        self.web.get("/v1/gifts", headers=self.h())
        altered = dict(f.raw, price_per_day="100000001")
        for entries, code in [
            ([], 409),
            ([altered], 409),
            ([f.raw, altered], 502),
            ([None], 502),
            ([{}], 502),
        ]:
            with patch.object(
                f.market, "call", return_value={"items": entries, "cursor": None}
            ):
                res = self.web.post("/v1/orders", headers=self.h(), json=f.order)
                self.assertEqual(res.status_code, code)
        with patch.object(
            f.market.client, "request", side_effect=httpx.ReadTimeout("fixture")
        ):
            self.assertEqual(
                self.web.post("/v1/orders", headers=self.h(), json=f.order).status_code,
                502,
            )
            self.assertIn("noma’lum", body(f.msg("/rent")))
        self.assertEqual(f.db.orders(USER), [])
        self.assertNotIn("createInvoiceLink", f.calls)

    def test_invoice_failure_and_untrusted_link_cancel(self):
        f = self.f
        self.web.get("/v1/gifts", headers=self.h())
        for i, bad in enumerate(
            ["http://t.me/$x", "https://example.org/$x", None, False]
        ):
            with patch.object(f.tg, "invoice", return_value=bad):
                res = self.web.post(
                    "/v1/orders", headers=self.h(key=f"try-invoice-{i}"), json=f.order
                )
                self.assertEqual(res.status_code, 502)
                self.assertTrue(
                    all(x["status"] == "cancelled" for x in f.db.orders(USER))
                )

    def test_reconfirm_paid_offer_before_operator_and_review(self):
        f = self.f
        r = f.book()
        self.assertTrue(f.settle(r["id"]))
        f.raw["price_per_day"] = "200000000"
        self.assertEqual(f.operator("prepare").status_code, 409)
        self.assertFalse(any(x.endswith("/pay/") for x in f.calls))
        self.assertEqual(f.db.get(r["id"])["status"], "paid")

    def test_prepare_once_and_no_refund_while_preparing(self):
        f = self.f
        f.book()
        self.assertTrue(f.settle(f.oid))
        start, release = Event(), Event()
        original = f.market.transaction

        def wait_for_second_request(*args, **kwargs):
            start.set()
            self.assertTrue(release.wait(5))
            return original(*args, **kwargs)

        with (
            patch.object(f.market, "transaction", side_effect=wait_for_second_request),
            ThreadPoolExecutor(2) as pool,
        ):
            first = pool.submit(f.operator, "prepare")
            try:
                self.assertTrue(start.wait(5))
                self.assertEqual(f.operator("prepare").status_code, 409)
                self.assertEqual(f.operator("refund").status_code, 409)
            finally:
                release.set()
            self.assertEqual(first.result().status_code, 200)
        self.assertEqual(sum(p.endswith("/pay/") for p in f.calls), 1)
        self.assertNotIn("refundStarPayment", f.calls)

    def test_unknown_sale_conditions_and_numeric_fields(self):
        f = self.f
        for patch_data in [
            {"is_sellable_during_rent": None},
            {"min_duration": False},
            {"price_per_day": 1.5},
            {"price_per_day": True},
            {"max_duration": "inf"},
            {"attributes": {}},
            {"nft_name": "Star Box #x"},
        ]:
            with (
                self.subTest(patch_data=patch_data),
                patch.object(
                    f.market,
                    "call",
                    return_value={"items": [f.raw | patch_data], "cursor": None},
                ),
            ):
                self.assertEqual(
                    self.web.get("/v1/gifts", headers=self.h()).status_code, 502
                )
        del f.raw["is_sellable_during_rent"]
        self.assertEqual(self.web.get("/v1/gifts", headers=self.h()).status_code, 502)
        self.assertEqual(f.db.orders(USER), [])

    def test_wrong_display_slug_requires_review(self):
        f = self.f
        f.book()
        self.assertTrue(f.settle(f.oid))
        f.activate(f.oid)
        self.web.post(
            "/v1/profile/connect", json={"consent": True}, headers=self.h()
        ).raise_for_status()
        with patch.object(f.market, "display", return_value="OtherNFT-12"):
            res = self.web.post(
                "/v1/orders/" + f.oid + "/display",
                headers=self.h(),
                json={"consent": True},
            )
            self.assertEqual(res.status_code, 502)
            self.assertEqual(f.db.get(f.oid)["status"], "review")

    def test_admin_button_toggles_are_confirmed_and_owner_bound(self):
        f = self.f
        for name in ("maintenance", "paused", "rich"):
            with self.subTest(name=name):
                was = self.panel()["settings"][name]
                menu = f.msg("/admin", ADMIN)
                button = click(menu, LABELS[name])
                self.assertIn("tegishli emas", body(f.msg(button)))
                confirm = click(f.msg(button, ADMIN), "Saqlash")
                self.assertEqual(self.panel()["settings"][name], was)
                self.assertIn("Saqlandi", body(f.msg(confirm, ADMIN)))
                self.assertIs(self.panel()["settings"][name], not was)

    def test_pause_cannot_be_reset_by_partial_patch(self):
        self.save(maintenance=True).raise_for_status()
        data = {
            "version": 1,
            "settings": {"rate": 2, "uzs_rate": 2, "fee": 1, "fee_uzs": 1},
        }
        self.assertEqual(
            self.web.post(
                OP + "settings", headers=self.h(ADMIN), json=data
            ).status_code,
            422,
        )
        self.assertTrue(self.panel()["settings"]["maintenance"])

    def test_partial_scan_is_not_a_listing(self):
        f = self.f
        target = self.web.get("/v1/ton/nfts?limit=1", headers=self.h()).json()["items"][
            0
        ]
        with patch.object(
            f.market,
            "call",
            side_effect=[{"items": [], "cursor": str(i)} for i in range(3)],
        ) as call:
            r = self.web.get(
                "/v1/ton/nfts/" + target["id"] + "/offer", headers=self.h()
            )
            self.assertEqual(r.json(), {"state": "incomplete", "offer": None})
            self.assertEqual(call.call_count, 3)

    def test_match_profile_and_unsafe_links(self):
        for res in [
            {"status": "waiting", "link": "https://t.me/oauth-fake"},
            {"status": "waiting", "link": 5},
            {"status": "confirmed", "telegram": {"id": ADMIN}},
            {},
        ]:
            with (
                patch.object(self.f.market, "call", return_value=res),
                self.assertRaises(Problem),
            ):
                self.f.market.account(USER, "status")


class Website(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        v2.V2.setUpClass()

    def setUp(self):
        v = self.v = v2.V2()
        v.setUp()
        self.addCleanup(v.doCleanups)

    def toggle(self, value):
        d = self.v.api.state.store
        state = control.dashboard(d, ADMIN)
        control.change(
            d,
            ADMIN,
            control.Save(
                version=state["version"],
                settings=state["settings"] | {"maintenance": value},
            ),
        )

    def test_web_and_demo_no_admin_even_with_admin_id(self):
        v = self.v
        v.login()
        for url in [
            "panel",
            "orders",
            "settings",
            "listing",
            "example/refund",
            "example/prepare",
            "example/reconcile",
        ]:
            method = "GET" if url in ("panel", "orders") else "POST"
            for client, headers in [
                (v.web, v.f.headers(ADMIN)),
                (v.demo, {"X-Demo-ID": str(ADMIN)}),
            ]:
                self.assertEqual(
                    client.request(method, OP + url, headers=headers).status_code,
                    403,
                    url,
                )

    def test_click_pause(self):
        v = self.v
        v.reserve()
        self.toggle(True)
        self.assertNotEqual(v.click()["error"], 0)
        self.toggle(False)
        ref = v.click()["merchant_prepare_id"]
        self.toggle(True)
        self.assertEqual(v.click(ref)["error"], 0)
        self.assertEqual(v.status(), "paid")

    def test_payme_pause(self):
        v = self.v
        v.reserve("payme")
        self.toggle(True)
        self.assertIn("error", v.payme("CreateTransaction"))
        self.toggle(False)
        self.assertEqual(v.payme("CreateTransaction")["result"]["state"], 1)
        self.toggle(True)
        self.assertEqual(v.payme("PerformTransaction")["result"]["state"], 2)
        self.assertEqual(v.status(), "paid")
