"""Optional Bot API ingress. Polling stays the default. No setWebhook calls."""

import hashlib
import hmac
import json
import sqlite3
import time

from fastapi import Request
from starlette.concurrency import run_in_threadpool

from .bot import handle
from .provider import Problem, require
from .telegram import unique_fields

PATH = "/telegram/webhook"
HEADER = "X-Telegram-Bot-Api-Secret-Token"
INVALID = "Telegram yangilanishi mos emas."
BUSY = "Yangilanish hali tasdiqlanmadi."


def valid_uid(uid):
    return type(uid) is int and 0 < uid < 2**53


def text(value, limit):
    return isinstance(value, str) and 0 < len(value) <= limit


def payment(p, query=False):
    return (
        isinstance(p, dict)
        and type(p.get("total_amount")) is int
        and p["total_amount"] > 0
        and text(p.get("invoice_payload"), 128)
        and text(p.get("currency"), 3)
        and text(p.get("id" if query else "telegram_payment_charge_id"), 512)
    )


def validate(u):
    require(
        isinstance(u, dict)
        and type(u.get("update_id")) is int
        and 0 <= u["update_id"] < 2**63,
        INVALID,
        400,
    )
    kinds = set(u) - {"update_id"}
    require(
        len(kinds) == 1
        and kinds <= {"message", "callback_query", "pre_checkout_query"},
        INVALID,
        400,
    )
    kind = kinds.pop()
    event = u[kind]
    require(isinstance(event, dict), INVALID, 400)
    sender = event.get("from")
    uid = sender.get("id") if isinstance(sender, dict) else None
    if kind == "pre_checkout_query":
        require(
            valid_uid(uid) and not sender.get("is_bot") and payment(event, True),
            INVALID,
            400,
        )
        return False
    msg = event if kind == "message" else event.get("message")
    require(isinstance(msg, dict) and isinstance(msg.get("chat"), dict), INVALID, 400)
    chat = msg["chat"]
    require(chat.get("type") == "private" and valid_uid(chat.get("id")), INVALID, 403)
    if kind == "message" and "refunded_payment" in event:
        require(
            "successful_payment" not in event and payment(event["refunded_payment"]),
            INVALID,
            400,
        )
        return True
    require(
        valid_uid(uid) and uid == chat["id"] and not sender.get("is_bot"), INVALID, 403
    )
    if kind == "callback_query":
        require(
            text(event.get("id"), 512) and text(event.get("data"), 64), INVALID, 400
        )
        return False
    if "successful_payment" in event:
        require(payment(event["successful_payment"]), INVALID, 400)
        return True
    require(isinstance(event.get("text", ""), str), INVALID, 400)
    return False


def process(u, db, bot, market, received):
    safe_retry = validate(u)
    update = u["update_id"]
    digest = hashlib.sha256(
        json.dumps(u, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    t = int(time.time())
    with db.db(timeout=0.35) as c:
        prior = c.execute(
            "select * from telegram_updates where update_id=?", (update,)
        ).fetchone()
        if prior:
            require(prior["mark"] == digest, "Yangilanish mos kelmadi.", 409)
            if prior["done"]:
                return {"ok": True, "duplicate": True}
            # A retry must never restart the 10 second Telegram clock.
            if "pre_checkout_query" in u and t - prior["started"] >= 10:
                c.execute(
                    "update telegram_updates set done=1 where update_id=?", (update,)
                )
                return {"ok": True, "duplicate": True, "expired": True}
            # Only idempotent receipt accounting can be retried after a crash.
            # Never repeat an uncertain profile or operator action.
            require(safe_retry and prior["started"] <= t - 90, BUSY, 503)
            c.execute(
                "update telegram_updates set started=? where update_id=?", (t, update)
            )
        else:
            c.execute(
                "insert into telegram_updates values(?,?,?,0)", (update, digest, t)
            )
    handle(u, bot, db, market, received=received, background=True)
    with db.db(timeout=0.35) as c:
        c.execute(
            "update telegram_updates set done=1 where update_id=? and started=?",
            (update, t),
        )
    return {"ok": True, "duplicate": False}


def routes(api, db, bot, market):
    cfg = db.cfg
    if cfg.mode != "live" or cfg.transport != "webhook":
        return

    @api.post(PATH, include_in_schema=False)
    async def receive(request: Request):
        received = time.monotonic()
        values = request.headers.getlist(HEADER)
        require(
            cfg.webhook_secret
            and request.headers.get("host", "").lower() == cfg.url[8:]
            and len(values) == 1
            and not request.query_params
            and hmac.compare_digest(values[0].encode(), cfg.webhook_secret.encode()),
            "Webhook ruxsati yo‘q.",
            403,
        )
        require(
            request.headers.get("content-type", "").split(";")[0].strip().lower()
            == "application/json",
            INVALID,
            415,
        )
        payload = bytearray()
        async for chunk in request.stream():
            require(len(payload) + len(chunk) <= 65536, INVALID, 413)
            payload.extend(chunk)
        try:
            update = json.loads(
                payload.decode("utf-8"), object_pairs_hook=unique_fields
            )
        except (UnicodeError, ValueError, RecursionError):
            raise Problem(INVALID, 400) from None
        try:
            return await run_in_threadpool(process, update, db, bot, market, received)
        except (RecursionError, UnicodeError):
            raise Problem(INVALID, 400) from None
        except sqlite3.Error:
            raise Problem(BUSY, 503) from None
