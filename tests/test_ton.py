import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import httpx
import test_gifty as old
from api_client import TestClient

from app.config import Settings
from app.main import create_app
from app.provider import Problem
from app.ton import MINTER, TonAPI, canonical, telegram_gift
from app.ton_index import SEED, Index
from app.ton_sync import sync

COLL = "0:" + "f" * 64
ADDR = "0:" + "e" * 64


def raw(address=ADDR):
    return {
        "address": address,
        "collection": {"address": COLL},
        "verified": True,
        "trust": "whitelist",
        "metadata": {
            "name": "Test Gift #902",
            "image": "https://nft.fragment.com/gift/testgift-902.webp",
            "attributes": [
                {"trait_type": n, "value": v}
                for n, v in [("Model", "New"), ("Backdrop", "Sky"), ("Symbol", "Day")]
            ],
        },
    }


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cfg = Settings(mode="demo", db=tmp.name + "/orders.db", sales=False)
        cls.idx = Index(cfg)
        cls.client = TestClient(create_app(cfg, ton_client=object()))
        cls.head = cls.client.get("/v1/ton/nfts?limit=1").json()["items"][0]

    def test_snapshot_unique_and_complete(self):
        source = json.loads(SEED.read_bytes())
        self.assertGreater(len(source["rows"]), 20000)
        self.assertEqual(len(source["rows"]), len({r[0] for r in source["rows"]}))
        self.assertTrue(
            all(
                all(r[:8]) and canonical(r[0]) == r[0] and canonical(r[1]) == r[1]
                for r in source["rows"]
            )
        )
        self.assertTrue(
            all(
                (Path("app/web/ton") / (slug + ".webp")).is_file()
                for slug in source["local"]
            )
        )
        stats = self.client.get("/v1/ton/stats").json()
        self.assertEqual(stats["indexed"], len(source["rows"]))
        self.assertEqual(stats["collection_count"], len({r[1] for r in source["rows"]}))
        self.assertEqual(
            sum(row["count"] for row in stats["collections"]), stats["indexed"]
        )

    def test_last_page_filters_and_search(self):
        h = self.head
        n = self.client.get("/v1/ton/stats").json()["indexed"]
        last = self.client.get(
            "/v1/ton/nfts", params={"offset": n - 1, "facets": "false"}
        ).json()
        self.assertEqual(last["count"], 1)
        self.assertIsNone(last["next_offset"])
        x = last["items"][0]
        self.assertNotEqual(h["id"], x["id"])
        query = {
            k: x[k]
            for k in ["model", "backdrop", "pattern", "gift_type", "collection_address"]
        }
        query["q"] = x["name"] + " #" + x["serial"]
        result = self.client.get("/v1/ton/nfts", params=query).json()
        self.assertEqual(result["items"], [x])
        self.assertEqual(self.client.get("/v1/ton/nfts/" + x["id"]).json(), x)
        self.assertEqual(self.client.get("/v1/ton/nfts?limit=101").status_code, 422)
        self.assertEqual(self.client.get("/v1/ton/nfts?offset=-1").status_code, 422)
        self.assertEqual(
            self.client.get("/v1/ton/nfts?pattern=a&symbol=b").status_code, 422
        )

    def test_no_synthetic_offer(self):
        path = "/v1/ton/nfts/" + self.head["id"]
        self.assertIsNone(self.client.get(path + "/offer").json()["offer"])
        self.assertEqual(
            self.client.post(
                "/v1/quote", json={"item": self.head["id"], "days": 2}
            ).status_code,
            409,
        )

    def test_real_offer_needs_exact_address(self):
        f = old.Suite()
        f.setUp()
        self.addCleanup(f.doCleanups)
        path = "/v1/ton/nfts/" + self.head["id"] + "/offer"
        f.raw["nft_name"] = self.head["name"] + " #" + self.head["serial"]
        f.raw["attributes"] = [
            {"trait_type": key.title(), "value": self.head[key]}
            for key in ("model", "backdrop", "symbol")
        ]
        self.assertEqual(f.web.get(path).status_code, 401)
        self.assertIsNone(f.web.get(path, headers=f.headers()).json()["offer"])
        f.raw["nft_address"] = self.head["id"]
        res = f.web.get(path, headers=f.headers()).json()
        self.assertEqual(res["state"], "listed")
        self.assertEqual(res["offer"]["id"], self.head["id"])


