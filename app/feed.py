"""Durable Marketapp category mirrors. Never derives an offer from TonAPI."""

import json
import sqlite3
import time

from . import categories
from .provider import Problem, gift, require
from .ton import canonical

MIRROR = (
    "create table feed_state(category text primary key,phase text,cursor text,started integer,progress integer,updated integer,seq integer)",
    "create table feed_items(category text,item text,kind text,body text,ts integer,cancelled integer, primary key(category,item))",
    "create table feed_seen(category text,phase text,cursor text,primary key(category,phase,cursor))",
)


def upgrade(c):
    # The caller holds BEGIN IMMEDIATE. The old tables only contain gifts.
    names = {r[1] for r in c.execute("pragma table_info(feed_state)")}
    if "category" in names:
        return
    if names:
        for table in ("feed_state", "feed_items", "feed_seen"):
            c.execute(f"alter table {table} rename to {table}_v51")
    for ddl in MIRROR:
        c.execute(ddl)
    if names:
        c.execute(
            "insert into feed_state select 'gifts',phase,cursor,started,progress,updated,seq from feed_state_v51"
        )
        c.execute(
            "insert into feed_items select 'gifts',item,kind,body,ts,cancelled from feed_items_v51"
        )
        c.execute(
            "insert into feed_seen select 'gifts',phase,cursor from feed_seen_v51"
        )
        for table in ("feed_state", "feed_items", "feed_seen"):
            c.execute(f"drop table {table}_v51")


SCHEMA = """
CREATE TABLE IF NOT EXISTS page_refs(id text primary key,uid integer,category text,filters text,upstream text,expires integer);
CREATE TABLE IF NOT EXISTS preview_views(uid integer,category text,item text,rev text,expires integer,primary key(uid,category,item));
CREATE TABLE IF NOT EXISTS funding(oid text primary key,request text,tx text unique,sent integer,fees integer,chain_time integer,early integer,returned_tx text unique,returned integer,returned_at integer);
CREATE TABLE IF NOT EXISTS profiles(uid integer primary key,state text,last real,started real,consumed real,refreshes integer,attempts integer,retry real,confirmed real);
CREATE TABLE IF NOT EXISTS permits(kind text,subject text,at real,uid integer);
CREATE INDEX IF NOT EXISTS permit_idx ON permits(kind,subject,at);
CREATE TABLE IF NOT EXISTS cooldown(key text primary key,until real);
CREATE TABLE IF NOT EXISTS ops(lock_key text primary key,until real);
CREATE TABLE IF NOT EXISTS refund_extra(charge text primary key,status text);
"""
# Conservative rebase policy, not a claim about the feed's exact retention.
REBASE = 86400
MAX_LAG = 180


def snapshot(c, t, category="gifts"):
    c.execute("delete from feed_items where category=?", (category,))
    c.execute("delete from feed_seen where category=?", (category,))
    c.execute(
        "insert or replace into feed_state values(?,'snapshot',null,?,?,?,0)",
        (category, t, t, t),
    )


def state(c, category="gifts"):
    r = c.execute("select * from feed_state where category=?", (category,)).fetchone()
    return dict(r) if r else None


def allows(c, g, category="gifts"):
    if g.get("category", "gifts") != category or category not in categories.CATEGORIES:
        return False
    s = state(c, category)
    if not s:
        # Direct mode still requires a freshly fetched provider offer for every payment.
        return True
    if s["phase"] != "poll" or time.time() - s["updated"] > MAX_LAG:
        return False
    r = c.execute(
        "select kind,body from feed_items where category=? and item=?",
        (category, g["id"]),
    ).fetchone()
    if not r or r[0] != "put_on_rent":
        return False
    synced = json.loads(r[1])
    return (
        (not synced.get("owner") or synced.get("owner") == g.get("owner"))
        and (
            not synced.get("listed_at") or synced.get("listed_at") == g.get("listed_at")
        )
        and all(
            synced.get(k) == g.get(k)
            for k in (
                "nano",
                "sellable",
                "provider_discount",
                "serial",
                "gift_type",
                "min",
                "name",
                "model",
                "pattern",
                "backdrop",
            )
        )
        and synced["max"] >= g["max"]
    )


