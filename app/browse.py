"""Separate read-only inventories. Provider cursors never identify a customer."""

import secrets
import time

from . import categories, control, feed
from .provider import Problem, require


def page(db, market, uid, category, cursor, filters):
    categories.floor_days(category)
    require(db.cfg.mode == "live", "Mahalliy demo Marketapp’ga ulanmaydi.", 403)
    require(
        not filters.get("include_sellable") or db.cfg.allow_sellable,
        "Erta tugashi mumkin bo‘lgan takliflar o‘chirilgan.",
        403,
    )
    scope = categories.fingerprint(filters)
    raw = ""
    if cursor:
        with db.db() as c:
            row = c.execute(
                "select upstream from page_refs where id=? and uid=? and category=? and filters=? and expires>?",
                (cursor, uid, category, scope, int(time.time())),
            ).fetchone()
        require(row, "Kursor, mijoz yoki filtr mos emas.", 422)
        raw = row[0]
    items, nxt = market.catalog(raw, category=category, **filters)
    require(
        all(x.get("category") == category for x in items), "Aralash takliflar.", 502
    )
    ref = None
    if nxt:
        ref = secrets.token_urlsafe(24)
        with db.db() as c:
            t = int(time.time())
            c.execute("delete from page_refs where expires<=?", (t,))
            c.execute(
                "insert into page_refs values(?,?,?,?,?,?)",
                (ref, uid, category, scope, nxt, t + 900),
            )
    return items, ref


def display_row(g, policy, telegram):
    visible = {
        k: g[k]
        for k in (
            "id",
            "category",
            "name",
            "source",
            "min",
            "max",
            "sellable",
            "activation",
        )
    }
    rate = policy.rate if telegram else policy.uzs_rate
    visible["daily_xtr" if telegram else "daily_uzs"] = (
        g["nano"] * rate + 999999999
    ) // 1000000000
    visible["revision"] = categories.fingerprint([g, rate, telegram])
    return visible


def preview(
    db, market, uid, category, *, cursor="", telegram=True, days=None, **filters
):
    require(category in categories.PREVIEW, "Noto‘g‘ri tur.", 422)
    require(
        days is None or categories.floor_days(category) <= days <= categories.MAX_DAYS,
        "Muddat bu turga mos emas.",
        422,
    )
    records, nxt = page(db, market, uid, category, cursor, filters | {"days": days})
    items = []
    with db.db() as c:
        t = int(time.time())
        c.execute("delete from preview_views where expires<=?", (t,))
        policy = control.settings(c, db.cfg)
        for g in records:
            if days and not g["min"] <= days <= g["max"]:
                continue
            if not feed.allows(c, g, category):
                continue
            row = display_row(g, policy, telegram)
            c.execute(
                "insert or replace into preview_views values(?,?,?,?,?)",
                (uid, category, g["id"], row["revision"], t + 300),
            )
            items.append(row)
    return {
        "category": category,
        "items": items,
        "cursor": nxt,
        "policy": categories.policy(category),
        "notice": categories.CLOSED,
    }


def recheck(db, market, uid, category, item, revision, days, telegram=True):
    require(
        category in categories.PREVIEW and db.cfg.mode == "live",
        "Faqat ko‘rish uchun.",
        403,
    )
    require(
        categories.floor_days(category) <= days <= categories.MAX_DAYS,
        "Muddat mos emas.",
        422,
    )

    def owned(c):
        require(
            c.execute(
                "select 1 from preview_views where uid=? and category=? and item=? and rev=? and expires>?",
                (uid, category, item, revision, int(time.time())),
            ).fetchone(),
            "Taklifni yangilang.",
            404,
        )

    with db.db() as c:
        owned(c)
    cursor = ""
    seen = set()
    deadline = time.monotonic() + 5
    for _ in range(1000):
        remaining = deadline - time.monotonic()
        require(remaining > 0 and cursor not in seen, "Tekshiruv tugamadi.", 503)
        seen.add(cursor)
        rows, cursor = market.catalog(
            cursor,
            category=category,
            limit=100,
            timeout=remaining,
            include_sellable=category == "usernames" and db.cfg.allow_sellable,
        )
        for g in rows:
            if g["id"] != item:
                continue
            with db.db() as c:
                owned(c)
                row = display_row(g, control.settings(c, db.cfg), telegram)
                require(
                    g["category"] == category
                    and g["min"] <= days <= g["max"]
                    and row["revision"] == revision
                    and feed.allows(c, g, category),
                    "E’lon yoki muddat o‘zgardi.",
                    409,
                )
            return {
                "current": True,
                "activation": False,
                "days": days,
                "item": row,
                "notice": categories.CLOSED,
            }
        if not cursor:
            raise Problem("Taklif olib tashlangan.", 409)
    raise Problem("Tekshiruv tugamadi.", 503)
