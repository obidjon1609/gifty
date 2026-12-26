"""Ephemeral, per-customer Telegram consent. No login link, code or session persisted."""

import json
import math
import time
from contextlib import contextmanager

from . import categories
from .provider import Problem, require

BACKOFF = (120, 300, 900, 1800, 3600)


def check_time(deadline, t):
    if deadline > t:
        raise Problem(
            "Limit. Keyinroq qayta urinib ko‘ring.", 429, math.ceil(deadline - t)
        )


@contextmanager
def lock(db, uid):
    key = f"tg:{uid}"
    with db.db() as c:
        t = time.time()
        c.execute("delete from ops where until<=?", (t,))
        require(
            not c.execute("select 1 from ops where lock_key=?", (key,)).fetchone(),
            "Tasdiq jarayoni davom etmoqda.",
            409,
        )
        c.execute("insert into ops values(?,?)", (key, t + 90))
    try:
        yield
    finally:
        with db.db() as c:
            c.execute("delete from ops where lock_key=?", (key,))


def stop(db, uid):
    with db.db() as c:
        c.execute("update profiles set state='closed',confirmed=0 where uid=?", (uid,))


def session(db, market, uid, op):
    with lock(db, uid):
        return _session(db, market, uid, op)


def _session(db, market, uid, op):
    t = time.time()
    with db.db() as c:
        c.execute(
            "insert or ignore into profiles values(?,'closed',0,0,0,0,0,0,0)", (uid,)
        )
        row = dict(c.execute("select * from profiles where uid=?", (uid,)).fetchone())
        c.execute("delete from permits where at<=?", (t - 3600,))
        if op != "disconnect":
            require(
                any(
                    categories.is_gift(json.loads(x[0]))
                    for x in c.execute(
                        "select gift from orders where uid=? and status in ('active','displaying') and end>?",
                        (uid, t),
                    )
                ),
                "Faol ijara topilmadi.",
            )
        if op == "connect":
            require(db.cfg.mode == "live")
            blocked = c.execute(
                "select until from cooldown where key='connect'"
            ).fetchone()
            check_time(blocked[0] if blocked else 0, t)
            if (
                row["state"] in ("waiting", "refresh", "consumed")
                and t - row["started"] < 120
            ):
                # The provider returns the same live link. Do not issue new links
                # during the consumed window, use status instead.
                if row["state"] == "consumed":
                    return {"status": "consumed", "link": None}
            else:
                check_time(row["retry"], t)
                limits = c.execute(
                    "select at from permits where kind='connect' and at>? order by at",
                    (t - 600,),
                ).fetchall()
                if len(limits) >= 5:
                    check_time(limits[0][0] + 600, t)
                c.execute("insert into permits values('connect','all',?,?)", (t, uid))
        if op == "status":
            require(
                row["state"] != "closed", "Telegram ulanishini qayta boshlang.", 400
            )
            check_time(row["last"] + 1.5, t)
    pending = row["state"] in ("waiting", "refresh", "consumed")
    if (
        op == "status"
        and pending
        and (
            (not row["consumed"] and t >= row["started"] + 120)
            or (row["consumed"] and t >= row["consumed"] + 90 and row["refreshes"])
        )
    ):
        stop(db, uid)
        raise Problem("Tasdiqlash muddati tugadi. Qayta ulang.", 400)
    try:
        result = market.account(uid, op)
    except Problem as exc:
        with db.db() as c:
            if op == "connect" and exc.retry:
                if getattr(exc, "customer_limit", False):
                    c.execute(
                        "update profiles set retry=max(retry,?),state='closed',confirmed=0 where uid=?",
                        (t + exc.retry, uid),
                    )
                else:
                    c.execute(
                        "insert or replace into cooldown values('connect',?)",
                        (t + exc.retry,),
                    )
            if op == "status" and exc.retry:
                c.execute(
                    "update profiles set last=? where uid=?", (t + exc.retry - 1.5, uid)
                )
            if exc.code in (400, 403):
                c.execute(
                    "update profiles set state='closed',confirmed=0 where uid=?", (uid,)
                )
            if op == "connect" and exc.code in (400, 403, 429):
                c.execute(
                    "delete from permits where kind='connect' and uid=? and at=?",
                    (uid, t),
                )
        raise
    state = result["status"]
    if op == "disconnect":
        require(state == "disconnected", "Uzish tasdiqlanmadi.", 502)
        stop(db, uid)
        return result
    if state == "refresh" and row["refreshes"] and row["state"] != "refresh":
        stop(db, uid)
        raise Problem("Ikkinchi tasdiq ham tugadi. Qayta ulang.", 400)
    if state in ("ready", "confirmed"):
        row.update(confirmed=t, retry=0, attempts=0, consumed=0, refreshes=0)
    elif state in ("waiting", "refresh", "consumed"):
        if op == "connect" and (not pending or t - row["started"] >= 120):
            row.update(
                started=t,
                consumed=0,
                refreshes=0,
                confirmed=0,
                retry=t + BACKOFF[min(row["attempts"], 4)],
                attempts=row["attempts"] + 1,
            )
        if state == "consumed" and not row["consumed"]:
            row["consumed"] = t
        if state == "refresh" and row["state"] != "refresh":
            row.update(started=t, consumed=0, refreshes=1)
    else:
        stop(db, uid)
        raise Problem("Ulanish tasdiqlanmadi.", 400)
    row.update(state=state, last=t if op == "status" else 0)
    with db.db() as c:
        if state in ("ready", "confirmed") and (pending or op == "connect"):
            c.execute(
                "delete from permits where rowid=(select rowid from permits where uid=? and kind='connect' order by at desc limit 1)",
                (uid,),
            )
        c.execute(
            """update profiles set state=:state,last=:last,started=:started,consumed=:consumed,
                      refreshes=:refreshes,attempts=:attempts,retry=:retry,confirmed=:confirmed where uid=:uid""",
            row,
        )
    return result