def apply(c, ev, cfg, category="gifts"):
    require(
        isinstance(ev, dict)
        and ev.get("category", category) == category
        and isinstance(ev.get("type_data"), dict)
        and type(ev.get("ts")) is int
        and ev["ts"] > 0,
        "Hodisa noto‘g‘ri.",
        502,
    )
    key = canonical(ev.get("address"))
    data = ev["type_data"]
    kind = ev.get("type")
    require(kind in ("put_on_rent", "rented", "cancel"), "Hodisa turi noma’lum.", 502)
    if kind == "put_on_rent":
        raw = dict(
            data, nft_address=key, nft_name=ev.get("name"), owner=data.get("real_owner")
        )
        # OpenAPI defines the missing event flag as false. Booking still requires
        # an explicit boolean in a fresh gifts response.
        raw.setdefault("is_sellable_during_rent", False)
        try:
            data = (
                gift(raw, cfg, cfg.allow_sellable)
                if category == "gifts"
                else categories.parse_preview(raw, category, cfg.allow_sellable)
            )
        except (
            TypeError,
            KeyError,
            ValueError,
            AttributeError,
            OverflowError,
            Problem,
        ):
            raise Problem("E’lon formati noto‘g‘ri.", 502) from None
        if not data:
            kind = "excluded"
    if kind == "rented":
        require(
            type(data.get("end_time")) is int and type(data.get("is_extend")) is bool,
            "Ijara hodisasi noto‘g‘ri.",
            502,
        )
        sell = data.get("is_sellable_during_rent", False)
        require(
            type(sell) is bool
            and not (category == "numbers" and sell)
            and data["end_time"] > 0
            and type(data.get("duration")) is int
            and data["duration"] > 0
            and (
                data["is_extend"]
                or data["duration"] >= categories.floor_days(category) * 86400
            ),
            "Ijara shartlari noto‘g‘ri.",
            502,
        )
        data = {
            k: data[k]
            for k in (
                "rented_by",
                "duration",
                "end_time",
                "is_extend",
                "is_sellable_during_rent",
            )
            if k in data
        }
        if data.get("rented_by"):
            data["rented_by"] = canonical(data["rented_by"])
    if kind == "cancel":
        # A cancellation is not a sale receipt. Keep only the applicable previous
        # term for an operator to review, never a number, message or login value.
        old = c.execute(
            "select kind,body from feed_items where category=? and item=?",
            (category, key),
        ).fetchone()
        data = {}
        if old and old["kind"] in ("rented", "cancel"):
            prev = json.loads(old["body"])
            if prev.get("end_time"):
                data = {
                    "end_time": prev["end_time"],
                    "is_sellable_during_rent": prev.get(
                        "is_sellable_during_rent", False
                    ),
                    "first_cancel": prev.get("first_cancel", ev["ts"]),
                }
    ts = ev["ts"]
    c.execute(
        """insert into feed_items values(?,?,?,?,?,?)
    on conflict(category,item) do update set kind=excluded.kind,body=excluded.body,ts=excluded.ts,
    cancelled=max(feed_items.cancelled,excluded.cancelled)""",
        (category, key, kind, json.dumps(data), ts, ts if kind == "cancel" else 0),
    )


def protect(c, t, wallet):
    # Only publish consequences after complete initial replay. A bare cancel is
    # neither a proof of sale nor proof of a payment back to the wallet.
    for r in c.execute("""select o.*,f.kind,f.body,f.cancelled,f.ts from orders o
        join feed_items f on f.item=o.item and f.category='gifts' where o.status in ('active','shown','displaying','signing','finished')""").fetchall():
        if not categories.is_gift(json.loads(r["gift"])):
            continue
        start = r["end"] - r["days"] * 86400 if r["end"] else r["sign_time"]
        if not start:
            continue
        if (
            start <= r["cancelled"] < (r["end"] or start + r["days"] * 86400)
            and r["cancelled"] <= t + 30
        ):
            c.execute(
                "update funding set early=? where oid=? and early is null",
                (r["cancelled"], r["id"]),
            )
            c.execute("update orders set status='review' where id=?", (r["id"],))
        elif (
            r["end"]
            and r["status"] != "finished"
            and r["ts"] >= start
            and r["ts"] < r["end"]
        ):
            d = json.loads(r["body"])
            if (
                r["kind"] != "rented"
                or not d.get("rented_by")
                or canonical(d["rented_by"]) != wallet.lower()
                or d["end_time"] != r["end"]
                or d.get("is_extend")
            ):
                c.execute("update orders set status='review' where id=?", (r["id"],))


