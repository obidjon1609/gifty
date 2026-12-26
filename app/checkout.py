"""Independent website only. A browser redirect never confirms receipt of money."""

import base64
import hashlib
import hmac
import json
import re
from decimal import Decimal
from time import time
from urllib.parse import parse_qsl, urlencode

from fastapi import Request
from starlette.concurrency import run_in_threadpool

from . import feed
from .control import allowed
from .provider import Problem, require
from .store import now
from .telegram import unique_fields
from .web_login import is_web


def checkout_url(r, cfg):
    if r["method"] == "click":
        return "https://my.click.uz/services/pay?" + urlencode(
            {
                "service_id": cfg.click_service,
                "merchant_id": cfg.click_id,
                "amount": f"{r['total']}.00",
                "transaction_param": r["id"],
                "return_url": cfg.web_url + "/?orders=1",
            }
        )
    fields = f"m={cfg.payme_id};ac.order_id={r['id']};a={r['total'] * 100};l=uz;c={cfg.web_url}/?orders=1"
    return "https://checkout.paycom.uz/" + base64.b64encode(fields.encode()).decode()


def hold(c, r, provider, tx, started, deadline):
    key = provider + ":" + tx
    cur = c.execute(
        """INSERT INTO payments(method,tx,oid,amount,started,created)
        VALUES(?,?,?,?,?,?)""",
        (provider, tx, r["id"], 100 * r["total"], started, int(time() * 1000)),
    )
    c.execute(
        "UPDATE orders SET status='checkout',checkout=?,expires=? WHERE id=?",
        (key, deadline, r["id"]),
    )
    return cur.lastrowid


def finish(c, p):
    key = p["method"] + ":" + p["tx"]
    stamp = int(time() * 1000)
    one = c.execute(
        """UPDATE orders SET charge=?,status='paid' WHERE id=? AND status='checkout'
        AND method=? AND checkout=? AND total*100=? AND currency='UZS' AND expires>?""",
        (key, p["oid"], p["method"], key, p["amount"], now()),
    ).rowcount
    if one != 1:
        return False
    c.execute("UPDATE payments SET state=2,paid=? WHERE ref=?", (stamp, p["ref"]))
    c.execute("INSERT INTO payment_alerts(oid) VALUES (?)", (p["oid"],))
    return True


def cancel(c, p, reason):
    prior = "paid" if p["state"] == 2 else "checkout"
    target = "refunded" if prior == "paid" else "cancelled"
    one = c.execute(
        "UPDATE orders SET status=? WHERE id=? AND status=? AND checkout=?",
        (target, p["oid"], prior, p["method"] + ":" + p["tx"]),
    ).rowcount
    if not one:
        return False
    c.execute(
        "UPDATE payments SET state=?,reason=?,cancelled=? WHERE ref=?",
        (-p["state"], reason, int(time() * 1000), p["ref"]),
    )
    return True


def by_tx(c, provider, tx):
    return c.execute(
        "SELECT * FROM payments WHERE method=? AND tx=?", (provider, tx)
    ).fetchone()


def recheck(db, oid, method):
    from .rental import confirm_offer

    if not isinstance(oid, str):
        return False
    with db.db() as c:
        r = available(c, db.cfg, oid, method)
    if not r:
        return False
    try:
        confirm_offer(db.market, json.loads(r["gift"]), r["days"], timeout=1.25)
        return True
    except Problem:
        return False


def available(c, cfg, oid, method):
    r = c.execute(
        "SELECT * FROM orders WHERE id=? AND currency='UZS' AND method=?", (oid, method)
    ).fetchone()
    if (
        r
        and r["status"] == "reserved"
        and r["expires"] > now()
        and allowed(c, cfg, r["uid"], r["item"])
        and r["invoice"]
        and (cfg.allow_sellable or not json.loads(r["gift"]).get("sellable"))
        and feed.allows(c, json.loads(r["gift"]))
    ):
        return r


