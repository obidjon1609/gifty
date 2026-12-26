"""End-to-end v5 contract checks. All HTTP clients use synthetic responses."""

import copy
import json
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import fixture
import httpx
import test_gifty as old
import trace_sample as chain
from api_client import TestClient

from app import feed, rental
from app.bot import handle
from app.main import create_app
from app.provider import Market, Problem
from app.store import Store
from app.telegram import Telegram

ITEM, USER, ADMIN = old.ITEM, old.USER, old.ADMIN
SECOND = "0:" + "9" * 64
CONSENT = {"consent": True}
OP = "/v1/operator/"


class Tests(unittest.TestCase):
    def setUp(self):
        f = self.f = fixture.Sandbox()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.db = f.db
        self.h = f.headers
        self.web = f.web
        self.t = old.CLOCK()
        self.calls = []

    def init(self, provider, **changes):
        f = self.f
        f.cfg = replace(f.cfg, **changes)
        f.market = Market(f.cfg, httpx.MockTransport(provider))
        f.web = self.web = TestClient(create_app(f.cfg, f.market, f.tg, f.reader))
        self.db = f.db = f.web.app.state.store

    def step(self, market=None):
        return feed.step(self.db, market or self.f.market, lambda: self.t)

    def event(self, kind="put_on_rent", **data):
        body = {
            "min_duration": 86400,
            "max_duration": 90 * 86400,
            "attributes": self.f.raw["attributes"],
            "price_per_day": "100000000",
            "discount_per_day": 0,
            "listed_at": None,
            "is_sellable_during_rent": False,
        }
        if kind == "rented":
            body.update(
                rented_by=self.f.cfg.wallet,
                duration=172800,
                end_time=self.t + 172800,
                is_extend=False,
                extend_duration=0,
            )
        if kind == "cancel":
            body = {"real_owner": SECOND}
        return {
            "address": ITEM,
            "name": "Star Box #12",
            "collection_address": SECOND,
            "ts": self.t,
            "type": kind,
            "type_data": body | data,
        }

    def event_page(self, cursor, events):
        with patch.object(
            self.f.market, "events", return_value={"cursor": cursor, "items": events}
        ):
            return self.step()

    def state(self):
        with self.db.db() as c:
            return feed.state(c)

    def activate(self):
        f = self.f
        f.book()
        self.assertTrue(f.settle(f.oid))
        f.activate(f.oid)
        return f.oid

    def test_cursor_100_preserved_sort_filter_and_last_page(self):
        def source(req):
            params = dict(req.url.params)
            self.calls.append(params)
            self.assertTrue(req.url.path.endswith("/rent/gifts/"))
            if not params.get("cursor"):
                rows = [
                    self.f.raw
                    | {
                        "nft_address": "0:" + format(i, "064x"),
                        "nft_name": f"Star Box #{i}",
                    }
                    for i in range(100)
                ]
                return httpx.Response(
                    200, json={"items": rows, "cursor": "next+/\u003d"}
                )
            return httpx.Response(200, json={"items": [self.f.raw], "cursor": None})

        self.init(source)
        fetch = lambda **q: self.web.get("/v1/gifts", headers=self.h(), params=q)
        opts = {"sort_by": "price_per_day", "model": "Ice", "limit": 100}
        first = fetch(**opts).json()
        self.assertEqual(len(first["items"]), 100)
        self.assertEqual(fetch(cursor=first["cursor"]).status_code, 422)
        second = fetch(**opts, cursor=first["cursor"]).json()
        self.assertEqual((len(second["items"]), second["cursor"]), (1, None))
        self.assertNotIn("cursor", self.calls[0])
        self.assertEqual(self.calls[1]["cursor"], "next+/=")
        self.assertNotEqual(self.calls[1]["cursor"], first["cursor"])
        for req in self.calls:
            self.assertEqual(
                (req["limit"], req["include_sellable"], req["sort_by"], req["model"]),
                ("100", "false", "price_per_day", "Ice"),
            )
        for limit in (0, 101):
            self.assertEqual(fetch(limit=limit).status_code, 422)
            self.assertRaises(Problem, self.f.market.events, None, limit)
            self.assertRaises(Problem, self.f.market.catalog, "", limit=limit)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(fetch(include_sellable="true").status_code, 403)

    def test_contract_summary_and_pagination_recheck(self):
        doc = json.loads(Path("docs/marketapp-contract.json").read_text())
        self.assertFalse(
            set(doc["schemas"]["RentItem"]["required"]) - self.f.raw.keys()
        )
        self.assertEqual(
            doc["routes"]["/v1/rent/gifts/"]["parameters"]["limit"]["maximum"], 100
        )
        self.assertEqual(
            doc["schemas"]["RentEventTypeEnum"]["enum"],
            ["put_on_rent", "rented", "cancel"],
        )
        self.assertEqual(
            set(doc["schemas"]["PayRentNFTBody"]["fields"]),
            {"duration", "sale_during_rent", "price_per_day"},
        )
        self.f.book()
        g = self.db.cached(ITEM)

        def serve(cursor, **kwargs):
            i = int(cursor or 0)
            self.assertEqual(kwargs["limit"], 100)
            return ([g], None) if i == 4 else ([], str(i + 1))

        with patch.object(self.f.market, "catalog", side_effect=serve) as mock:
            self.assertEqual(rental.confirm_offer(self.f.market, g, 2)["id"], ITEM)
            self.assertEqual(mock.call_count, 5)

    def test_ledger_rejects_late_activation_and_wrong_renter(self):
        f = self.f
        self.step()
        self.event_page(None, [])
        f.book()
        self.assertTrue(f.settle(f.oid))
        f.operator("prepare").raise_for_status()
        f.evidence()
        self.t = old.CLOCK()
        f.rented = [f.raw | {"duration": 172800, "end_time": self.t + 172800}]
        self.event_page("new1", [self.event("rented", rented_by=SECOND)])
        self.assertEqual(f.operator("reconcile").json()["status"], "review")

    def test_signing_window_expiry_and_no_blind_resubmit(self):
        f = self.f
        f.book()
        self.assertTrue(f.settle(f.oid))
        f.operator("prepare").raise_for_status()
        until = self.db.get(f.oid)["tx_until"]
        with patch("app.main.now", return_value=until + 1):
            self.assertEqual(f.operator("refund").status_code, 409)
            self.assertEqual(f.operator("prepare").status_code, 409)
        self.assertEqual(f.operator("reconcile").json()["status"], "signing")
        self.assertEqual(sum(p.endswith("/pay/") for p in f.calls), 1)

    def test_proof_arriving_during_refund_stops_outgoing_refund(self):
        f = self.f
        f.book()
        self.assertTrue(f.settle(f.oid))
        f.operator("prepare").raise_for_status()
        until = self.db.get(f.oid)["tx_until"]

        def proof_during_lookup(item):
            self.assertEqual(item, ITEM)
            f.evidence()

        with (
            patch("app.main.now", return_value=until + 301),
            patch.object(f.market, "rented", side_effect=proof_during_lookup),
        ):
            self.assertEqual(f.operator("refund").status_code, 409)
        self.assertEqual(self.statement()["operator"]["tx"], chain.HASH)
        self.assertEqual(self.db.get(f.oid)["status"], "signing")
        self.assertNotIn("refundStarPayment", f.calls)

    def test_cursor_loop_explicit_error(self):
        with patch.object(
            self.f.market, "call", return_value={"cursor": "again", "items": []}
        ):
            self.assertRaises(Problem, self.f.market.catalog, "again")

    def test_snapshot_replay_in_order_empty_and_restart(self):
        def serve(req):
            params = dict(req.url.params)
            self.calls.append((req.url.path, params))
            n = len(self.calls)
            if n <= 2:
                return httpx.Response(
                    200,
                    json={"items": [self.f.raw], "cursor": "more" if n == 1 else None},
                )
            ev = [
                self.event(),
                self.event("rented"),
                self.event("cancel"),
                self.event(price_per_day="110000000"),
            ]
            return httpx.Response(
                200, json={"items": ev if n == 3 else [], "cursor": "live1"}
            )

        self.init(serve)
        for _ in range(3):
            self.assertEqual(self.step(), "more")
        self.assertEqual(self.state()["phase"], "replay")
        self.db = Store(self.f.cfg)
        self.assertEqual(self.step(), "idle")
        self.assertEqual(self.step(), "idle")
        self.assertEqual(self.state()["cursor"], "live1")
        self.assertEqual(self.state()["phase"], "poll")
        self.assertEqual(
            [x[1].get("cursor") for x in self.calls],
            [None, "more", None, "live1", "live1"],
        )
        self.assertEqual(self.calls[2][1], {"limit": "100", "category": "gifts"})
        with self.db.db() as c:
            row = c.execute("select * from feed_items").fetchone()
            self.assertEqual(row["kind"], "put_on_rent")
            self.assertEqual(json.loads(row["body"])["nano"], 110000000)
            self.assertEqual(
                c.execute("select count(*) from feed_items").fetchone()[0], 1
            )

    def test_feed_interruption_atomic_page_and_rebase(self):
        self.step()
        self.event_page("c1", [self.event()])
        self.event_page("c1", [])
        with patch.object(
            self.f.market.client, "request", side_effect=httpx.ReadTimeout("mock")
        ):
            self.assertRaises(Problem, self.step)
        self.assertEqual(self.state()["cursor"], "c1")
        self.assertRaises(
            Problem, self.event_page, "c2", [self.event("cancel"), {"bad": True}]
        )
        self.assertEqual(self.state()["cursor"], "c1")
        with self.db.db() as c:
            self.assertEqual(
                c.execute("select kind from feed_items").fetchone()[0], "put_on_rent"
            )
        self.event_page("c2", [self.event("cancel")])
        self.event_page("c3", [self.event("cancel")])
        self.assertEqual(
            self.web.get("/v1/gifts", headers=self.h()).json()["items"], []
        )
        self.t += feed.REBASE + 1
        self.step()
        self.assertIsNone(self.state()["cursor"])
        self.assertEqual(self.state()["phase"], "replay")
        self.assertTrue(self.f.calls[-1].endswith("/gifts/"))
        self.assertEqual(self.event_page(None, []), "idle")

    def test_cursor_rejected_then_fresh_snapshot(self):
        self.step()
        self.event_page("c1", [self.event("rented", is_extend=True)])
        self.event_page("c1", [])
        with patch.object(
            self.f.market.client, "request", return_value=httpx.Response(410)
        ):
            self.assertEqual(self.step(), "reset")
        self.assertEqual(self.state()["phase"], "snapshot")
        self.step()
        self.assertIsNone(self.state()["cursor"])
        self.assertEqual(self.state()["phase"], "replay")

    def test_events_block_stale_offer_at_checkout(self):
        self.step()
        self.event_page(None, [])
        self.f.book()
        self.event_page("c1", [self.event(price_per_day="500000000")])
        self.assertFalse(self.f.settle(self.f.oid))
        self.assertEqual(self.db.get(self.f.oid)["status"], "reserved")
        self.assertFalse(self.web.get("/v1/gifts", headers=self.h()).json()["items"])
        self.event_page("c2", [self.event()])
        self.assertTrue(self.f.settle(self.f.oid))

    def test_price_and_sale_terms_rechecked_at_checkout(self):
        f = self.f
        f.book()
        for update in (
            {"price_per_day": "120000000"},
            {"is_sellable_during_rent": True},
            {"max_duration": 86400},
            {"discount_per_day": 1},
        ):
            with patch.dict(f.raw, update):
                self.assertFalse(f.settle(f.oid))
                self.assertEqual(self.db.get(f.oid)["status"], "reserved")
        self.assertNotIn("refundStarPayment", f.calls)
        self.assertFalse(any(p.endswith("/pay/") for p in f.calls))

    def test_precheckout_replay_rechecks_without_extending_deadline(self):
        f = self.f
        f.book()

        def repeat(q):
            handle({"pre_checkout_query": q}, f.tg, f.db, f.market)
            self.assertEqual(f.sent[-1][0], "answerPreCheckoutQuery")
            return f.sent[-1][1]["ok"]

        self.assertTrue(repeat(f.q))
        expires = f.db.get(f.oid)["expires"]
        self.assertFalse(repeat(f.q | {"id": "different"}))
        with patch.dict(f.raw, price_per_day="110000000"):
            self.assertFalse(repeat(f.q))
        self.assertTrue(repeat(f.q))
        self.assertEqual(f.db.get(f.oid)["expires"], expires)
        self.assertEqual(f.db.get(f.oid)["status"], "checkout")
        self.assertEqual(f.operator("prepare").status_code, 409)

    def test_telegram_channel_quote_invoice_and_denied_methods(self):
        f = self.f
        h = self.h()
        info = self.web.get("/v1/me", headers=h).json()
        self.assertEqual(info["methods"], ["stars"])
        offer = self.web.get("/v1/gifts", headers=h).json()["items"][0]
        for k in ("nano", "daily_uzs", "owner"):
            self.assertNotIn(k, offer)
        self.assertEqual(
            self.web.post(
                "/v1/quote?currency=UZS", headers=h, json={"item": ITEM, "days": 2}
            ).status_code,
            403,
        )
        for method in ("click", "payme", "crypto", "ton"):
            self.assertIn(
                self.web.post(
                    "/v1/orders", headers=h, json=f.order | {"method": method}
                ).status_code,
                (403, 422),
            )
        self.assertNotIn("createInvoiceLink", f.calls)
        f.book()
        invoice = next(x for m, x in f.sent if m == "createInvoiceLink")
        self.assertEqual(
            (
                invoice["currency"],
                invoice["provider_token"],
                invoice["prices"][0]["amount"],
            ),
            ("XTR", "", 22),
        )
        for cmd in ("/start", "/rent", "/orders", "/terms", "/help"):
            text = json.dumps(f.msg(cmd), ensure_ascii=False).lower()
            for k in ("click", "payme", "crypto", "my.click.uz", "checkout.paycom"):
                self.assertNotIn(k, text)

    def test_test_server_prefix_without_network(self):
        tg = Telegram(
            replace(self.f.cfg, telegram_test=True),
            httpx.MockTransport(
                lambda r: (
                    self.calls.append(r.url.path.endswith("/test/getMe"))
                    or httpx.Response(200, json={"ok": True, "result": {"id": 1}})
                )
            ),
        )
        tg.call("getMe")
        self.assertEqual(self.calls, [True])

    def test_precheckout_stall_does_not_approve_later(self):
        f = self.f
        f.book()

        def blocked(*a, **kw):
            time.sleep(3.8)
            return [], None

        with patch.object(f.market, "catalog", side_effect=blocked):
            t = time.monotonic()
            handle({"pre_checkout_query": f.q}, f.tg, f.db, f.market)
            elapsed = time.monotonic() - t
            print(f"Mock pre-checkout stall rejected in {elapsed:.3f} s", flush=True)
            self.assertLess(elapsed, 6)
            self.assertEqual(f.sent[-1][0], "answerPreCheckoutQuery")
            self.assertFalse(f.sent[-1][1]["ok"])
            time.sleep(0.5)
            self.assertEqual(f.db.get(f.oid)["status"], "reserved")

    def test_service_only_after_receipt_duplicate_and_extra_refund(self):
        f = self.f
        f.book()
        t = time.monotonic()
        handle({"pre_checkout_query": f.q}, f.tg, f.db, f.market)
        elapsed = time.monotonic() - t
        print(f"Mock pre-checkout accepted in {elapsed:.3f} s", flush=True)
        self.assertLess(elapsed, 5)
        self.assertTrue(f.sent[-1][1]["ok"])
        self.assertEqual(f.operator("prepare").status_code, 409)
        self.assertEqual(self.db.get(f.oid)["status"], "checkout")

        def send(p):
            handle(
                {
                    "message": {
                        "chat": {"type": "private", "id": USER},
                        "from": {"id": USER},
                        "successful_payment": p,
                    }
                },
                f.tg,
                f.db,
                f.market,
            )

        send(f.payment)
        send(f.payment)
        send(f.payment | {"telegram_payment_charge_id": "second"})
        send(f.payment | {"telegram_payment_charge_id": "second"})
        self.assertEqual(self.db.get(f.oid)["status"], "paid")
        self.assertEqual(
            self.web.get(OP + "exceptions", headers=self.h()).status_code, 403
        )
        extra = self.web.get(OP + "exceptions", headers=self.h(ADMIN)).json()
        self.assertEqual(len(extra), 1)
        self.assertEqual(self.statement()["customer"]["all_net"], 44)
        path = OP + "exceptions/" + str(extra[0]["ref"]) + "/refund"
        self.assertEqual(self.web.post(path, headers=self.h()).status_code, 403)
        self.assertEqual(self.web.post(path, headers=self.h(ADMIN)).status_code, 200)
        self.assertEqual(self.web.post(path, headers=self.h(ADMIN)).status_code, 409)
        self.assertEqual(f.calls.count("refundStarPayment"), 1)
        self.assertEqual(self.statement()["customer"]["all_net"], 22)
        f.raw["price_per_day"] = "300000000"
        self.assertEqual(f.operator("prepare").status_code, 409)
        self.assertEqual(f.operator("refund").json()["status"], "refunded")
        self.assertEqual(f.operator("refund").status_code, 409)
        self.assertEqual(self.statement()["customer"]["net"], 0)
        self.assertEqual(f.calls.count("refundStarPayment"), 2)

    def test_unknown_refund_not_retried_receipt_resolves(self):
        f = self.f
        f.book()
        self.assertTrue(f.settle(f.oid))
        with patch.object(f.tg, "call", side_effect=Problem("timeout", 502)) as call:
            self.assertEqual(f.operator("refund").status_code, 502)
            self.assertEqual(f.operator("refund").status_code, 409)
            call.assert_called_once()
        receipt = f.payment | {"telegram_payment_charge_id": "mock-" + f.oid}
        handle(
            {
                "message": {
                    "chat": {"type": "private", "id": USER},
                    "refunded_payment": receipt,
                }
            },
            f.tg,
            f.db,
        )
        self.assertEqual(self.statement()["customer"]["net"], 0)

    def statement(self):
        return self.web.get(
            OP + self.f.oid + "/statement", headers=self.h(ADMIN)
        ).json()

    def proof(self, h=chain.HASH, kind="payment", uid=ADMIN):
        return self.web.post(
            OP + self.f.oid + "/proof",
            headers=self.h(uid),
            json={"kind": kind, "tx_hash": h},
        )

    def test_no_activation_without_operator_trace_and_exact_delivery(self):
        f = self.f
        f.book()
        self.assertTrue(f.settle(f.oid))
        tx = f.operator("prepare").json()
        self.assertEqual((tx["from"], tx["network"]), (f.cfg.wallet, "-239"))
        f.rented = [f.raw | {"duration": 172800, "end_time": old.CLOCK() + 172800}]
        self.assertEqual(f.operator("reconcile").json()["status"], "signing")
        self.assertEqual(self.proof(uid=USER).status_code, 403)
        self.assertEqual(
            self.web.get(OP + f.oid + "/statement", headers=self.h()).status_code, 403
        )
        self.assertEqual(self.proof().status_code, 404)
        valid = chain.transfer(f.cfg.wallet, ITEM, int(f.value))
        for mutate in (
            "wallet",
            "emulated",
            "abort",
            "recipient",
            "amount",
            "time",
            "payload",
            "child",
            "unlinked",
        ):
            bad = copy.deepcopy(valid)
            tx = bad["transaction"]
            m = tx["out_msgs"][0]
            if mutate == "wallet":
                tx["account"]["address"] = SECOND
            if mutate == "emulated":
                bad["emulated"] = True
            if mutate == "abort":
                tx["aborted"] = True
            if mutate == "recipient":
                m["destination"]["address"] = SECOND
            if mutate == "amount":
                m["value"] += 1
            if mutate == "time":
                tx["utime"] -= 900
            if mutate == "payload":
                m["raw_body"] = "abcd"
            if mutate == "unlinked":
                other = copy.deepcopy(bad["children"][0])
                other["transaction"]["hash"] = "4" * 64
                other["transaction"]["in_msg"]["hash"] = "5" * 64
                bad["children"].append(other)
            if mutate == "child":
                bad["children"] = []
            f.reader.rows["traces/" + chain.HASH] = bad
            self.assertNotEqual(self.proof().status_code, 200, mutate)
            self.assertIsNone(self.statement()["operator"]["tx"])
        f.reader.rows["traces/" + chain.HASH] = valid
        self.assertEqual(self.proof().status_code, 200)
        self.assertTrue(self.proof().json()["duplicate"])
        self.assertEqual(f.operator("reconcile").json()["status"], "active")
        self.assertEqual(self.statement()["operator"]["sent"], int(f.value))

    def test_early_sale_gram_and_stars_reconciled_separately(self):
        f = self.f
        f.raw["is_sellable_during_rent"] = True

        def transport(req):
            if req.url.path.endswith("/gifts/"):
                self.assertEqual(req.url.params["include_sellable"], "true")
                return httpx.Response(200, json={"items": [f.raw], "cursor": None})
            if req.url.path.endswith("/pay/"):
                self.assertTrue(json.loads(req.content)["sale_during_rent"])
                return httpx.Response(
                    200,
                    json={
                        "transaction": {
                            "validUntil": old.CLOCK() + 300,
                            "messages": [
                                {"address": ITEM, "amount": f.value, "payload": None}
                            ],
                        }
                    },
                )
            return f.provider(req)

        self.init(transport, allow_sellable=True)
        self.step()
        self.event_page(None, [])
        g = self.web.get("/v1/gifts?include_sellable=true", headers=self.h()).json()[
            "items"
        ][0]
        self.assertTrue(g["sellable"])
        self.assertEqual(
            self.web.post("/v1/orders", headers=self.h(), json=f.order).status_code, 422
        )
        res = self.web.post(
            "/v1/orders", headers=self.h(), json=f.order | {"accept_early_end": True}
        )
        f.oid = res.json()["id"]
        self.assertTrue(f.settle(f.oid))
        f.activate(f.oid)
        self.t = old.CLOCK() + 1
        self.event_page(
            "r1",
            [
                self.event(
                    "rented",
                    is_sellable_during_rent=True,
                    end_time=f.rented[0]["end_time"],
                )
            ],
        )
        self.assertEqual(f.db.get(f.oid)["status"], "active")
        f.rented = []
        self.event_page("r2", [self.event("cancel")])
        self.event_page("r3", [self.event("cancel")])
        st = self.statement()
        self.assertEqual(
            (st["status"], st["operator"]["return_state"], st["customer"]["net"]),
            ("review", "investigate", 22),
        )
        self.assertEqual(f.operator("refund").status_code, 409)
        for src, amount in [(SECOND, 200000000), (ITEM, 180000000), (ITEM, 200000000)]:
            f.reader.rows["traces/" + chain.RETURN] = chain.transfer(
                f.cfg.wallet, src, amount, self.t, True
            )
            r = self.proof(chain.RETURN, "return")
            self.assertEqual(
                r.status_code, 200 if src == ITEM and amount == 200000000 else 409
            )
        st = self.statement()
        self.assertEqual(st["customer"]["net"], 22)
        self.assertEqual(st["operator"]["returned"], 200000000)
        self.assertEqual(st["operator"]["observed_outflow"], 4000900)
        self.assertEqual(f.operator("refund").status_code, 200)
        self.assertEqual(self.statement()["customer"]["net"], 0)
        self.assertEqual(f.operator("refund").status_code, 409)
        self.assertEqual(f.calls.count("refundStarPayment"), 1)