def report(c, category, clock=time.time):
    categories.floor_days(category)
    state_info = state(c, category) or {"phase": "direct"}
    info = {k: v for k, v in state_info.items() if k != "cursor"}
    info["counts"] = dict(
        c.execute(
            "select kind,count(*) from feed_items where category=? group by kind",
            (category,),
        )
    )
    info.update(notice_due=0, expired=0, ended_early=0, check_gram_return=0)
    for row in c.execute(
        "select kind,body from feed_items where category=? and kind in ('cancel','rented')",
        (category,),
    ):
        data = json.loads(row["body"])
        if not data.get("end_time"):
            continue
        result = categories.timeline(
            category,
            data["end_time"],
            at=int(clock()),
            cancelled=data.get("first_cancel", 0),
            sellable=data.get("is_sellable_during_rent", False),
        )
        for key in ("expired", "ended_early"):
            info[key] += int(result["phase"] == key)
        for key in ("notice_due", "check_gram_return"):
            info[key] += int(result[key])
    return info


def step(db, market, clock=time.time, *, category="gifts"):
    categories.floor_days(category)
    t = int(clock())
    with db.db() as c:
        s = state(c, category)
        if (
            not s
            or t - s["progress"] >= REBASE
            or (s["phase"] != "poll" and t - s["started"] >= REBASE)
        ):
            snapshot(c, t, category)
            s = state(c, category)
    cur = s["cursor"]
    snap = s["phase"] == "snapshot"
    try:
        if snap:
            rows, nxt = market.catalog(
                cur or "",
                limit=100,
                sort_by="recently_touch",
                category=category,
                include_sellable=db.cfg.allow_sellable and category != "numbers",
            )
        else:
            page = market.events(cur, 100, category=category)
            require(
                isinstance(page, dict)
                and "cursor" in page
                and isinstance(page.get("items"), list)
                and len(page["items"]) <= 100,
                "Hodisalar sahifasi xato.",
                502,
            )
            rows, nxt = page["items"], page["cursor"]
            require(
                (not rows and nxt == cur) or (rows and nxt and nxt != cur),
                "Hodisalar kursori xato.",
                502,
            )
        require(
            nxt is None or (isinstance(nxt, str) and 0 < len(nxt) <= 2048),
            "Kursor xato.",
            502,
        )
    except Problem as exc:
        if cur and getattr(exc, "upstream", 0) in (400, 410, 422):
            with db.db() as c:
                if state(c, category) == s:
                    snapshot(c, t, category)
            return "reset"
        raise
    with db.db() as c:
        require(state(c, category) == s, "Boshqa ishchi yangiladi.")
        if nxt and nxt != cur:
            kind = "snapshot" if snap else "events"
            if c.execute(
                "select 1 from feed_seen where category=? and phase=? and cursor=?",
                (category, kind, nxt),
            ).fetchone():
                snapshot(c, t, category)
                return "reset"
            c.execute("insert into feed_seen values(?,?,?)", (category, kind, nxt))
        if snap:
            for g in rows:
                c.execute(
                    "insert or replace into feed_items values(?,?,'put_on_rent',?,0,0)",
                    (category, g["id"], json.dumps(g)),
                )
            phase = "snapshot" if nxt else "replay"
        else:
            for event in rows:
                apply(c, event, db.cfg, category)
            phase = "poll" if not rows or s["phase"] == "poll" else "replay"
            if phase == "poll" and category == "gifts":
                protect(c, t, db.cfg.wallet)
        c.execute(
            "update feed_state set phase=?,cursor=?,progress=?,updated=?,seq=seq+1 where category=?",
            (phase, nxt, t if nxt != cur else s["progress"], t, category),
        )
        return "idle" if not snap and not rows else "more"


def run(db, market, category="gifts"):
    backoff = 1
    while True:
        try:
            status = step(db, market, category=category)
            backoff = 1
            time.sleep(5 if status == "idle" else 0.35)
        except (Problem, OSError, sqlite3.Error) as exc:
            time.sleep(max(getattr(exc, "retry", 0), backoff))
            backoff = min(120, backoff * 2)
