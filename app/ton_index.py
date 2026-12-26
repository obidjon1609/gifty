"""Separate, searchable TON index. No writes to the reservation or price tables."""

import hashlib
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import Depends, Query, Request
from pydantic import BaseModel

from .provider import require
from .ton import TonAPI, canonical, item, metadata, preview

SEED = Path(__file__).with_name("tondata.json")
SCHEMA = """
CREATE TABLE IF NOT EXISTS gifts (
 seq INTEGER PRIMARY KEY, address TEXT NOT NULL UNIQUE, collection TEXT NOT NULL, kind TEXT NOT NULL,
 serial TEXT NOT NULL, model TEXT NOT NULL, backdrop TEXT NOT NULL, pattern TEXT NOT NULL,
 slug TEXT NOT NULL, preview TEXT, search TEXT NOT NULL, updated INTEGER NOT NULL,
 UNIQUE (kind,serial));
CREATE INDEX IF NOT EXISTS types ON gifts(kind,seq);
CREATE INDEX IF NOT EXISTS collections ON gifts(collection);
CREATE INDEX IF NOT EXISTS models ON gifts(model);
CREATE INDEX IF NOT EXISTS colors ON gifts(backdrop);
CREATE INDEX IF NOT EXISTS symbols ON gifts(pattern);
CREATE INDEX IF NOT EXISTS numbers ON gifts(serial);
CREATE TABLE IF NOT EXISTS progress(key TEXT PRIMARY KEY,value TEXT);
CREATE TABLE IF NOT EXISTS other(address TEXT PRIMARY KEY,collection TEXT NOT NULL,record TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS other_coll ON other(collection);
"""
FIELDS = {
    "gift_type": "kind",
    "model": "model",
    "backdrop": "backdrop",
    "pattern": "pattern",
}
SORT = {
    "default": "seq",
    "number_asc": "cast(serial as integer),seq",
    "number_desc": "cast(serial as integer) desc,seq",
    "name": "kind,cast(serial as integer),seq",
}


class ChainGift(BaseModel):
    id: str
    collection_address: str
    gift_type: str
    name: str
    serial: str
    model: str
    backdrop: str
    pattern: str
    symbol: str
    image: str
    telegram_url: str
    explorer: str
    source: Literal["tonapi"]
    rental_offer: None = None


class SearchResult(BaseModel):
    total: int
    indexed: int
    count: int
    collections: int
    offset: int
    next_offset: int | None
    items: list[ChainGift]
    facets: dict[str, list[str]]


def serialize(row):
    serial = row["serial"]
    slug = row["slug"].split("-")[0] + "-" + serial
    return {
        "id": row["address"],
        "collection_address": row["collection"],
        "name": row["kind"],
        "gift_type": row["kind"],
        "serial": serial,
        "model": row["model"],
        "backdrop": row["backdrop"],
        "pattern": row["pattern"],
        "symbol": row["pattern"],
        "source": "tonapi",
        "image": row["preview"] or f"https://nft.fragment.com/gift/{row['slug']}.webp",
        "telegram_url": "https://t.me/nft/" + slug,
        "explorer": "https://tonviewer.com/" + row["address"],
        "rental_offer": None,
    }


def store(c, rows, stamp, seed=False):
    query = """INSERT INTO gifts(address,collection,kind,serial,model,backdrop,pattern,slug,preview,search,updated)
        VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(address) DO """
    query += (
        "NOTHING"
        if seed
        else """UPDATE SET model=excluded.model,backdrop=excluded.backdrop,
        pattern=excluded.pattern,slug=excluded.slug,preview=excluded.preview,search=excluded.search,updated=excluded.updated
        WHERE excluded.kind=gifts.kind AND excluded.serial=gifts.serial AND excluded.collection=gifts.collection"""
    )
    query += " ON CONFLICT(kind,serial) DO NOTHING"
    c.executemany(query, ((*r, " ".join(r[:8]).casefold(), stamp) for r in rows))


def get(c, key, default=""):
    row = c.execute("select value from progress where key=?", (key,)).fetchone()
    return row[0] if row else default


def put(c, key, value):
    c.execute("insert or replace into progress values (?,?)", (key, str(value)))


