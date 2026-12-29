"""Run one poller per token. Startup never replaces webhooks or discards updates."""

import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError

from .config import Settings
from .dialog import interact
from .provider import Market, Problem
from .rental import confirm_offer
from .store import Store
from .telegram import PollingError, Telegram


def notify(tg, uid, text):
    try:
        tg.send(uid, text)
    except Problem:
        print("Telegram xabari yetkazilmadi.", flush=True)


_offers = ThreadPoolExecutor(8, thread_name_prefix="offer")
_chats = [ThreadPoolExecutor(1, thread_name_prefix="chat") for _ in range(4)]
_checks = ThreadPoolExecutor(16, thread_name_prefix="stars")


def verify_checkout(q, db, market, received):
    if (
        not market
        or q.get("currency") != "XTR"
        or not q.get("id")
        or type(q["from"]["id"]) is not int
        or not 0 < q["from"]["id"] < 2**53
        or type(q.get("total_amount")) is not int
    ):
        return False
    with db.db(timeout=0.35) as c:
        row = c.execute(
            "select * from orders where id=?", (q.get("invoice_payload"),)
        ).fetchone()
        if (
            not row
            or row["uid"] != q["from"]["id"]
            or row["method"] != "stars"
            or row["expires"] <= time.time()
            or row["total"] != q.get("total_amount")
            or row["status"] not in ("reserved", "checkout")
        ):
            return False
    if row["status"] == "checkout" and row["checkout"] != q["id"]:
        return False
    deadline = received + 3.5
    if time.monotonic() >= deadline:
        return False
    check = _offers.submit(
        confirm_offer, market, json.loads(row["gift"]), row["days"], 1.0
    )
    try:
        check.result(timeout=max(0, deadline - time.monotonic()))
    except TimeoutError:
        check.cancel()
        return False
    return time.monotonic() < deadline and db.checkout(q)


def handle(u, tg, db, market=None, received=None, background=False):
    cfg = tg.cfg
    if q := u.get("pre_checkout_query"):
        received = time.monotonic() if received is None else received
        try:
            ok = verify_checkout(q, db, market, received)
        except (
            Problem,
            sqlite3.Error,
            KeyError,
            ValueError,
            TypeError,
            AttributeError,
        ):
            ok = False
        tg.call(
            "answerPreCheckoutQuery",
            pre_checkout_query_id=q["id"],
            deadline_timeout=max(0.2, min(2.0, 8.5 - (time.monotonic() - received))),
            ok=ok,
            **(
                {}
                if ok
                else {"error_message": "Buyurtma mos emas yoki muddati tugagan."}
            ),
        )
        return
    if refunded := u.get("message", {}).get("refunded_payment"):
        chat = u["message"].get("chat", {})
        uid = chat.get("id")
        if chat.get("type") == "private" and type(uid) is int and 0 < uid < 2**53:
            return db.refunded(refunded, uid)
        return None
    if "callback_query" in u or not u.get("message", {}).get("successful_payment"):
        return interact(u, tg, db, market)
    msg = u.get("message", {})
    if msg.get("chat", {}).get("type") != "private":
        return
    uid = msg["from"]["id"]
    if (
        type(uid) is not int
        or not 0 < uid < 2**53
        or type(msg["chat"].get("id")) is not int
        or msg["chat"]["id"] != uid
        or msg["from"].get("is_bot")
    ):
        return
    if p := msg.get("successful_payment"):
        state = db.payment(uid, p)
        if state == "duplicate":
            return

        def alert(*args):
            if background:
                _chats[uid % 4].submit(notify, *args)
            else:
                notify(*args)

        alert(
            tg,
            uid,
            "To‘lov olindi. Operator ijarani tasdiqlaydi."
            if state == "paid"
            else "To‘lov tekshirilmoqda. /paysupport orqali bog‘laning.",
        )
        alert(
            tg, cfg.admin, "Yangi to‘lov · " + state + " · " + p["invoice_payload"][:36]
        )
        return


