import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from . import access, browse, categories, control, feed
from .config import DAY, WEB
from .pricing import METHODS, quote
from .provider import Problem, require


def now():
    return int(time.time())


def pack(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


BUSY = "('reserved','checkout','paid','signing','active','displaying','shown','refunding','review')"
PUBLIC = (
    "id",
    "gift",
    "days",
    "total",
    "status",
    "created",
    "expires",
    "end",
    "method",
    "currency",
    "breakdown",
    "invoice",
    "slug",
)


def public(row):
    data = {k: row[k] for k in PUBLIC}
    data["gift"] = json.loads(data["gift"])
    data["breakdown"] = json.loads(data["breakdown"]) if data["breakdown"] else None
    if data["status"] != "reserved":
        data["invoice"] = None
    return data


class Store:
    def __init__(self, settings):
        self.cfg = settings
        Path(settings.db).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.db() as c:
            c.executescript(feed.SCHEMA)
            c.executescript(access.SCHEMA)
            c.executescript(f"""
            CREATE TABLE IF NOT EXISTS controls(id integer primary key,body text not null);
            CREATE TABLE IF NOT EXISTS listing(item text primary key,hidden integer,daily_xtr integer,daily_uzs integer);
            CREATE TABLE IF NOT EXISTS history(rev integer primary key autoincrement,uid integer,created integer,action text,changes text);
            CREATE TABLE IF NOT EXISTS actions(id text primary key,uid integer not null,expires integer not null,data text not null);
            CREATE TABLE IF NOT EXISTS env(id INTEGER PRIMARY KEY CHECK(id=1),mode TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS catalog(item TEXT PRIMARY KEY,data TEXT,seen INTEGER);
            CREATE TABLE IF NOT EXISTS orders(
             id TEXT PRIMARY KEY,uid INTEGER,item TEXT,gift TEXT,days INTEGER,total INTEGER,status TEXT,
             created INTEGER,expires INTEGER,end INTEGER,idem TEXT,invoice TEXT,charge TEXT UNIQUE,
             checkout TEXT UNIQUE,sign_time INTEGER,tx_until INTEGER,slug TEXT, UNIQUE(uid,idem));
            CREATE UNIQUE INDEX IF NOT EXISTS occupancy ON orders(item) WHERE status IN {BUSY};
            CREATE TABLE IF NOT EXISTS exceptions(charge TEXT PRIMARY KEY,uid INTEGER,oid TEXT,amount INTEGER,created INTEGER);
            CREATE TABLE IF NOT EXISTS poll(id INTEGER PRIMARY KEY,offset INTEGER);
            CREATE TABLE IF NOT EXISTS payment_alerts(oid TEXT PRIMARY KEY,sent INTEGER);
            """)
            c.execute("BEGIN IMMEDIATE")
            feed.upgrade(c)
            if "currency" not in {
                x[1] for x in c.execute("pragma table_info(exceptions)")
            }:
                c.execute(
                    "alter table exceptions add column currency text default 'unknown'"
                )
            cols = {x[1] for x in c.execute("pragma table_info(orders)")}
            for key, spec in [
                ("currency", "TEXT NOT NULL DEFAULT 'XTR'"),
                ("method", "TEXT NOT NULL DEFAULT 'stars'"),
                ("breakdown", "TEXT"),
                ("prepare_at", "INTEGER"),
            ]:
                if key not in cols:
                    c.execute(f"ALTER TABLE orders ADD COLUMN {key} {spec}")
            c.execute("""CREATE TABLE IF NOT EXISTS payments(
                ref INTEGER PRIMARY KEY AUTOINCREMENT,method TEXT NOT NULL,tx TEXT NOT NULL,
                oid TEXT UNIQUE NOT NULL,amount INTEGER NOT NULL,started INTEGER NOT NULL,
                created INTEGER NOT NULL,paid INTEGER DEFAULT 0, cancelled INTEGER DEFAULT 0,
                state INTEGER NOT NULL DEFAULT 1, reason INTEGER, UNIQUE(method,tx))""")
            c.execute(
                "CREATE TABLE IF NOT EXISTS browser(key TEXT PRIMARY KEY,uid INTEGER,expires INTEGER)"
            )
            c.execute("insert or ignore into env values(1,?)", (settings.mode,))
            row = c.execute("select mode from env").fetchone()
            if row[0] != settings.mode:
                raise RuntimeError("Sinov va live bazalari alohida bo‘lishi kerak.")

    @contextmanager
    def db(self, timeout=5):
        c = sqlite3.connect(self.cfg.db, timeout=timeout)
        c.row_factory = sqlite3.Row
        try:
            c.execute("begin immediate")
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def sweep(self, c):
        t = now()
        c.execute(
            """UPDATE payments SET state=-1,reason=4,cancelled=? WHERE state=1 AND oid IN
          (SELECT id FROM orders WHERE status='checkout' AND expires<=?)""",
            (t * 1000, t),
        )
        c.execute(
            "UPDATE orders SET status='expired' WHERE status IN ('reserved','checkout') AND expires<=?",
            (t,),
        )
        c.execute(
            "UPDATE orders SET status='finished' WHERE status IN ('active','shown','displaying') AND end<=?",
            (t,),
        )

    def catalog(self, market, cursor="", *, viewer=0, **filters):
        if self.cfg.mode == "demo":
            items, nxt = (
                json.loads((WEB / "gifts.json").read_text(encoding="utf-8")),
                None,
            )
        else:
            items, nxt = browse.page(self, market, viewer, "gifts", cursor, filters)
        with self.db() as c:
            self.sweep(c)
            c.executemany(
                "insert or replace into catalog values(?,?,?)",
                [(g["id"], pack(g), now()) for g in items],
            )
            if self.cfg.mode == "live":
                items = [g for g in items if feed.allows(c, g)]
            policy = control.settings(c, self.cfg)
            items = [
                x for g in items if (x := control.apply_price(c, self.cfg, g, policy))
            ]
            busy = {
                r[0]
                for r in c.execute(f"select item from orders where status in {BUSY}")
            }
        facets = {
            k: sorted({g[k] for g in items if g.get(k)})
            for k in ("gift_type", "model", "backdrop", "pattern")
        }

        def accepts(g):
            for k in facets:
                v = filters.get(k) or (
                    filters.get("symbol") if k == "pattern" else None
                )
                if v and (g.get(k) or "").casefold() != v.casefold():
                    return False
            if filters.get("days") and not g["min"] <= filters["days"] <= g["max"]:
                return False
            if (
                not filters.get("min_uzs", 0)
                <= g["daily_uzs"]
                <= filters.get("max_uzs", 10**12)
            ):
                return False
            if (
                not filters.get("min_xtr", 0)
                <= g["daily_xtr"]
                <= filters.get("max_xtr", 10**12)
            ):
                return False
            return (
                filters.get("q", "").strip().lstrip("#").casefold()
                in " ".join(
                    str(g.get(k) or "") for k in (*facets, "serial", "id")
                ).casefold()
            )

        if self.cfg.mode == "demo":
            sort = filters.get("sort_by")
            if sort == "price_per_day":
                items.sort(key=lambda g: g["daily_uzs"])
            elif sort == "min_price":
                items.sort(key=lambda g: g["daily_uzs"] * g["min"])
            elif sort in ("duration_asc", "duration_desc"):
                items.sort(key=lambda g: g["min"], reverse=sort.endswith("desc"))
            elif sort in ("item_num_asc", "item_num_desc"):
                items.sort(
                    key=lambda g: int(g["serial"]), reverse=sort.endswith("desc")
                )
        return {
            "items": [dict(g, busy=g["id"] in busy) for g in items if accepts(g)],
            "cursor": nxt,
            "facets": facets,
        }

    def cached(self, item, conn=None):
        if conn is None:
            with self.db() as c:
                return self.cached(item, c)
        entry = conn.execute(
            "select data from catalog where item=? and seen>=?", (item, now() - 300)
        ).fetchone()
        require(entry, "Katalogni yangilang.")
        g = json.loads(entry[0])
        require("daily_uzs" in g, "Katalogni yangilang.")
        if self.cfg.mode == "live":
            categories.require_gift(g)
            require(
                not g.get("sellable") or self.cfg.allow_sellable,
                "Erta tugashi mumkin bo‘lgan takliflar yopiq.",
            )
            require(
                feed.allows(conn, g), "Taklif o‘zgargan yoki sinxronlash tugamagan."
            )
        offer = control.apply_price(conn, self.cfg, g)
        require(offer, "Taklif vaqtincha yopiq.")
        return offer

    def get(self, oid, uid=None, c=None):
        if c is None:
            with self.db() as conn:
                self.sweep(conn)
                return self.get(oid, uid, conn)
        r = c.execute("select * from orders where id=?", (oid,)).fetchone()
        require(r and (uid is None or r["uid"] == uid), "Buyurtma topilmadi.", 404)
        return r

    def orders(self, uid):
        with self.db() as c:
            self.sweep(c)
            if uid is None:
                rows = c.execute(
                    "select * from orders where status in ('paid','signing','review','refunding') order by created"
                )
            else:
                rows = c.execute(
                    "select * from orders where uid=? order by created desc, rowid desc limit 100",
                    (uid,),
                )
            return [public(r) for r in rows]

    def reserve(self, uid, item, days, idem, quoted, method="stars", expected=None):
        with self.db() as c:
            self.sweep(c)
            r = c.execute(
                "select * from orders where uid=? and idem=?", (uid, idem)
            ).fetchone()
            if r:
                require(
                    (r["item"], r["days"], r["total"], r["method"])
                    == (item, days, quoted, method),
                    "So‘rov kaliti ishlatilgan.",
                )
                return r, False
            require(
                control.allowed(c, self.cfg, uid, item), "Yangi buyurtma yopiq.", 403
            )
            g = self.cached(item, c)
            require(expected is None or g == expected, "Narx yoki taklif o‘zgardi.")
            require(method in METHODS, "To‘lov usuli noto‘g‘ri.", 422)
            calc = quote(
                g,
                days,
                METHODS[method],
                control.tariff(self.cfg, control.settings(c, self.cfg)),
            )
            if self.cfg.mode == "live":
                require(
                    g["nano"] * days <= self.cfg.max_nano,
                    "Ijara operator limitidan oshdi.",
                )
                holds = c.execute(
                    "select count(*) from orders where uid=? and status in ('reserved','checkout')",
                    (uid,),
                ).fetchone()[0]
                require(holds < 3, "Avval ochiq buyurtmalarni yakunlang.", 429)
            total = calc["total"]
            require(
                total == quoted,
                "Narx o‘zgardi. Katalogni yangilang.",
            )
            oid = uuid.uuid4().hex
            try:
                c.execute(
                    """insert into orders(id,uid,item,gift,days,total,status,created,expires,idem,method,currency,breakdown)
                            values(?,?,?,?,?,?,'reserved',?,?,?,?,?,?)""",
                    (
                        oid,
                        uid,
                        item,
                        pack(g),
                        days,
                        total,
                        now(),
                        now() + 600,
                        idem,
                        method,
                        METHODS[method],
                        pack(calc),
                    ),
                )
            except sqlite3.IntegrityError:
                raise Problem("Sovg‘a band. Boshqasini tanlang.") from None
            return self.get(oid, uid, c), True

    @contextmanager
    def preparing(self, oid):
        # No database lock across a provider call. Only the current lease owner
        # can transition to signing. A crashed worker's lease eventually expires.
        with self.db() as c:
            started = now()
            r = self.get(oid, c=c)
            require(r["status"] == "paid" and r["charge"], "To‘lov tasdiqlanmagan.")
            require(
                (r["prepare_at"] or 0) < started - 1200,
                "So‘rov allaqachon tayyorlanmoqda.",
            )
            c.execute("update orders set prepare_at=? where id=?", (started, oid))
        try:
            yield r, started
        finally:
            with self.db() as c:
                c.execute(
                    "update orders set prepare_at=null where id=? and prepare_at=?",
                    (oid, started),
                )

    def change(self, oid, old, new, *, lease=None, owner=None, **kw):
        with self.db() as c:
            self.sweep(c)
            r = self.get(oid, owner, c=c)
            require(r["status"] in old.split(), "Buyurtma holati o‘zgardi. Yangilang.")
            if r["status"] == "paid":
                if new == "signing":
                    require(
                        lease is not None
                        and lease == r["prepare_at"]
                        and lease >= now() - 1200,
                        "Tasdiqlash muddati tugadi.",
                    )
                else:
                    require(
                        (r["prepare_at"] or 0) < now() - 1200,
                        "Operator so‘rovi davom etmoqda.",
                    )
            if new == "refunding" and r["status"] == "signing":
                # A trace may have arrived during the provider lookup. Check in
                # the same transaction that claims the refund.
                require(
                    not c.execute(
                        "select 1 from funding where oid=? and tx is not null", (oid,)
                    ).fetchone(),
                    "Zanjir dalili bor. Qaytarishni qo‘lda tekshiring.",
                )
            if new == "signing":
                request = kw.pop("request")
                c.execute(
                    "insert into funding(oid,request) values(?,?)", (oid, pack(request))
                )
            cols = ["status=?"] + [k + "=?" for k in kw]
            c.execute(
                "update orders set " + ",".join(cols) + " where id=?",
                (new, *kw.values(), oid),
            )
            return self.get(oid, c=c)

    def checkout(self, q):
        if self.cfg.mode != "live" or not self.cfg.can_buy(q["from"]["id"]):
            return False
        with self.db(timeout=0.35) as c:
            self.sweep(c)
            r = c.execute(
                "select * from orders where id=?", (q["invoice_payload"],)
            ).fetchone()
            if (
                not r
                or r["method"] != "stars"
                or not categories.is_gift(json.loads(r["gift"]))
                or (q["from"]["id"], q["currency"], q["total_amount"])
                != (
                    r["uid"],
                    "XTR",
                    r["total"],
                )
            ):
                return False
            if not control.allowed(c, self.cfg, r["uid"], r["item"]):
                return False
            if (
                json.loads(r["gift"]).get("sellable") and not self.cfg.allow_sellable
            ) or not feed.allows(c, json.loads(r["gift"])):
                return False
            if r["status"] == "checkout":
                return r["checkout"] == q["id"]
            if r["status"] != "reserved" or not r["invoice"]:
                return False
            c.execute(
                "update orders set status='checkout',checkout=?,expires=? where id=?",
                (q["id"], now() + 900, r["id"]),
            )
            return True

    def refunded(self, p, uid):
        if p.get("currency") != "XTR":
            return
        with self.db() as c:
            details = (
                p.get("telegram_payment_charge_id"),
                p.get("invoice_payload"),
                p.get("total_amount"),
                uid,
            )
            c.execute(
                """update orders set status='refunded' where charge=? and id=? and total=? and uid=? and method='stars' and status='refunding'""",
                details,
            )
            c.execute(
                """update refund_extra set status='refunded' where charge in (select charge from exceptions where charge=? and oid=? and amount=? and uid=? and currency='XTR')""",
                details,
            )

    def payment(self, uid, p):
        # Called only by the Bot API polling process. No public payment confirmation endpoint.
        oid, charge = p["invoice_payload"], p["telegram_payment_charge_id"]
        with self.db() as c:
            if c.execute("select 1 from orders where charge=?", (charge,)).fetchone():
                return "duplicate"
            if c.execute(
                "select 1 from exceptions where charge=?", (charge,)
            ).fetchone():
                return "duplicate"
            r = c.execute("select * from orders where id=?", (oid,)).fetchone()
            if (
                not r
                or r["method"] != "stars"
                or not categories.is_gift(json.loads(r["gift"]))
                or r["status"] != "checkout"
                or r["expires"] <= now()
                or (r["uid"], r["total"], "XTR")
                != (uid, p["total_amount"], p["currency"])
            ):
                c.execute(
                    "insert into exceptions values(?,?,?,?,?,?)",
                    (charge, uid, oid, p["total_amount"], now(), p["currency"]),
                )
                return "review"
            c.execute(
                "update orders set status='paid',charge=? where id=?", (charge, oid)
            )
            return "paid"

    def reconcile(self, oid, market):
        r = self.get(oid)
        if r["status"] != "signing":
            return r
        categories.require_gift(json.loads(r["gift"]))
        active = market.rented(r["item"])
        if not active:
            return r
        if (
            active["duration"] != r["days"] * DAY
            or int(active["price_per_day"]) != json.loads(r["gift"])["nano"]
            or active.get("is_sellable_during_rent")
            != json.loads(r["gift"]).get("sellable", False)
            or active["end_time"] <= now()
            or not r["sign_time"] - 30
            <= active["end_time"] - active["duration"]
            <= min(now() + 30, r["tx_until"] + 120)
        ):
            return self.change(oid, "signing", "review")
        with self.db() as c:
            evidence = c.execute(
                "select * from funding where oid=? and tx is not null", (oid,)
            ).fetchone()
            if not evidence:
                return r
            mirror = feed.state(c)
            if mirror and (
                mirror["phase"] != "poll" or now() - mirror["updated"] > feed.MAX_LAG
            ):
                return r
            event = c.execute(
                "select * from feed_items where category='gifts' and item=?",
                (r["item"],),
            ).fetchone()
            if event and event["ts"] >= r["sign_time"] and event["kind"] == "rented":
                d = json.loads(event["body"])
                from .ton import canonical

                if (
                    not d.get("rented_by")
                    or canonical(d["rented_by"]) != self.cfg.wallet.lower()
                    or d["end_time"] != active["end_time"]
                    or d["is_extend"]
                ):
                    c.execute(
                        "update orders set status='review' where id=? and status='signing'",
                        (oid,),
                    )
                    return self.get(oid, c=c)
            if (
                abs(evidence["chain_time"] - (active["end_time"] - active["duration"]))
                > 120
            ):
                c.execute(
                    "update orders set status='review' where id=? and status='signing'",
                    (oid,),
                )
                return self.get(oid, c=c)
        return self.change(oid, "signing", "active", end=active["end_time"])