class TonTests(unittest.TestCase):
    def test_metadata_scope(self):
        self.assertEqual(
            telegram_gift(raw())[2:7], ["Test Gift", "902", "New", "Sky", "Day"]
        )
        self.assertIsNone(telegram_gift(raw() | {"verified": False}))
        self.assertIsNone(telegram_gift(raw() | {"trust": "blacklist"}))
        self.assertIsNone(telegram_gift(raw() | {"metadata": {"name": "Unsupported"}}))
        self.assertTrue(canonical(MINTER).startswith("0:"))
        self.assertRaises(Problem, canonical, "https://example.org/")

    def test_pages(self):
        calls = []

        def transport(r):
            calls.append(r.url)
            if r.url.path.endswith("/collections"):
                return httpx.Response(
                    200, json={"nft_collections": [{"address": COLL}]}
                )
            if r.url.path.endswith("/items"):
                return httpx.Response(200, json={"nft_items": [raw()]})
            return httpx.Response(200, json=raw())

        client = TonAPI(transport=httpx.MockTransport(transport), interval=0)
        with tempfile.TemporaryDirectory() as root:
            api = TestClient(
                create_app(
                    Settings(mode="demo", sales=False, db=root + "/x"),
                    ton_client=client,
                )
            )
            self.assertEqual(
                api.get("/v1/ton/collections?offset=3&limit=1").json()["next_offset"], 4
            )
            response = api.get(
                "/v1/ton/collections/" + COLL + "/items?limit=100&offset=10"
            ).json()
            self.assertEqual(response["items"][0]["id"], ADDR)
            self.assertEqual(calls[-1].params["offset"], "10")
            self.assertEqual(api.get("/v1/ton/items/" + ADDR).json()["model"], "New")
            self.assertEqual(api.get("/v1/ton/items/not-valid").status_code, 422)
            self.assertEqual(len(calls), 3)

    def test_resume_dedup_and_archive(self):
        batch = []

        class Remote:
            def collections(self, off, limit):
                return [{"address": COLL}]

            def collection(self, addr, off, limit):
                batch.append(off)
                return (
                    [raw()]
                    if off == 0
                    else [
                        {
                            "address": old.ITEM,
                            "collection": {"address": COLL},
                            "metadata": {"name": "Other NFT"},
                        }
                    ]
                    if off == 1
                    else []
                )

        with tempfile.TemporaryDirectory() as root:
            cfg = Settings(mode="demo", sales=False, db=root + "/x")
            idx = Index(cfg)
            with closing(idx.db()) as c:
                self.assertFalse(sync(idx, Remote(), "all", pages=2, size=1))
                self.assertTrue(sync(Index(cfg), Remote(), "all", pages=2, size=1))
                self.assertTrue(
                    sync(idx, Remote(), "collection", pages=4, size=1, address=COLL)
                )
                self.assertEqual(batch, [0, 1, 2] * 2)
                self.assertEqual(
                    c.execute(
                        "select count(*) from gifts where address=?", (ADDR,)
                    ).fetchone()[0],
                    1,
                )
            web = TestClient(create_app(cfg, ton_client=object()))
            r = web.get("/v1/ton/archive?collection_address=" + COLL).json()
            self.assertEqual(r["indexed"], 2)
            self.assertEqual([g["id"] for g in r["items"]], [ADDR, old.ITEM])
            self.assertEqual(web.get("/v1/ton/nfts/" + old.ITEM).status_code, 404)

    def test_429_is_forwarded(self):
        remote = TonAPI(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(429, headers={"retry-after": "12"})
            )
        )
        with self.assertRaises(Problem) as raised:
            remote.collections(0, 1)
        self.assertEqual((raised.exception.code, raised.exception.retry), (429, 12))
