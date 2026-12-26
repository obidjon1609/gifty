"""Three Marketapp scopes. HTTP is local ASGI or httpx.MockTransport only."""

import json
import sqlite3
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import fixture
import httpx
import test_gifty as old
from api_client import TestClient

from app import categories as types
from app import contracts, control, feed
from app.config import DAY
from app.main import create_app
from app.provider import Market, Problem
from app.store import Store

ADMIN, USER, ITEM = old.ADMIN, old.USER, old.ITEM
OTHER = 382
SECOND = "0:" + "3" * 64
ROOT = "/v1/rent/"
OP = "/v1/operator/"
OWNER = "0:" + "7" * 64


def listing(category):
    number = category == "numbers"
    row = {
        "nft_address": ITEM,
        "min_duration": (34 if number else 1) * DAY,
        "max_duration": 180 * DAY,
        "price_per_day": 1 if number else 0.1,
    }
    if not number:
        row.update(discount_pd=0.1, is_auto_relist=False)
    return row


class Categories(unittest.TestCase):
    def setUp(self):
        f = self.f = fixture.Sandbox()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.uid = f.headers
        self.t = int(time.time())
        self.calls = []
        self.pages = {}
        self.events = {}
        self.raw = {
            "gifts": f.raw,
            "usernames": f.raw | {"nft_name": "@example_stub", "attributes": []},
            "numbers": f.raw
            | {
                "nft_name": "+888 0000 0135",
                "min_duration": DAY * 34,
                "price_per_day": "1000000000",
                "attributes": [],
            },
        }
        self.start()

    def start(self, **kwargs):
        f = self.f
        f.cfg = replace(f.cfg, **kwargs)
        f.market = Market(f.cfg, httpx.MockTransport(self.provider))
        self.web = f.web = TestClient(create_app(f.cfg, f.market, f.tg, f.reader))
        self.db = f.db = self.web.app.state.store

    def provider(self, req):
        path = req.url.path
        q = dict(req.url.params)
        self.calls.append((path, q))
        if path == ROOT + "events/":
            result = self.events[q["category"]]
            if isinstance(result, int):
                return httpx.Response(result)
            return httpx.Response(200, json=result)
        for category in types.CATEGORIES:
            if path == ROOT + category + "/":
                result = self.pages.get(
                    (category, q.get("cursor")),
                    {"items": [self.raw[category]], "cursor": None},
                )
                return httpx.Response(200, json=result)
        return self.f.provider(req)

    def get(self, category, uid=USER, **params):
        return self.web.get(ROOT + category, params=params, headers=self.uid(uid))

    def event(self, category, kind="put_on_rent", **data):
        raw = self.raw[category]
        if kind == "put_on_rent":
            payload = {
                k: v
                for k, v in raw.items()
                if k not in ("owner", "nft_name", "nft_address")
            }
            payload["real_owner"] = raw["owner"]
        elif kind == "rented":
            days = 34 if category == "numbers" else 2
            payload = {
                "rented_by": self.f.cfg.wallet,
                "real_owner": OWNER,
                "min_duration": raw["min_duration"],
                "max_duration": raw["max_duration"],
                "duration": days * DAY,
                "price_per_day": raw["price_per_day"],
                "discount_pd": 0,
                "is_extend": False,
                "end_time": self.t + days * DAY,
                "extend_duration": 0,
            }
        else:
            payload = {"real_owner": SECOND}
        return {
            "address": ITEM,
            "name": raw["nft_name"],
            "collection_address": SECOND,
            "ts": self.t,
            "type": kind,
            "type_data": payload | data,
        }

    def step(self, category, cursor=None, items=None):
        if items is not None:
            self.events[category] = {"items": items, "cursor": cursor}
        return feed.step(self.db, self.f.market, lambda: self.t, category=category)

    def sync(self, category):
        self.step(category)
        self.step(category, None, [])

    def test_documented_contract_and_owner_side_units(self):
        d = json.loads(Path("docs/marketapp-contract.json").read_text())
        self.assertEqual(d["schemas"]["RentCategory"]["enum"], list(types.CATEGORIES))
        for category in types.CATEGORIES:
            endpoint = d["routes"][ROOT + category + "/"]["parameters"]
            self.assertEqual(
                endpoint["limit"], {"minimum": 1, "maximum": 100, "default": 10}
            )
            self.assertEqual("include_sellable" in endpoint, category != "numbers")
            self.assertEqual("model" in endpoint, category == "gifts")
            name = "RentOutNumberNFTItem" if category == "numbers" else "RentOutNFTItem"
            schema = d["schemas"][name]
            self.assertEqual(set(listing(category)), set(schema["required"]))
            self.assertEqual(
                schema["constraints"]["min_duration"]["minimum"],
                types.floor_days(category) * DAY,
            )
            self.assertEqual(
                schema["constraints"]["max_duration"]["maximum"], 180 * DAY
            )
        self.assertIsNone(d["routes"][ROOT + "{nft_address}/tonconnect/"]["response"])
        self.assertEqual(d["schemas"]["TonConnectBody"]["required"], ["tonconnect_url"])

    def test_three_category_pagination_opaque_cursor_uid_filters_and_limits(self):
        for category in types.CATEGORIES:
            self.pages[category, None] = {
                "items": [self.raw[category]],
                "cursor": "same+token/=",
            }
            self.pages[category, "same+token/="] = {"items": [], "cursor": None}
            opts = {"sort_by": "price_per_day", "limit": 100}
            first = self.get(category, **opts).json()
            token = first["cursor"]
            self.assertNotEqual(token, "same+token/=")
            self.assertEqual(len(first["items"]), 1)
            path, q = self.calls[-1]
            self.assertEqual(path, ROOT + category + "/")
            self.assertEqual((q["sort_by"], q["limit"]), ("price_per_day", "100"))
            self.assertNotIn("cursor", q)
            self.assertEqual("include_sellable" in q, category != "numbers")
            count = len(self.calls)
            self.assertEqual(
                self.get(category, OTHER, **opts, cursor=token).status_code, 422
            )
            self.assertEqual(self.get(category, cursor=token).status_code, 422)
            self.assertEqual(
                self.get(
                    "gifts" if category != "gifts" else "numbers", **opts, cursor=token
                ).status_code,
                422,
            )
            for limit in (0, 101):
                self.assertEqual(self.get(category, limit=limit).status_code, 422)
                self.assertRaises(
                    Problem, self.f.market.events, category=category, limit=limit
                )
            self.assertEqual(count, len(self.calls))
            second = self.get(category, **opts, cursor=token).json()
            self.assertEqual(second["items"], [])
            self.assertIsNone(second["cursor"])
            self.assertEqual(self.calls[-1][1]["cursor"], "same+token/=")
            with self.db.db() as c:
                c.execute("update page_refs set expires=0")
            self.assertEqual(self.get(category, **opts, cursor=token).status_code, 422)

    def test_old_admin_maximum_clamped_and_new_invalid_duration_rejected(self):
        data = control.defaults(self.f.cfg).model_dump() | {
            "max_days": 365,
            "paused": True,
        }
        with self.db.db() as c:
            c.execute(
                "insert or replace into controls values(1,?)", (json.dumps(data),)
            )
            policy = control.settings(c, self.f.cfg)
            self.assertEqual(policy.max_days, 180)
            self.assertTrue(policy.paused)
        self.assertEqual(
            self.web.post(
                OP + "settings",
                headers=self.uid(ADMIN),
                json={"version": 0, "settings": data | {"max_days": 181}},
            ).status_code,
            422,
        )
        self.assertEqual(self.get("gifts", days=181).status_code, 422)
        for path in ("/v1/quote", "/v1/orders"):
            self.assertEqual(
                self.web.post(
                    path,
                    headers=self.uid(),
                    json={
                        "item": ITEM,
                        "days": 181,
                        **({"total": 5} if path.endswith("orders") else {}),
                    },
                ).status_code,
                422,
            )
        self.assertFalse(self.calls)

    def test_supported_filters_types_and_duration_boundaries(self):
        for category in types.PREVIEW:
            for param in ("model", "backdrop", "symbol", "collection_address"):
                self.assertEqual(self.get(category, **{param: "x"}).status_code, 422)
        for v in ("false", "true"):
            self.assertEqual(self.get("numbers", include_sellable=v).status_code, 422)
        self.assertEqual(self.get("usernames", include_sellable=True).status_code, 403)
        for category, lo in (("numbers", 34), ("usernames", 1)):
            self.raw[category]["max_duration"] = 200 * DAY
            for n in (lo - 1, 181):
                self.assertEqual(self.get(category, days=n).status_code, 422)
            for n in (lo, 180):
                item = self.get(category, days=n).json()["items"][0]
                self.assertEqual((item["min"], item["max"]), (lo, 180))
                self.assertFalse(item["activation"])
                self.assertNotIn("daily_uzs", item)
        self.raw["numbers"]["max_duration"] = 33 * DAY
        self.raw["numbers"]["min_duration"] = DAY
        self.assertEqual(self.get("numbers").json()["items"], [])
        self.raw["numbers"].update(max_duration=36 * DAY - 1, min_duration=34 * DAY + 1)
        item = self.get("numbers").json()["items"][0]
        self.assertEqual((item["min"], item["max"]), (35, 35))

    def test_preview_isolated_from_gift_cache_no_code_or_purchase_route(self):
        for category in types.PREVIEW:
            row = self.get(category).json()["items"][0]
            self.assertEqual(row["category"], category)
            self.assertNotIn("0000 0135", json.dumps(row))
            for path in ("/v1/quote", "/v1/orders"):
                request = {"item": ITEM, "days": 34}
                if path.endswith("orders"):
                    request["total"] = 22
                self.assertEqual(
                    self.web.post(path, headers=self.uid(), json=request).status_code,
                    409,
                )
                self.assertEqual(
                    self.web.post(
                        path, headers=self.uid(), json=request | {"category": category}
                    ).status_code,
                    422,
                )
                self.assertEqual(
                    self.web.post(
                        path + "?category=" + category, headers=self.uid(), json=request
                    ).status_code,
                    422,
                )
            self.assertRaises(
                Problem, self.f.market.transaction, ITEM, 34, 10, category=category
            )
            self.assertRaises(
                Problem, self.f.market.display, USER, ITEM, category=category
            )
        self.assertFalse(any("login-code" in r.path for r in self.web.app.routes))
        self.assertRaises(Problem, self.f.market.call, "numbers/unsupported/")
        self.assertFalse(self.f.calls)
        self.assertFalse(self.f.db.orders(USER))
        self.assertTrue(
            all(p in (ROOT + "numbers/", ROOT + "usernames/") for p, _ in self.calls)
        )

    def test_recheck_stale_price_owner_expiry_and_foreign_user(self):
        for category in types.PREVIEW:
            item = self.get(category).json()["items"][0]
            data = {"item": ITEM, "days": item["min"], "revision": item["revision"]}
            check = lambda uid=USER, category=category, data=data: self.web.post(
                ROOT + category + "/check", json=data, headers=self.uid(uid)
            )
            self.assertEqual(check(OTHER).status_code, 404)
            self.assertEqual(check().json()["activation"], False)
            for patch_data in (
                {"price_per_day": "6000000000"},
                {"owner": SECOND},
                {"listed_at": self.t},
            ):
                with patch.dict(self.raw[category], patch_data):
                    self.assertEqual(check().status_code, 409)
            self.pages[category, None] = {"items": [], "cursor": None}
            self.assertEqual(check().status_code, 409)
            with self.db.db() as c:
                c.execute("update preview_views set expires=0")
            self.assertEqual(check().status_code, 404)
        self.assertFalse(self.f.calls)

    def test_separate_event_replay_restart_empty_retention_and_sale(self):
        self.start(allow_sellable=True)
        for category in types.CATEGORIES:
            self.pages[category, None] = {
                "items": [self.raw[category]],
                "cursor": "sharedPage",
            }
            self.pages[category, "sharedPage"] = {"items": [], "cursor": None}
            self.step(category)
            self.step(category)
            self.step(
                category,
                "initial",
                [
                    self.event(category),
                    self.event(category, "cancel"),
                    self.event(category),
                ],
            )
            self.assertNotIn("cursor", self.calls[-1][1])
            self.assertEqual(self.calls[-1][1]["category"], category)
            self.db = Store(self.f.cfg)
            self.assertEqual(self.step(category, "initial", []), "idle")
            self.assertEqual(self.calls[-1][1]["cursor"], "initial")
            self.pages[category, None]["cursor"] = None
        self.f.book()
        self.assertTrue(self.f.settle(self.f.oid))
        self.f.activate(self.f.oid)
        self.t = int(time.time())
        self.step(
            "usernames",
            "sale",
            [
                self.event("usernames", "rented", is_sellable_during_rent=True),
                self.event("usernames", "cancel"),
            ],
        )
        self.step(
            "numbers",
            "sale",
            [self.event("numbers", "rented"), self.event("numbers", "cancel")],
        )
        self.assertEqual(self.db.get(self.f.oid)["status"], "active")
        for category in types.PREVIEW:
            report = self.web.get(
                OP + "feed", params={"category": category}, headers=self.uid(ADMIN)
            ).json()
            self.assertEqual(report["ended_early"], 1)
            self.assertEqual(report["check_gram_return"], int(category == "usernames"))
            self.assertEqual(self.get(category).json()["items"], [])
        self.assertNotIn("refundStarPayment", self.f.calls)
        with self.db.db() as c:
            c.execute("update feed_state set progress=0 where category='numbers'")
        self.step("numbers")
        self.assertEqual(self.calls[-1][0], ROOT + "numbers/")
        with self.db.db() as c:
            self.assertEqual(feed.state(c, "usernames")["cursor"], "sale")
            self.assertEqual(feed.state(c, "gifts")["cursor"], "initial")
            self.assertNotIn("0000 0135", "\n".join(c.iterdump()))

    def test_invalid_page_rollback_stale_feed_and_changed_price(self):
        for category in types.PREVIEW:
            self.sync(category)
            self.step(category, "x", [self.event(category)])
            self.assertRaises(
                Problem,
                self.step,
                category,
                "y",
                [
                    self.event(category, "cancel"),
                    self.event(category) | {"category": "gifts"},
                ],
            )
            self.assertEqual(len(self.get(category).json()["items"]), 1)
            self.events[category] = 503
            self.assertRaises(Problem, self.step, category)
            with self.db.db() as c:
                self.assertEqual(feed.state(c, category)["cursor"], "x")
            self.step(category, "y", [self.event(category, price_per_day="7000000000")])
            self.assertEqual(self.get(category).json()["items"], [])
            self.step(category, "z", [self.event(category)])
            with self.db.db() as c:
                c.execute(
                    "update feed_state set updated=0 where category=?", (category,)
                )
            self.assertEqual(self.get(category).json()["items"], [])
            self.events[category] = 410
            self.assertEqual(self.step(category), "reset")

    def test_number_reminder_extension_expiry_no_sale_or_auto_refund(self):
        self.sync("numbers")
        t = self.t
        self.assertRaises(
            Problem,
            self.step,
            "numbers",
            "invalid",
            [self.event("numbers", "rented", duration=33 * DAY)],
        )
        end = t + 34 * DAY
        self.step("numbers", "e1", [self.event("numbers", "rented", end_time=end)])

        def report(moment):
            with self.db.db() as c:
                return feed.report(c, "numbers", lambda: moment)

        self.assertEqual(report(end - 3 * DAY - 1)["notice_due"], 0)
        self.assertEqual(report(end - 3 * DAY)["notice_due"], 1)
        self.step(
            "numbers",
            "e2",
            [self.event("numbers", "rented", is_extend=True, end_time=end + DAY)],
        )
        self.assertEqual(report(end - 3 * DAY)["notice_due"], 0)
        self.assertEqual(report(end + DAY)["expired"], 1)
        self.assertEqual(report(end + DAY)["notice_due"], 0)
        self.t = end + DAY
        self.step("numbers", "e3", [self.event("numbers", "cancel")])
        self.assertEqual(report(self.t)["ended_early"], 0)
        self.assertEqual(self.get("numbers").json()["items"], [])
        self.assertRaises(Problem, types.timeline, "numbers", end, sellable=True)
        self.assertFalse(
            types.timeline("usernames", end, at=t, cancelled=t, sellable=True)[
                "automatic_refund"
            ]
        )
        self.assertFalse(self.f.sent)

    def test_owner_listing_units_strict_shapes_and_two_operations(self):
        for category in types.CATEGORIES:
            path = OP + "listings/" + category + "/preview"
            row = listing(category)
            for action in ("rent-out", "update-settings"):
                data = {"action": action, "items": [row]}
                self.assertEqual(
                    self.web.post(path, headers=self.uid(), json=data).status_code, 403
                )
                res = self.web.post(path, headers=self.uid(ADMIN), json=data)
                self.assertEqual(res.status_code, 200)
                plan = res.json()
                self.assertEqual(plan["path"], ROOT + category + "/" + action + "/")
                self.assertEqual(plan["body"]["items"], [row])
                self.assertFalse(plan["submitted"])
                self.assertFalse(plan["owner_verified"])
                wallet = self.f.cfg.wallet
                proof = {ITEM: {"owner": wallet, "category": category}}
                self.assertEqual(
                    contracts.verify_owner(plan, proof, wallet, wallet), wallet
                )
                for wrong in (
                    {},
                    {ITEM: {"owner": SECOND, "category": category}},
                    {ITEM: {"owner": wallet, "category": "incorrect"}},
                ):
                    self.assertRaises(
                        Problem, contracts.verify_owner, plan, wrong, wallet, wallet
                    )
                self.assertRaises(
                    Problem, contracts.verify_owner, plan, proof, wallet, SECOND
                )

                def mock(req, plan=plan):
                    self.assertEqual(req.url.path, plan["path"])
                    self.assertEqual(json.loads(req.content), plan["body"])
                    return httpx.Response(200, json={"transaction": {"messages": []}})

                simulation = contracts.simulate_owner(
                    httpx.MockTransport(mock),
                    category,
                    contracts.ListingDraft(**data),
                    proof,
                    token_wallet=wallet,
                    signer=wallet,
                )
                self.assertTrue(simulation["mock_only"])
                self.assertFalse(simulation["submitted"])
                self.assertFalse(simulation["transaction_verified"])
        self.assertFalse(self.calls)

    def test_listing_rejected_number_sale_discounts_duplicates_and_boundaries(self):
        for category in types.CATEGORIES:
            row = listing(category)
            path = OP + "listings/" + category + "/preview"
            bad = [
                row | {"min_duration": types.floor_days(category) * DAY - 1},
                row | {"max_duration": 181 * DAY},
                row | {"price_per_day": 0.001},
                row | {"max_duration": 179 * DAY + 1},
                row | {"price_per_day": "1000000000"},
            ]
            if category == "numbers":
                bad.extend(
                    row | {k: False}
                    for k in (
                        "sale_during_rent",
                        "sale_price",
                        "discount_pd",
                        "is_auto_relist",
                    )
                )
            else:
                bad.extend(
                    [
                        row | {"discount_pd": 50.1},
                        row | {"discount_pd": 0.11},
                        row | {"sale_during_rent": True},
                    ]
                )
            for batch in [[x] for x in bad] + [[], [row, row], [row] * 31]:
                res = self.web.post(
                    path,
                    headers=self.uid(ADMIN),
                    json={"action": "rent-out", "items": batch},
                )
                self.assertIn(res.status_code, (403, 422))
        self.assertFalse(self.calls)

    def test_early_sale_opt_in_policy_and_unsupported_number_flag(self):
        self.start(allow_sellable=True)
        self.raw["usernames"]["is_sellable_during_rent"] = True
        self.assertFalse(self.get("usernames").json()["items"])
        r = self.get("usernames", include_sellable=True).json()
        self.assertTrue(r["items"][0]["sellable"])
        self.assertIn("GRAM", r["policy"]["warning"])
        self.raw["numbers"]["is_sellable_during_rent"] = True
        self.assertEqual(self.get("numbers").status_code, 502)
        data = contracts.ListingDraft(
            action="update-settings",
            items=[listing("usernames") | {"sale_price": 18, "sale_during_rent": True}],
        )
        self.assertRaises(Problem, contracts.draft, "usernames", data, True)
        data.items[0]["sale_price"] = 20
        plan = contracts.draft("usernames", data, True)
        self.assertTrue(plan["requires_fee_check"])
        inv = {ITEM: {"owner": OWNER, "category": "usernames", "active": True}}
        self.assertRaises(Problem, contracts.verify_owner, plan, inv, OWNER, OWNER)

    def test_fragment_requires_wallet_proof_and_is_separate_from_telegram_display(self):
        f = self.f
        f.active()
        params = {
            "consent": True,
            "token_wallet": f.cfg.wallet,
            "signer": f.cfg.wallet,
            "network": "-239",
        }

        def plan(**changes):
            return contracts.fragment_plan(
                self.db, ADMIN, USER, f.oid, **(params | changes)
            )

        self.assertRaises(
            Problem, contracts.fragment_plan, self.db, ADMIN, OTHER, f.oid, **params
        )
        self.assertRaises(
            Problem, contracts.fragment_plan, self.db, OTHER, USER, f.oid, **params
        )
        for bad in [
            {"consent": False},
            {"token_wallet": SECOND},
            {"signer": SECOND},
            {"network": "-3"},
        ]:
            self.assertRaises(Problem, plan, **bad)
        active = plan()
        self.assertEqual(active["path"], ROOT + ITEM + "/tonconnect/")
        self.assertTrue(active["requires_token_owner_transaction"])
        self.assertFalse(active["transaction_verified"])
        self.assertFalse(active["activation"])
        self.assertFalse(active["displayed"])

        def mock(req):
            self.assertEqual(req.url.path, active["path"])
            self.assertEqual(list(json.loads(req.content)), ["tonconnect_url"])
            return httpx.Response(200, json={"status": "synthetic"})

        def probe(transport, **updates):
            return contracts.simulate_fragment(
                transport, self.db, ADMIN, USER, f.oid, **(params | updates)
            )

        result = probe(httpx.MockTransport(mock))
        self.assertEqual(result, active | {"mock_only": True})
        self.assertRaises(Problem, probe, None)
        self.assertRaises(
            Problem, probe, httpx.MockTransport(lambda req: httpx.Response(503))
        )
        self.assertRaises(
            Problem,
            probe,
            httpx.MockTransport(lambda req: self.fail("wrong signer")),
            signer=SECOND,
        )
        self.assertFalse(
            probe(
                httpx.MockTransport(
                    lambda req: httpx.Response(
                        200, json={"status": "success", "activated": True}
                    )
                )
            )["activation"]
        )
        self.assertFalse(any("/tg/" in path for path, _ in self.calls))
        self.assertEqual(self.db.get(f.oid)["status"], "active")
        with self.db.db() as c:
            c.execute("update funding set tx=null where oid=?", (f.oid,))
        self.assertRaises(Problem, plan)
        with self.db.db() as c:
            c.execute("update funding set tx=? where oid=?", ("a" * 64, f.oid))
            c.execute("update orders set end=1 where id=?", (f.oid,))
        self.assertRaises(Problem, plan)

    def test_category_tamper_cannot_activate_display_or_sign(self):
        f = self.f
        f.active()
        gift = json.loads(f.db.get(f.oid)["gift"])
        for category in types.PREVIEW:
            with self.db.db() as c:
                c.execute(
                    "update orders set gift=? where id=?",
                    (json.dumps(gift | {"category": category}), f.oid),
                )
            self.assertRaises(
                Problem,
                contracts.fragment_plan,
                self.db,
                ADMIN,
                USER,
                f.oid,
                consent=True,
                token_wallet=f.cfg.wallet,
                signer=f.cfg.wallet,
                network="-239",
            )
            self.assertEqual(
                self.web.post(
                    "/v1/orders/" + f.oid + "/display",
                    headers=self.uid(),
                    json={"consent": True},
                ).status_code,
                403,
            )
            self.assertEqual(
                self.web.post(
                    "/v1/profile/connect", headers=self.uid(), json={"consent": True}
                ).status_code,
                409,
            )
        self.assertFalse(any("/tg/" in path for path, _ in self.calls))
        self.assertEqual(types.FRAGMENT, ("gifts", "usernames"))
        self.assertFalse(any("/display/" in path for path, _ in self.calls))

    def test_paid_gift_cancelled_before_prepare_exactly_one_customer_refund(self):
        f = self.f
        self.sync("gifts")
        f.book()
        self.assertTrue(f.settle(f.oid))
        self.step("gifts", "cancelled", [self.event("gifts", "cancel")])
        self.assertEqual(f.operator("prepare").status_code, 409)
        self.assertFalse(any(path.endswith("/pay/") for path, _ in self.calls))
        self.assertEqual(f.operator("refund", USER).status_code, 403)
        self.assertEqual(f.operator("refund").status_code, 200)
        self.assertEqual(f.operator("refund").status_code, 409)
        self.assertEqual(f.calls.count("refundStarPayment"), 1)
        ledger = self.web.get(OP + f.oid + "/statement", headers=self.uid(ADMIN)).json()
        self.assertEqual(ledger["customer"]["net"], 0)
        self.assertIsNone(ledger["operator"]["returned"])

    def test_expired_gift_no_display_no_auto_refund(self):
        f = self.f
        f.active()
        with patch("app.store.now", return_value=self.t + 3 * DAY):
            self.assertEqual(
                self.web.post(
                    "/v1/orders/" + f.oid + "/display",
                    headers=self.uid(),
                    json={"consent": True},
                ).status_code,
                409,
            )
        self.assertEqual(self.db.get(f.oid)["status"], "finished")
        self.assertEqual(f.operator("refund").status_code, 409)
        self.assertNotIn("refundStarPayment", f.calls)

    def test_bot_read_only_no_private_number_or_booking(self):
        for command in ("/usernames", "/numbers"):
            message = self.f.msg(command)
            text = fixture.body(message)
            self.assertIn("Faqat ko‘rish", text)
            self.assertNotIn("0000 0135", text)
            self.assertNotIn("Band qilish", text)
            self.assertFalse(any("url" in b for b in fixture.buttons(message)))
        self.assertNotIn("createInvoiceLink", self.f.calls)

    def test_v51_feed_upgrade_preserves_gift_checkpoint(self):
        with sqlite3.connect(":memory:") as c:
            c.row_factory = sqlite3.Row
            c.executescript("""
            create table feed_state(id integer primary key,phase text,cursor text,started integer,progress integer,updated integer,seq integer);
            create table feed_items(item text primary key,kind text,body text,ts integer,cancelled integer);
            create table feed_seen(phase text,cursor text,primary key(phase,cursor));
            insert into feed_state values(1,'poll','gift_cursor',1,1,1,1);
            insert into feed_items values('item','cancel','{}',1,1);
            insert into feed_seen values('events','gift_cursor');
            """)
            c.execute("begin immediate")
            feed.upgrade(c)
            feed.upgrade(c)
            self.assertEqual(feed.state(c)["cursor"], "gift_cursor")
            self.assertIsNone(feed.state(c, "numbers"))
            self.assertEqual(
                c.execute("select category from feed_items").fetchone()[0], "gifts"
            )
