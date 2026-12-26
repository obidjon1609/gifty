"""Operator-only CLI for resumable, read-only TonAPI imports. No rental mutations."""

import argparse
import json
import time
from contextlib import closing
from datetime import UTC, datetime

from .config import Settings
from .provider import Problem
from .ton import TonAPI, canonical, item, telegram_gift
from .ton_index import Index, get, put, store


def request(fn):
    for attempt in range(5):
        try:
            return fn()
        except Problem as e:
            if e.code not in (429, 503) or attempt == 4:
                raise
            time.sleep(max(e.retry, 2**attempt))


def add(c, raws, collection):
    normal = []
    other = []
    for raw in raws:
        if not isinstance(raw, dict):
            continue
        try:
            if (
                collection
                and canonical((raw.get("collection") or {}).get("address"))
                != collection
            ):
                continue
            gift = telegram_gift(raw)
            if gift:
                normal.append(gift)
            elif collection:
                r = item(raw)
                val = json.dumps(r, ensure_ascii=False, separators=(",", ":"))
                if len(val) < 65000:
                    other.append((r["id"], collection, val))
        except (TypeError, AttributeError, ValueError, KeyError, Problem):
            continue
    stamp = int(time.time())
    store(c, normal, stamp)
    c.executemany("DELETE FROM other WHERE address=?", [(r[0],) for r in normal])
    c.executemany(
        """INSERT INTO other(address,collection,record)
    SELECT ?,?,? WHERE NOT EXISTS(SELECT 1 FROM gifts WHERE address=?) ON CONFLICT(address) DO UPDATE SET collection=excluded.collection,record=excluded.record""",
        [(*r, r[0]) for r in other],
    )


def sync(index, client, source="minter", pages=5, size=100, address=None, reset=False):
    """Store the cursor in the same transaction as each page, always outside HTTP calls."""
    if source == "collection":
        address = canonical(address)
    key = "sync:" + source + (":" + address if source == "collection" else "")
    with closing(index.db()) as c:
        state = json.loads(get(c, key, "{}")) if not reset else {}
        if not state:
            if source == "collection":
                state = {"queue": [address], "last": True}
            if source == "gifts":
                state = {
                    "queue": [
                        r[0]
                        for r in c.execute(
                            "select distinct collection from gifts order by collection"
                        )
                    ],
                    "last": True,
                }
        for _ in range(pages):
            offset = state.get("offset", 0)
            queue = state.get("queue", [])
            if source == "all" and not queue:
                start = state.get("collections_offset", 0)
                batch = request(lambda start=start: client.collections(start, 100))
                queue = list(dict.fromkeys(canonical(i["address"]) for i in batch))
                state = {
                    "queue": queue,
                    "collections_offset": start + len(batch),
                    "last": len(batch) < 100,
                }
                with c:
                    put(c, key, json.dumps(state if queue else {}))
                if not queue:
                    return True
                continue
            if source == "minter":
                coll = None
                rows = request(lambda offset=offset: client.gifts(offset, size))
            else:
                if not queue:
                    return True
                coll = queue[0]
                rows = request(
                    lambda coll=coll, offset=offset: client.collection(
                        coll, offset, size
                    )
                )
            final = len(rows) < size
            if final and coll:
                queue.pop(0)
            state["offset"] = 0 if final else offset + len(rows)
            complete = final and not queue and (source == "minter" or state.get("last"))
            with c:
                add(c, rows, coll)
                put(c, key, json.dumps({} if complete else state))
                put(c, "last_sync", datetime.now(UTC).isoformat(timespec="seconds"))
            if complete:
                return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", choices=("minter", "gifts", "all", "collection"), default="minter"
    )
    parser.add_argument("--address")
    parser.add_argument("--pages", type=int, default=5)
    parser.add_argument("--size", type=int, default=100)
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Only restart this source's cursor. Existing items remain.",
    )
    parser.add_argument(
        "--repeat", type=int, default=0, help="Seconds between batches, 0 for one run"
    )
    a = parser.parse_args()
    if (
        a.pages < 1
        or a.size not in range(1, 101)
        or a.repeat < 0
        or a.source == "collection"
        and not a.address
    ):
        parser.error("Check address, pages, repeat and size (1–100)")
    cfg = Settings()
    index = Index(cfg)
    client = TonAPI(cfg.ton_token)
    while True:
        try:
            finished = sync(
                index, client, a.source, a.pages, a.size, a.address, a.reset
            )
            with closing(index.db()) as c:
                print(
                    json.dumps(
                        {
                            "finished": finished,
                            "source": a.source,
                            "gifts": c.execute("select count(*) from gifts").fetchone()[
                                0
                            ],
                            "other": c.execute("select count(*) from other").fetchone()[
                                0
                            ],
                        }
                    ),
                    flush=True,
                )
        except Problem as e:
            if not a.repeat:
                raise SystemExit(str(e)) from None
            print(str(e), flush=True)
        if not a.repeat:
            return
        a.reset = False
        time.sleep(a.repeat)


if __name__ == "__main__":
    main()
