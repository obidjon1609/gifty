"""In-memory provider transports, synthetic accounts and a temporary database."""

import json
from dataclasses import replace

import httpx
import test_gifty as old
from api_client import TestClient

from app.bot import handle
from app.main import create_app
from app.provider import Market
from app.telegram import Telegram


class Sandbox(old.Suite):
    def setUp(self):
        super().setUp()
        self.cfg = replace(self.cfg, max_nano=10**11)
        self.raw.update(
            max_duration=90 * old.DAY,
            attributes=[
                {"trait_type": k, "value": v}
                for k, v in [("Model", "Ice"), ("Backdrop", "Navy"), ("Symbol", "Star")]
            ],
        )
        self.sent = []
        self.responses = []
        self.market = Market(self.cfg, httpx.MockTransport(self.provider))
        self.tg = Telegram(self.cfg, httpx.MockTransport(self.capture))
        self.web = TestClient(
            create_app(self.cfg, self.market, self.tg, ton_client=self.reader)
        )
        self.db = self.web.app.state.store

    def provider(self, req):
        if req.url.path.endswith(("/usernames/", "/numbers/")):
            numbers = req.url.path.endswith("/numbers/")
            row = dict(
                self.raw,
                nft_address="0:" + ("8" if numbers else "9") * 64,
                nft_name="+888 0000 0135" if numbers else "@test_sample",
                min_duration=34 * old.DAY if numbers else old.DAY,
                price_per_day="1100000000" if numbers else "100000000",
                attributes=[],
            )
            return httpx.Response(200, json={"items": [row], "cursor": None})
        if req.url.path.endswith("/tg/disconnect/"):
            return httpx.Response(200, json={"status": "disconnected"})
        return super().provider(req)

    def capture(self, req):
        method = req.url.path.split("/")[-1]
        self.sent.append((method, json.loads(req.content)))
        self.calls.append(method)
        if self.responses and method in (
            "sendMessage",
            "sendRichMessage",
            "createInvoiceLink",
        ):
            rejection = self.responses.pop(0)
            if rejection == "emoji":
                return httpx.Response(
                    400,
                    json={
                        "ok": False,
                        "error_code": 400,
                        "description": "Bad Request: CUSTOM_EMOJI_INVALID",
                    },
                )
            if rejection == "timeout":
                raise httpx.ReadTimeout("fixture")
            return httpx.Response(
                rejection, json={"ok": False, "error_code": rejection}
            )
        result = "https://t.me/$sandbox" if method == "createInvoiceLink" else True
        return httpx.Response(200, json={"ok": True, "result": result})

    def msg(self, text, uid=old.USER, chat_type="private"):
        chat = {"id": uid, "type": chat_type}
        self.sent.clear()
        if text.startswith("/"):
            event = {"message": {"chat": chat, "from": {"id": uid}, "text": text}}
        else:
            event = {
                "callback_query": {
                    "id": "local",
                    "from": {"id": uid},
                    "data": text,
                    "message": {"chat": chat},
                }
            }
        handle(event, self.tg, self.db, self.market)
        return self.sent[-1][1] if self.sent else {}

    def settle(self, oid):
        amount = self.db.get(oid, old.USER)["total"]
        info = {"currency": "XTR", "total_amount": amount, "invoice_payload": oid}
        q = dict(info, id="check-" + oid)
        q["from"] = {"id": old.USER}
        handle({"pre_checkout_query": q}, self.tg, self.db, self.market)
        if not self.sent[-1][1]["ok"]:
            return False
        payment = dict(info, telegram_payment_charge_id="mock-" + oid)
        event = {
            "message": {
                "from": {"id": old.USER},
                "chat": {"type": "private", "id": old.USER},
                "successful_payment": payment,
            }
        }
        handle(event, self.tg, self.db, self.market)
        handle(event, self.tg, self.db, self.market)
        return self.db.get(oid)["status"] == "paid"

    def activate(self, oid):
        self.oid = oid
        if self.db.get(oid)["status"] == "paid":
            self.operator("prepare").raise_for_status()
        self.rented = [
            dict(self.raw, duration=2 * old.DAY, end_time=old.CLOCK() + 2 * old.DAY)
        ]
        self.evidence()
        self.assertEqual(self.operator("reconcile").json()["status"], "active")


def buttons(msg):
    return [
        b for row in msg.get("reply_markup", {}).get("inline_keyboard", []) for b in row
    ]


def click(msg, label):
    return next(b["callback_data"] for b in buttons(msg) if label in b["text"])


def body(msg):
    return msg.get("text") or msg.get("rich_message", {}).get("html", "")