def monitor(db, market, tg):
    # One worker. An interrupted send can be retried, but never moves money.
    with db.db() as c:
        alerts = c.execute("""SELECT o.id, o.total, o.method FROM payment_alerts a
            JOIN orders o ON a.oid=o.id WHERE a.sent IS NULL AND o.status='paid'
            ORDER BY o.created LIMIT 10""").fetchall()
    for alert in alerts:
        try:
            tg.send(
                db.cfg.admin,
                f"Yangi to‘lov · {alert['method']} · {alert['total']} so‘m · {alert['id']}",
            )
        except Problem:
            continue
        with db.db() as c:
            c.execute(
                "UPDATE payment_alerts SET sent=? WHERE oid=?",
                (int(time.time()), alert["id"]),
            )
    for order in db.orders(None):
        if order["status"] != "signing":
            continue
        try:
            r = db.reconcile(order["id"], market)
            if r["status"] == "active":
                notify(
                    tg,
                    r["uid"],
                    "Sovg‘angiz tayyor! Ijaralar bo‘limida profilingizga ulang.",
                )
        except Problem:
            pass


def main():
    cfg = Settings()
    cfg.check()
    if cfg.mode != "live":
        raise SystemExit("Telegram polling uchun live rejim kerak.")
    if cfg.transport != "polling":
        raise SystemExit("Webhook rejimida polling ishlamaydi.")
    poll(Telegram(cfg), Store(cfg), Market(cfg))


def poll(tg, db, market):
    """Retry polling reads in-process. Never change an existing webhook."""
    check_webhook = True
    offset = None
    delay = 2
    ready = False
    while True:
        try:
            if check_webhook:
                stage = "getWebhookInfo"
                if tg.call(stage)["url"]:
                    raise PollingError("Webhook faol. Polling kutmoqda.", 409, 60)
                check_webhook = False
            if offset is None:
                stage = "SQLite"
                with db.db() as c:
                    c.execute("insert or ignore into poll values(1,0)")
                    row = c.execute("select offset from poll where id=1").fetchone()
                offset = row[0]
            stage = "getUpdates"
            updates = tg.call(
                stage,
                offset=offset,
                timeout=20,
                allowed_updates=["message", "pre_checkout_query", "callback_query"],
            )
            received = time.monotonic()
            if not ready:
                print("GIFTY_BOT | getUpdates OK | polling ishlayapti", flush=True)
                ready = True
            stage = "update"
            for update in updates:
                if update.get("pre_checkout_query"):
                    _checks.submit(handle, update, tg, db, market, received)
            for update in updates:
                if update.get("message", {}).get("successful_payment") or update.get(
                    "message", {}
                ).get("refunded_payment"):
                    handle(update, tg, db, market, background=True)
                elif not update.get("pre_checkout_query"):
                    uid = (
                        (update.get("callback_query") or update.get("message", {}))
                        .get("from", {})
                        .get("id", 0)
                    )
                    _chats[uid % 4].submit(handle, update, tg, db, market)
                offset = update["update_id"] + 1
                with db.db(timeout=0.35) as c:
                    c.execute("update poll set offset=? where id=1", (offset,))
            delay = 2
        except (Problem, sqlite3.Error) as exc:
            ready = False
            wait = delay
            if isinstance(exc, PollingError):
                reason = f"{exc.code} | {exc}"
                wait = max(wait, exc.retry)
                if exc.code == 409:
                    check_webhook = True
            elif isinstance(exc, sqlite3.Error):
                reason = "SQLite | " + getattr(exc, "sqlite_errorname", "xato")
            else:
                # Never log arbitrary exceptions, update contents or credentials.
                reason = "Yangilanishni qayta ishlashda xato."
            print(
                f"GIFTY_BOT | {stage} | {reason} | {wait} s dan keyin qayta urinish",
                flush=True,
            )
            time.sleep(wait)
            delay = min(60, delay * 2)


if __name__ == "__main__":
    main()