class Index:
    def __init__(self, cfg):
        self.file = cfg.db + ".ton"
        self.lock = Lock()
        self.loaded = False

    def db(self):
        Path(self.file).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        c = sqlite3.connect(self.file, timeout=20)
        c.row_factory = sqlite3.Row
        try:
            if not self.loaded:
                with self.lock:
                    if not self.loaded:
                        c.execute("pragma journal_mode=WAL")
                        c.executescript(SCHEMA)
                        raw = SEED.read_bytes()
                        key = hashlib.sha256(raw).hexdigest()
                        with c:
                            c.execute("begin immediate")
                            if get(c, "seed") != key:
                                data = json.loads(raw)
                                store(c, data["rows"], int(time.time()), seed=True)
                                c.execute(
                                    "delete from other where address in (select address from gifts)"
                                )
                                put(c, "seed", key)
                                put(c, "captured", data["captured_at"])
                        self.loaded = True
            return c
        except BaseException:
            c.close()
            raise

    def search(self, q, filters, collection, sort, limit, offset, facets):
        args = []
        where = []
        q = q.casefold().strip().replace("#", "")
        if q:
            if q.isdecimal():
                where.append("serial=?")
            else:
                where.append("instr(search,?)>0")
            args.append(q)
        if collection:
            where.append("collection=?")
            args.append(canonical(collection))
        for field, col in FIELDS.items():
            if filters.get(field):
                where.append(col + "=? COLLATE NOCASE")
                args.append(filters[field])
        clause = (" where " + " AND ".join(where)) if where else ""
        with closing(self.db()) as c:
            c.execute("begin")
            indexed = c.execute("select count(*) from gifts").fetchone()[0]
            total, ncoll = c.execute(
                "select count(*),count(distinct collection) from gifts" + clause, args
            ).fetchone()
            items = [
                serialize(r)
                for r in c.execute(
                    "select * from gifts"
                    + clause
                    + " order by "
                    + SORT[sort]
                    + " limit ? offset ?",
                    [*args, limit, offset],
                )
            ]
            choices = {}
            if facets:
                for field, col in FIELDS.items():
                    # Keep types selectable while narrowing dependent choices by type.
                    by_type = field != "gift_type" and bool(filters.get("gift_type"))
                    base = " where kind=? COLLATE NOCASE" if by_type else ""
                    choices[field] = [
                        row[0]
                        for row in c.execute(
                            f"select distinct {col} from gifts{base} order by {col} collate nocase",
                            [filters["gift_type"]] if by_type else [],
                        )
                    ]
            return {
                "items": items,
                "facets": choices,
                "count": len(items),
                "offset": offset,
                "total": total,
                "indexed": indexed,
                "collections": ncoll,
                "next_offset": offset + len(items)
                if offset + len(items) < total
                else None,
            }

    def one(self, address):
        with closing(self.db()) as c:
            row = c.execute(
                "select * from gifts where address=?", (canonical(address),)
            ).fetchone()
            require(row, "Katalogda bunday NFT topilmadi.", 404)
            return serialize(row)


def page(rows, limit, offset, mapper):
    return {
        "items": [mapper(r) for r in rows],
        "offset": offset,
        "next_offset": offset + len(rows) if len(rows) == limit else None,
        "source": "tonapi",
    }


