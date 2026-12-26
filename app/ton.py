"""TonAPI read-only services. Never infer rental permissions from chain ownership."""

import base64
import binascii
import re
import time
from threading import Lock

import httpx

from .provider import Problem, require

MINTER = "EQAVgTYjmtsV3VnfkMZB-e_TEs_rhmTyGPTD5fzp2V5sBwm6"
API = "https://tonapi.io/v2/"
RAW = re.compile(r"(?:0|-1):[0-9A-Fa-f]{64}")
FRAGMENT = re.compile(r"https://nft\.fragment\.com/gift/([a-z0-9]+)-([0-9]+)(c?)\.webp")
PREVIEW = re.compile(r"https://cache\.tonkeeper\.com/imgproxy/[A-Za-z0-9_:./-]{1,620}")


def canonical(address):
    if isinstance(address, str):
        if RAW.fullmatch(address):
            return address.lower()
        if re.fullmatch(r"[A-Za-z0-9_-]{48}", address):
            data = base64.urlsafe_b64decode(address)
            if (
                data[0] in (17, 81)
                and data[1] in (0, 255)
                and int.from_bytes(data[-2:], "big") == binascii.crc_hqx(data[:34], 0)
            ):
                return ("0:" if data[1] == 0 else "-1:") + data[2:34].hex()
    raise Problem("TON manzilini tekshiring.", 422)


def metadata(raw):
    meta = raw.get("metadata")
    return meta if isinstance(meta, dict) else {}


def fields(raw):
    attrs = metadata(raw).get("attributes") or []
    if not isinstance(attrs, list):
        return {}
    return {
        str(t.get("trait_type", "")).casefold().strip(): str(t["value"]).strip()[:120]
        for t in attrs
        if isinstance(t, dict) and isinstance(t.get("value"), (int, float, str))
    }


def preview(raw):
    for v in raw.get("previews") or []:
        if (
            isinstance(v, dict)
            and v.get("resolution") == "500x500"
            and PREVIEW.fullmatch(str(v.get("url", "")))
        ):
            return v["url"]
    return None


def telegram_gift(raw):
    if raw.get("verified") is not True or raw.get("trust") != "whitelist":
        return None
    meta = metadata(raw)
    image = FRAGMENT.fullmatch(str(meta.get("image", "")))
    name = re.fullmatch(r"(.{1,80}) #([0-9]{1,16})", str(meta.get("name", "")))
    if not name or not image or name[2] != image[2]:
        return None
    attrs = fields(raw)
    model = attrs.get("model")
    bg = attrs.get("backdrop") or attrs.get("background")
    pattern = attrs.get("symbol") or attrs.get("pattern")
    if not all([model, bg, pattern]):
        return None
    try:
        addr = canonical(raw["address"])
        coll = canonical(raw["collection"]["address"])
    except (KeyError, TypeError, Problem):
        return None
    return [
        addr,
        coll,
        name[1],
        name[2],
        model,
        bg,
        pattern,
        image[1] + "-" + image[2] + image[3],
        preview(raw),
    ]


def item(raw):
    meta = metadata(raw)
    attrs = fields(raw)
    coll = raw.get("collection") or {}
    return {
        "id": canonical(raw["address"]),
        "collection_address": coll.get("address"),
        "collection": coll.get("name"),
        "name": meta.get("name"),
        "image": preview(raw),
        "model": attrs.get("model"),
        "backdrop": attrs.get("backdrop") or attrs.get("background"),
        "pattern": attrs.get("symbol") or attrs.get("pattern"),
        "attributes": meta.get("attributes"),
        "verified": raw.get("verified") is True,
        "trust": raw.get("trust"),
        "source": "tonapi",
        "rental_offer": None,
    }


class TonAPI:
    """A bounded client; only trusted endpoint templates are used."""

    def __init__(self, token="", transport=None, interval=1.25):
        self.client = httpx.Client(
            base_url=API,
            headers={"Authorization": "Bearer " + token} if token else {},
            timeout=35,
            transport=transport,
            follow_redirects=False,
        )
        self.lock = Lock()
        self.next = 0
        self.interval = interval
        self.cache = {}

    def call(self, path, **params):
        key = (path, tuple(params.items()))
        with self.lock:
            now = time.monotonic()
            if key in self.cache and self.cache[key][0] > now:
                return self.cache[key][1]
            if now < self.next:
                raise Problem(
                    "TonAPI so‘rovlar orasida tanaffus talab qiladi.",
                    429,
                    max(1, int(self.next - now) + 1),
                )
            self.next = now + self.interval
        try:
            res = self.client.get(path, params=params)
            if res.status_code == 429:
                delay = res.headers.get("retry-after", "8")
                wait = int(delay) if delay.isdigit() else 8
                with self.lock:
                    self.next = time.monotonic() + max(1, wait)
                raise Problem("TonAPI limiti.", 429, wait)
            if res.status_code == 404:
                raise Problem("TON’da topilmadi.", 404)
            if res.status_code in (400, 401, 403):
                raise Problem(
                    "TonAPI manzil, limit yoki API kalitini qabul qilmadi.", 502
                )
            res.raise_for_status()
            body = res.json()
            require(
                isinstance(body, dict) and "error" not in body,
                "TonAPI javobi noto‘g‘ri.",
                502,
            )
        except (httpx.HTTPError, ValueError):
            raise Problem("TonAPI bilan aloqa uzildi.", 503) from None
        with self.lock:
            if len(self.cache) >= 12:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = (time.monotonic() + 45, body)
        return body

    def page(self, path, key, offset, limit):
        rows = self.call(path, offset=offset, limit=limit).get(key)
        require(isinstance(rows, list), "TonAPI sahifasi qaytmadi.", 502)
        return rows

    def collections(self, offset, limit):
        return self.page("nfts/collections", "nft_collections", offset, limit)

    def collection(self, address, offset, limit):
        return self.page(
            "nfts/collections/" + canonical(address) + "/items",
            "nft_items",
            offset,
            limit,
        )

    def gifts(self, offset, limit):
        return self.page("accounts/" + MINTER + "/nfts", "nft_items", offset, limit)
