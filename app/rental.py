"""One order path for Telegram callbacks and the HTTP clients."""

import json
import re
import time
from urllib.parse import urlsplit

from . import categories, checkout, control, profiles
from .config import DAY
from .provider import Problem, require
from .store import now, public


def member(db, uid):
    with db.db() as c:
        p = control.settings(c, db.cfg)
        return p, control.allowed(c, db.cfg, uid)


def confirm_offer(market, g, days, timeout=14):
    categories.require_gift(g)
    cursor = ""
    stop = time.monotonic() + timeout
    seen = set()
    for _ in range(1000):
        remaining = stop - time.monotonic()
        require(
            remaining > 0 and cursor not in seen, "Taklifni tekshirish tugamadi.", 503
        )
        seen.add(cursor)
        items, cursor = market.catalog(
            cursor,
            limit=100,
            include_sellable=g.get("sellable", False),
            timeout=remaining,
            model=g.get("model"),
            backdrop=g.get("backdrop"),
            symbol=g.get("pattern"),
        )
        for live in items:
            if live["id"] != g["id"]:
                continue
            require(
                live["source"] == "marketapp"
                and live.get("category") == "gifts"
                and live["min"] <= days <= live["max"]
                and all(
                    live.get(k) == g.get(k)
                    for k in (
                        "nano",
                        "sellable",
                        "provider_discount",
                        "owner",
                        "listed_at",
                        "serial",
                        "gift_type",
                        "model",
                        "backdrop",
                        "pattern",
                    )
                ),
                "Marketapp shartlari o‘zgardi. Taklifni yangilang.",
            )
            return live
        if not cursor:
            break
    raise Problem("Marketapp taklifi qayta tasdiqlanmadi. Ro‘yxatni yangilang.", 409)


def book(db, market, tg, uid, item, days, key, total, method, accept_early_end=False):
    demo = db.cfg.mode == "demo"
    with db.db() as c:
        db.sweep(c)
        prior = c.execute(
            "select * from orders where uid=? and idem=?", (uid, key)
        ).fetchone()
        if prior:
            require(
                (prior["item"], prior["days"], prior["total"], prior["method"])
                == (item, days, total, method),
                "So‘rov kaliti ishlatilgan.",
            )
            result = public(prior)
            if not control.allowed(c, db.cfg, uid, item):
                result["invoice"] = None
            return result
        require(control.allowed(c, db.cfg, uid, item), "Yangi buyurtmalar yopiq.", 403)
        g = db.cached(item, c)
    if not demo:
        require(
            not g.get("sellable")
            or (db.cfg.allow_sellable and accept_early_end is True),
            "Muddatidan oldin tugash shartini tasdiqlang.",
            422,
        )
        confirm_offer(market, g, days)
    r, new = db.reserve(uid, item, days, key, total, method, expected=g)
    if new and not demo:
        try:
            link = (
                tg.invoice(r) if method == "stars" else checkout.checkout_url(r, db.cfg)
            )
            require(isinstance(link, str) and bool(link), "Hisob olinmadi.", 502)
            if method == "stars":
                url = urlsplit(link)
                require(
                    url.scheme == "https"
                    and url.netloc == "t.me"
                    and url.path.startswith(("/$", "/invoice/")),
                    "Hisob manzili tasdiqlanmadi.",
                    502,
                )
        except (Problem, ValueError) as exc:
            db.change(r["id"], "reserved", "cancelled")
            raise Problem("Hisob yaratilmadi. Taklifni qayta tanlang.", 502) from exc
        r = db.change(r["id"], "reserved", "reserved", invoice=link)
    return public(r)


def display(db, market, uid, oid):
    r = db.get(oid, uid)
    require(r["status"] == "active" and r["end"] > now(), "Ijara faol emas.")
    if db.cfg.mode == "live":
        categories.require_gift(json.loads(r["gift"]))
        with db.db() as c:
            require(
                c.execute(
                    "select 1 from funding where oid=? and tx is not null and early is null",
                    (oid,),
                ).fetchone(),
                "Zanjir tasdig‘ini operator tekshirishi kerak.",
            )
    db.change(oid, "active", "displaying", owner=uid)
    try:
        if db.cfg.mode == "demo":
            slug = "demo"
        else:
            active = market.rented(r["item"])
            require(
                active
                and active.get("end_time") == r["end"]
                and active["end_time"] > now()
                and active.get("duration") == r["days"] * DAY
                and active.get("is_sellable_during_rent")
                == json.loads(r["gift"]).get("sellable", False)
                and str(active.get("price_per_day"))
                == str(json.loads(r["gift"])["nano"]),
                "Ijara ma’lumoti tasdiqlanmadi.",
                502,
            )
            slug = profiles.display(db, market, uid, r["item"], oid)
            snapshot = json.loads(r["gift"])
            expected = (
                re.sub("[^a-z0-9]", "", snapshot["name"].lower())
                + "-"
                + snapshot["serial"]
            )
            require(
                slug.lower() == expected,
                "Ko‘rsatilgan sovg‘a mos kelmadi. Operator tekshiradi.",
                502,
            )
    except Problem as exc:
        db.change(
            oid, "displaying", "active" if exc.code < 500 else "review", owner=uid
        )
        raise
    return public(db.change(oid, "displaying", "shown", owner=uid, slug=slug))