def routes(api, cfg, db, customer, market, client=None):
    index = Index(cfg)
    remote = client or TonAPI(cfg.ton_token)
    deps = [Depends(customer)]

    def route(path, **kw):
        return api.get("/v1/ton/" + path, tags=["TON · NFT"], dependencies=deps, **kw)

    @route("nfts", response_model=SearchResult)
    def nfts(
        q: str = Query("", max_length=140),
        gift_type: str = Query("", max_length=100),
        model: str = Query("", max_length=120),
        backdrop: str = Query("", max_length=120),
        pattern: str = Query("", max_length=120),
        symbol: str = Query("", max_length=120),
        collection_address: str = Query("", max_length=70),
        sort: Literal["default", "number_asc", "number_desc", "name"] = "default",
        limit: int = Query(24, ge=1, le=100),
        offset: int = Query(0, ge=0, le=2**53),
        facets: bool = True,
    ):
        """TonAPI’dan indekslangan Telegram sovg‘alari. Katalog yozuvi savdo vakolatini bermaydi."""
        require(not pattern or not symbol or pattern == symbol, "Naqsh mos emas.", 422)
        return index.search(
            q,
            {
                "gift_type": gift_type,
                "model": model,
                "backdrop": backdrop,
                "pattern": pattern or symbol,
            },
            collection_address,
            sort,
            limit,
            offset,
            facets,
        )

    @route("archive")
    def archive(
        collection_address: str = Query("", max_length=70),
        offset: int = Query(0, ge=0, le=2**53),
        limit: int = Query(24, ge=1, le=100),
    ):
        """Barcha indekslangan NFT’lar. Telegram sovg‘alari va qolgan TON kolleksiyalari."""
        clause = " where collection=?" if collection_address else ""
        args = [canonical(collection_address)] if collection_address else []
        with closing(index.db()) as c:
            c.execute("begin")
            ng = c.execute("select count(*) from gifts" + clause, args).fetchone()[0]
            no = c.execute("select count(*) from other" + clause, args).fetchone()[0]
            result = (
                [
                    serialize(r)
                    for r in c.execute(
                        "select * from gifts"
                        + clause
                        + " order by seq limit ? offset ?",
                        [*args, limit, offset],
                    )
                ]
                if offset < ng
                else []
            )
            if len(result) < limit:
                result.extend(
                    json.loads(r[0])
                    for r in c.execute(
                        "select record from other"
                        + clause
                        + " order by rowid limit ? offset ?",
                        [*args, limit - len(result), max(0, offset - ng)],
                    )
                )
            return {
                "items": result,
                "indexed": ng + no,
                "offset": offset,
                "next_offset": offset + len(result)
                if offset + len(result) < ng + no
                else None,
            }

    @route("stats")
    def stats():
        with closing(index.db()) as c:
            count = c.execute("select count(*) from gifts").fetchone()[0]
            types = [
                dict(r)
                for r in c.execute(
                    "select collection as address,kind as gift_type,count(*) as count from gifts group by collection,kind order by count(*) desc"
                )
            ]
            return {
                "indexed": count,
                "collection_count": len(types),
                "collections": types,
                "snapshot_at": get(c, "captured"),
                "last_sync": get(c, "last_sync", None),
            }

    @route("nfts/{address}", response_model=ChainGift)
    def chain_details(address: str):
        return index.one(address)

    @route("nfts/{address}/offer")
    def rental_offer(address: str, request: Request):
        """Exact address match only. No prices inferred from TonAPI."""
        target = index.one(address)
        if cfg.mode == "demo":
            return {"state": "demo", "offer": None}
        result = find_offer(db, market, target)
        if result.get("offer"):
            for k in ("nano", "owner", "provider_discount") + (
                ("daily_uzs",) if getattr(request.state, "mini_key", None) else ()
            ):
                result["offer"].pop(k, None)
        return result

    @route("collections")
    def collections(
        offset: int = Query(0, ge=0, le=2147483647),
        limit: int = Query(24, ge=1, le=100),
    ):
        """TonAPI’dagi barcha turdagi kolleksiyalar. Jonli so‘rov."""
        return page(
            remote.collections(offset, limit),
            limit,
            offset,
            lambda raw: {
                "address": raw["address"],
                "name": metadata(raw).get("name"),
                "image": preview(raw),
                "approved_by": raw.get("approved_by", []),
            },
        )

    @route("collections/{address}/items")
    def collection_items(
        address: str,
        offset: int = Query(0, ge=0, le=2147483647),
        limit: int = Query(24, ge=1, le=100),
    ):
        """Ixtiyoriy TON kolleksiyasidagi NFT’lar. Jonli so‘rov."""
        return page(remote.collection(address, offset, limit), limit, offset, item)

    @route("items/{address}")
    def live_item(address: str):
        """Kolleksiyasi bo‘lmagan NFT ham manzili bilan olinadi."""
        return item(remote.call("nfts/" + canonical(address)))


def find_offer(db, market, target):
    cursor = ""
    for _ in range(3):
        data = db.catalog(
            market,
            cursor,
            collection_address=target["collection_address"],
            limit=100,
            include_sellable=db.cfg.allow_sellable,
            model=target["model"],
            backdrop=target["backdrop"],
            symbol=target["pattern"],
        )
        for offer in data["items"]:
            if canonical(offer["id"]) == target["id"]:
                return {
                    "state": "busy" if offer["busy"] else "listed",
                    "offer": offer,
                }
        cursor = data["cursor"]
        if not cursor:
            return {"state": "not_listed", "offer": None}
    return {"state": "incomplete", "offer": None}