def click(db, fields):
    cfg = db.cfg

    def reply(error, text, ref=None):
        out = {
            "error": error,
            "error_note": text,
            "click_trans_id": fields.get("click_trans_id"),
            "merchant_trans_id": fields.get("merchant_trans_id"),
        }
        if ref:
            out[
                "merchant_prepare_id"
                if fields["action"] == "0"
                else "merchant_confirm_id"
            ] = ref
        return out

    try:
        tx, service, oid, amount, action, stamp, signature, error = [
            fields[k]
            for k in (
                "click_trans_id",
                "service_id",
                "merchant_trans_id",
                "amount",
                "action",
                "sign_time",
                "sign_string",
                "error",
            )
        ]
        if action not in ("0", "1"):
            return reply(-3, "Action not found")
        ref = fields["merchant_prepare_id"] if action == "1" else ""
        if (
            service != cfg.click_service
            or not tx.isdecimal()
            or not re.fullmatch(r"[0-9a-f]{32}", oid)
        ):
            return reply(-8, "Invalid request")
        # Click SHOP API requires this exact legacy digest for interoperability.
        msg = tx + service + cfg.click_secret + oid + ref + amount + action + stamp
        digest = hashlib.md5(msg.encode(), usedforsecurity=False).hexdigest()
        if not hmac.compare_digest(digest, signature):
            return reply(-1, "SIGN CHECK FAILED")
        if not re.fullmatch(r"[0-9]{1,12}(?:[.][0-9]{1,2})?", amount):
            return reply(-2, "Incorrect amount")
        tiyin = int(Decimal(amount) * 100)
        error = int(error)
    except (KeyError, TypeError, ValueError):
        return reply(-8, "Invalid request")
    fresh = action == "0" and recheck(db, oid, "click")
    with db.db() as c:
        db.sweep(c)
        p = by_tx(c, "click", tx)
        if p:
            if p["oid"] != oid or (action == "1" and str(p["ref"]) != ref):
                return reply(-6, "Transaction not found")
            if tiyin != p["amount"]:
                return reply(-2, "Incorrect amount")
            if p["state"] < 0:
                return reply(-9, "Transaction cancelled")
            if p["state"] == 2:
                return reply(-4, "Already paid")
            if action == "0":
                return reply(0, "Success", p["ref"])
            if error < 0:
                cancel(c, p, 1)
                return reply(-9, "Transaction cancelled")
            if error != 0 or not finish(c, p):
                return reply(-7, "Update failed")
            return reply(0, "Success", p["ref"])
        if action != "0":
            return reply(-6, "Transaction not found")
        r = available(c, cfg, oid, "click")
        if not fresh or not r or error != 0:
            return reply(-5, "Order unavailable")
        if tiyin != r["total"] * 100:
            return reply(-2, "Incorrect amount")
        prepare = hold(c, r, "click", tx, int(time() * 1000), now() + 900)
        return reply(0, "Success", prepare)


def info(p):
    return {
        "create_time": p["created"],
        "perform_time": p["paid"],
        "cancel_time": p["cancelled"],
        "transaction": str(p["ref"]),
        "state": p["state"],
        "reason": p["reason"],
    }