def display(db, market, uid, item, oid):
    with lock(db, uid):
        t = time.time()
        with db.db() as c:
            row = c.execute("select * from profiles where uid=?", (uid,)).fetchone()
            require(
                row and row["state"] != "closed",
                "Avval o‘z Telegram profilingizni ulang.",
                403,
            )
            delay = c.execute(
                "select until from cooldown where key=?", ("display:" + item,)
            ).fetchone()
            check_time(delay[0] if delay else 0, t)
        if row["state"] not in ("ready", "confirmed") or t - row["confirmed"] >= 1.5:
            status = _session(db, market, uid, "status")
            require(status["status"] in ("ready", "confirmed"), "Profil tasdiqlanmadi.")
        with db.db() as c:
            r = db.get(oid, uid, c)
            require(
                r["status"] == "displaying" and r["end"] > time.time(), "Ijara tugadi."
            )
            categories.require_gift(json.loads(r["gift"]))
            require(r["item"] == item, "Ijara mos emas.", 403)
            recent = c.execute(
                "select at from permits where kind='display' and subject=? and at>? order by at",
                (item, t - 3600),
            ).fetchall()
            if len(recent) >= 3:
                check_time(recent[0][0] + 3600, t)
            c.execute("insert into permits values('display',?,?,?)", (item, t, uid))
        try:
            return market.display(uid, item, category="gifts")
        except Problem as exc:
            if getattr(exc, "expired", False):
                stop(db, uid)
            retry = 3600 if getattr(exc, "limited", False) else exc.retry
            if retry:
                with db.db() as c:
                    c.execute(
                        "insert or replace into cooldown values(?,?)",
                        ("display:" + item, t + retry),
                    )
                raise Problem("Ko‘rsatish vaqtincha cheklangan.", 429, retry) from exc
            raise