def payme(db, auth, body):
    cfg = db.cfg
    id = body.get("id") if isinstance(body, dict) else None

    def result(**kw):
        return {"jsonrpc": "2.0", "id": id, "result": kw}

    def error(code):
        msg = {
            "uz": "Buyurtma yoki to‘lov ma’lumotlarini tekshiring.",
            "ru": "Проверьте данные заказа и платежа.",
            "en": "Check the order and payment details.",
        }
        e = {"code": code, "message": msg}
        if code == -31050:
            e["data"] = "order_id"
        return {"jsonrpc": "2.0", "id": id, "error": e}

    expected = b"Basic " + base64.b64encode(
        f"{cfg.payme_login}:{cfg.payme_key}".encode()
    )
    if not hmac.compare_digest(auth.encode(), expected):
        return error(-32504)
    if not isinstance(body, dict):
        return error(-32700)
    method = body.get("method")
    x = body.get("params")
    if not isinstance(x, dict):
        return error(-32602)
    tx = x.get("id")
    fresh = (
        method in ("CheckPerformTransaction", "CreateTransaction")
        and isinstance(x.get("account"), dict)
        and recheck(db, x["account"].get("order_id"), "payme")
    )
    with db.db() as c:
        db.sweep(c)
        if method == "GetStatement":
            start, end = x.get("from"), x.get("to")
            if (
                not all(type(t) == int and 0 <= t < 10**15 for t in (start, end))
                or start > end
            ):
                return error(-32602)
            rows = c.execute(
                "SELECT * FROM payments WHERE method='payme' AND started BETWEEN ? AND ? ORDER BY started",
                (start, end),
            )
            return result(
                transactions=[
                    dict(
                        **info(p),
                        id=p["tx"],
                        time=p["started"],
                        amount=p["amount"],
                        account={"order_id": p["oid"]},
                        receivers=None,
                    )
                    for p in rows
                ]
            )
        if method not in (
            "CheckPerformTransaction",
            "CreateTransaction",
            "PerformTransaction",
            "CancelTransaction",
            "CheckTransaction",
        ):
            return error(-32601)
        if method != "CheckPerformTransaction" and (
            not isinstance(tx, str) or not re.fullmatch("[0-9a-fA-F]{24}", tx)
        ):
            return error(-32602)
        p = by_tx(c, "payme", tx) if method != "CheckPerformTransaction" else None
        if method in ("CheckPerformTransaction", "CreateTransaction"):
            if not isinstance(x.get("account"), dict):
                return error(-31050)
            oid = x["account"].get("order_id")
            if not isinstance(oid, str):
                return error(-31050)
            amount = x.get("amount")
            if type(amount) != int:
                return error(-31001)
            if p:
                if p["oid"] != oid or p["state"] != 1:
                    return error(-31008)
                if p["amount"] != amount:
                    return error(-31001)
                return result(
                    create_time=p["created"], transaction=str(p["ref"]), state=1
                )
            r = available(c, cfg, oid, "payme")
            if r is None or not fresh:
                return error(
                    -31008
                    if c.execute(
                        "SELECT 1 FROM orders WHERE id=? AND method='payme'", (oid,)
                    ).fetchone()
                    else -31050
                )
            if amount != r["total"] * 100:
                return error(-31001)
            if method == "CheckPerformTransaction":
                return result(allow=True)
            t = x.get("time")
            if type(t) != int or not (now() - 43200) * 1000 < t <= (now() + 120) * 1000:
                return error(-31008)
            ref = hold(c, r, "payme", tx, t, (t + 43200000 + 999) // 1000)
            return result(
                create_time=by_tx(c, "payme", tx)["created"],
                transaction=str(ref),
                state=1,
            )
        if not p:
            return error(-31003)
        if method == "CheckTransaction":
            return result(**info(p))
        if method == "PerformTransaction":
            if p["state"] < 0:
                return error(-31008)
            if p["state"] == 1 and not finish(c, p):
                return error(-31008)
            p = by_tx(c, "payme", tx)
            return result(perform_time=p["paid"], transaction=str(p["ref"]), state=2)
        reason = x.get("reason")
        if type(reason) != int or reason not in (1, 2, 3, 4, 5, 10):
            return error(-32602)
        if p["state"] > 0 and not cancel(c, p, reason):
            return error(-31007)
        p = by_tx(c, "payme", tx)
        return result(
            cancel_time=p["cancelled"], transaction=str(p["ref"]), state=p["state"]
        )


def routes(api, db):
    @api.post("/payments/click", tags=["UZS"])
    async def click_event(request: Request):
        require(
            is_web(request, db.cfg) and "click" in db.cfg.gateways(),
            "Click sozlanmagan.",
            404,
        )
        raw = await request.body()
        require(len(raw) <= 16384, "So‘rov hajmi katta.", 413)
        try:
            pairs = parse_qsl(
                raw.decode(),
                keep_blank_values=True,
                strict_parsing=True,
                max_num_fields=32,
            )
            require(len(pairs) == len(dict(pairs)), "Maydon takrorlandi.", 400)
        except ValueError:
            return {"error": -8, "error_note": "Invalid request"}
        return await run_in_threadpool(click, db, dict(pairs))

    @api.post("/payments/payme", tags=["UZS"])
    async def payme_event(request: Request):
        require(
            is_web(request, db.cfg) and "payme" in db.cfg.gateways(),
            "Payme sozlanmagan.",
            404,
        )
        require(len(await request.body()) <= 65536, "Hajmi katta.", 413)
        try:
            body = json.loads(await request.body(), object_pairs_hook=unique_fields)
        except (ValueError, RecursionError):
            body = None
        return await run_in_threadpool(
            payme, db, request.headers.get("authorization", ""), body
        )
