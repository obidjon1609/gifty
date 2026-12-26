"""Marketapp. No customer-supplied URLs, credentials, prices, wallet keys or Telegram codes."""

import math
import re
import time
from urllib.parse import urlsplit

import httpx

from .config import DAY


def require(ok, message="Amalni hozir bajarib bo‘lmaydi.", code=409):
    if not ok:
        raise Problem(message, code)


class Problem(Exception):
    def __init__(self, message, code=409, retry=0):
        super().__init__(message)
        self.code, self.retry = code, retry


ADDR = re.compile(r"(?:0:[a-fA-F0-9]{64}|[a-zA-Z0-9_-]{48})")


def addr(s):
    require(isinstance(s, str) and ADDR.fullmatch(s), "NFT manzili noto‘g‘ri.", 502)
    return s


def integer(value, *, zero=False):
    require(
        type(value) in (str, int) and re.fullmatch(r"[0-9]{1,19}", str(value)),
        "Sonli qiymat noto‘g‘ri.",
        502,
    )
    n = int(value)
    require(n > 0 or zero, "Musbat qiymat kerak.", 502)
    return n


def gift(raw, cfg, include_sellable=False):
    require(
        isinstance(raw, dict) and type(raw.get("is_sellable_during_rent")) is bool,
        "Ijara vaqtida sotish sharti noma’lum.",
        502,
    )
    if raw["is_sellable_during_rent"] and not include_sellable:
        return None
    from .categories import terms

    require(raw.get("category", "gifts") == "gifts", "Tur mos emas.", 502)
    lo, hi, nano = terms(raw, "gifts")
    hi = min(hi, cfg.max_nano // nano) if nano > 0 else 0
    if hi < lo or nano <= 0:
        return None
    discount = raw.get("discount_per_day", 0)
    require(
        type(discount) in (float, int)
        and 0 <= discount <= 100
        and math.isfinite(discount),
        "Chegirma maydoni noto‘g‘ri.",
        502,
    )
    name = raw["nft_name"].strip()
    title, _, num = name.partition("#")
    require(
        isinstance(raw.get("attributes", []), list)
        and len(raw.get("attributes", [])) <= 100,
        "Atributlar noto‘g‘ri.",
        502,
    )
    attrs = {
        str(a.get("trait_type", "")).strip().casefold(): str(a["value"]).strip()
        for a in (raw.get("attributes") or [])
        if a.get("value") is not None
    }
    model = attrs.get("model") or None
    backdrop = attrs.get("backdrop") or attrs.get("background") or None
    pattern = attrs.get("symbol") or attrs.get("pattern") or None
    title = title.strip()
    daily = (nano * cfg.rate + 999999999) // 1000000000
    slug = re.sub("[^a-z0-9]", "", title.lower())
    image = (
        f"https://nft.fragment.com/gift/{slug}-{num.strip()}.medium.jpg"
        if num.strip().isdigit() and slug
        else ""
    )
    from .ton import canonical

    require(
        title
        and title.isprintable()
        and len(title) <= 80
        and re.fullmatch(r"[0-9]{1,16}", num.strip())
        and all(
            len(value) <= 120 and value.isprintable()
            for value in (model, backdrop, pattern)
            if value
        ),
        "Taklif nomi noto‘g‘ri.",
        502,
    )
    return {
        "id": canonical(addr(raw["nft_address"])),
        "name": title.strip()[:80],
        "serial": num.strip()[:16],
        "model": model,
        "backdrop": backdrop,
        "pattern": pattern,
        "symbol": pattern,
        "attributes": raw.get("attributes", []),
        "gift_type": title,
        "source": "marketapp",
        "category": "gifts",
        "activation": True,
        "sellable": raw["is_sellable_during_rent"],
        "provider_discount": discount,
        "listed_at": raw.get("listed_at"),
        "owner": raw.get("owner"),
        "telegram_url": f"https://t.me/nft/{slug}-{num.strip()}" if image else None,
        "daily_uzs": (nano * cfg.uzs_rate + 999999999) // 1000000000,
        "daily_xtr": daily,
        "daily": daily,
        "min": lo,
        "max": hi,
        "art": None,
        "image": image,
        "nano": nano,
    }


class Market:
    def __init__(self, cfg, transport=None):
        self.cfg = cfg
        self.client = httpx.Client(
            base_url="https://api.marketapp.org/v1/rent/",
            headers={"Authorization": cfg.provider},
            timeout=14,
            transport=transport,
            follow_redirects=False,
        )

    def call(self, path, body=None, *, timeout=14, **params):
        # Deliberately exclude any number account or code management operation.
        allowed = (
            path
            in {
                "gifts/",
                "usernames/",
                "numbers/",
                "events/",
                "my-rented/",
                "tg/status/",
            }
            if body is None
            else path in {"tg/connect/", "tg/disconnect/"}
            or bool(
                re.fullmatch(r"(?:0:[0-9a-fA-F]{64}|[a-zA-Z0-9_-]{48})/pay/", path)
                or re.fullmatch(
                    r"tg/(?:0:[0-9a-fA-F]{64}|[a-zA-Z0-9_-]{48})/display/", path
                )
            )
        )
        require(allowed, "Provayder amali yopiq.", 403)
        try:
            r = self.client.request(
                "GET" if body is None else "POST",
                path,
                json=body,
                params=params,
                timeout=timeout,
            )
            if r.status_code in (429, 503):
                wait = r.headers.get("retry-after", "120")
                exc = Problem(
                    "Provayder band. Birozdan keyin qayta urinib ko‘ring.",
                    429,
                    max(1, int(wait)) if wait.isdigit() and len(wait) < 10 else 120,
                )
                exc.upstream = r.status_code
                exc.customer_limit = (
                    r.status_code == 429 and "for this customer" in r.text[:500].lower()
                )
                raise exc
            if r.status_code in (400, 404, 410, 422):
                reason = r.text[:500].lower()
                exc = Problem("Provayder so‘rovni rad etdi. Holatni yangilang.", 400)
                exc.upstream = r.status_code
                exc.expired = "session expired" in reason
                exc.limited = "display limit" in reason
                raise exc
            if not r.is_success:
                raise Problem("Provayderga ulanish imkoni yo‘q.", 502)
            res = r.json()
            require(isinstance(res, dict), "Provayder javobi noto‘g‘ri.", 502)
            return res
        except (httpx.HTTPError, ValueError):
            raise Problem(
                "Provayder javobi noma’lum. Holatni qayta tekshiring.", 502
            ) from None

    def events(self, cursor=None, limit=100, *, category="gifts"):
        from .categories import floor_days

        floor_days(category)
        require(type(limit) is int and 1 <= limit <= 100, "Limit 1–100.", 422)
        return self.call(
            "events/",
            category=category,
            limit=limit,
            **({"cursor": cursor} if cursor else {}),
        )

    def catalog(
        self,
        cursor="",
        *,
        limit=10,
        include_sellable=False,
        timeout=14,
        category="gifts",
        **filters,
    ):
        require(type(limit) is int and 1 <= limit <= 100, "Limit 1–100.", 422)
        require(type(include_sellable) is bool, "Sotish parametri xato.", 422)
        from .categories import floor_days, parse_preview

        floor_days(category)
        if category != "gifts":
            require(
                not any(
                    filters.get(k)
                    for k in (
                        "collection_address",
                        "model",
                        "symbol",
                        "backdrop",
                        "pattern",
                        "gift_type",
                    )
                ),
                "Filtr bu turga mos emas.",
                422,
            )
        require(
            not (category == "numbers" and include_sellable),
            "Raqamga sotish filtri tatbiq etilmaydi.",
            422,
        )
        filters.setdefault("sort_by", "recently_touch")
        require(
            filters["sort_by"]
            in (
                "recently_touch",
                "price_per_day",
                "min_price",
                "duration_asc",
                "duration_desc",
                "item_num_asc",
                "item_num_desc",
            ),
            "Saralash mos emas.",
            422,
        )
        page = self.call(
            category + "/",
            **{
                k: v
                for k, v in filters.items()
                if k in {"model", "symbol", "backdrop", "collection_address", "sort_by"}
                and v
            },
            limit=limit,
            timeout=timeout,
            **(
                {"include_sellable": "true" if include_sellable else "false"}
                if category != "numbers"
                else {}
            ),
            **({"cursor": cursor} if cursor else {}),
        )
        require(
            isinstance(page.get("items"), list)
            and "cursor" in page
            and len(page["items"]) <= limit
            and (
                page.get("cursor") is None
                or (
                    isinstance(page.get("cursor"), str)
                    and 0 < len(page["cursor"]) <= 2048
                    and page["cursor"] != cursor
                )
            ),
            "Marketapp sahifasi noto‘g‘ri.",
            502,
        )
        try:
            result = {}
            for raw in page["items"]:
                g = (
                    gift(raw, self.cfg, include_sellable)
                    if category == "gifts"
                    else parse_preview(raw, category, include_sellable)
                )
                if not g:
                    continue
                require(
                    g["id"] not in result or result[g["id"]] == g,
                    "Takliflar o‘zaro zid.",
                    502,
                )
                result[g["id"]] = g
            return list(result.values()), page.get("cursor")
        except (
            AttributeError,
            TypeError,
            KeyError,
            ValueError,
            OverflowError,
            Problem,
        ):
            raise Problem("Marketapp taklifini tekshirib bo‘lmadi.", 502) from None

    def rented(self, item):
        from .ton import canonical

        cur = None
        for _ in range(50):
            page = self.call(
                "my-rented/", limit=100, **({"cursor": cur} if cur else {})
            )
            require(
                isinstance(page.get("items"), list)
                and len(page["items"]) <= 100
                and "cursor" in page
                and (
                    page["cursor"] is None
                    or (
                        isinstance(page["cursor"], str)
                        and page["cursor"]
                        and page["cursor"] != cur
                    )
                ),
                "Ijara javobi noto‘g‘ri.",
                502,
            )
            for it in page["items"]:
                require(
                    isinstance(it, dict) and it.get("nft_address"),
                    "Manzil qaytmadi.",
                    502,
                )
                if canonical(it["nft_address"]) == canonical(item):
                    require(
                        it.get("category", "gifts") == "gifts"
                        and type(it.get("duration")) is int
                        and type(it.get("end_time")) is int
                        and integer(it.get("price_per_day"))
                        and type(it.get("is_sellable_during_rent")) is bool,
                        "Ijara maydonlari noto‘g‘ri.",
                        502,
                    )
                    return it
            if not page.get("cursor"):
                return None
            cur = page["cursor"]
        raise Problem("Provayderning ijara ro‘yxatini tekshirib bo‘lmadi.", 503)

    def transaction(self, item, days, nano, sellable=False, *, category):
        require(category == "gifts", "Bu tur uchun to‘lov yopiq.", 403)
        require(type(days) is int and 1 <= days <= 180, "Ijara muddati mos emas.", 422)
        require(
            not sellable or self.cfg.allow_sellable,
            "Erta tugashi mumkin bo‘lgan takliflar yopiq.",
            403,
        )
        require(0 < nano * days <= self.cfg.max_nano, "Ijara operator limitidan oshdi.")
        require(self.rented(item) is None, "Sovg‘a allaqachon ijarada.")
        tx = self.call(
            addr(item) + "/pay/",
            {
                "duration": days * DAY,
                "price_per_day": str(nano),
                "sale_during_rent": sellable,
            },
        ).get("transaction")
        require(
            isinstance(tx, dict)
            and type(tx.get("validUntil")) is int
            and isinstance(tx.get("messages"), list),
            "Tranzaksiya tasdiqlanmadi.",
            502,
        )
        now = int(time.time())
        require(
            now + 15 < tx["validUntil"] <= now + 3600,
            "Tranzaksiya muddati mos kelmadi.",
        )
        require(1 <= len(tx["messages"]) <= 4)
        total = 0
        for msg in tx["messages"]:
            require(
                isinstance(msg, dict) and "amount" in msg and "address" in msg,
                "Xabar noto‘g‘ri.",
                502,
            )
            addr(msg["address"])
            from .ton import canonical

            canonical(msg["address"])
            total += integer(msg["amount"])
            require(
                all(
                    msg.get(k) is None
                    or (isinstance(msg[k], str) and len(msg[k]) <= 100000)
                    for k in ("stateInit", "payload")
                ),
                "Tranzaksiya maydoni xato.",
                502,
            )
            require(set(msg) <= {"address", "amount", "payload", "stateInit"})
        require(
            total <= nano * days + self.cfg.overhead,
            "Tranzaksiya belgilangan chegaradan oshdi.",
        )
        return {
            "validUntil": tx["validUntil"],
            "messages": [
                {k: v for k, v in m.items() if v is not None} for m in tx["messages"]
            ],
            "network": "-239",
            "from": self.cfg.wallet,
        }

    def account(self, uid, op):
        require(
            type(uid) is int
            and 0 < uid < 2**53
            and op in ("status", "connect", "disconnect"),
            "Mijoz yoki amal noto‘g‘ri.",
            422,
        )
        ref = {"customer_id": f"{self.cfg.namespace}:{uid}"}
        require(
            re.fullmatch(r"[A-Za-z0-9_.:@-]{1,64}", ref["customer_id"]),
            "Mijoz identifikatori noto‘g‘ri.",
            422,
        )
        res = (
            self.call("tg/status/", **ref)
            if op == "status"
            else self.call("tg/" + op + "/", ref)
        )
        state = res.get("status")
        if op == "disconnect":
            require(state == "disconnected", "Bog‘lanishni uzish tasdiqlanmadi.", 502)
        if state in ("ready", "confirmed"):
            require(
                isinstance(res.get("telegram"), dict)
                and type(res["telegram"].get("id")) is int
                and res["telegram"].get("id") == uid,
                "Profil mos kelmadi. Ulanishni uzing va o‘z profilingizni tanlang.",
                403,
            )
        else:
            require(state in ("waiting", "consumed", "refresh", "disconnected"))
        link = res.get("link")
        require(
            state not in ("waiting", "refresh") or link,
            "Tasdiq havolasi qaytmadi.",
            502,
        )
        if link:
            require(
                isinstance(link, str) and link.startswith("https://t.me/"),
                "Tasdiq manzili noto‘g‘ri.",
                502,
            )
            url = urlsplit(link)
            require(
                url.scheme == "https"
                and url.netloc == "t.me"
                and (url.path == "/oauth" or url.path.startswith("/oauth/")),
                "Ulanish havolasi tekshiruvdan o‘tmadi.",
                502,
            )
        return {"status": state, "link": link}

    def display(self, uid, item, *, category):
        require(category == "gifts", "Faqat sovg‘a ko‘rsatiladi.", 403)
        require(type(uid) is int and 0 < uid < 2**53, "Mijoz noto‘g‘ri.", 403)
        r = self.call(
            "tg/" + addr(item) + "/display/",
            {"customer_id": f"{self.cfg.namespace}:{uid}"},
        )
        require(
            r.get("status") == "ok"
            and isinstance(r.get("slug"), str)
            and re.fullmatch(r"[A-Za-z0-9]+-[0-9]{1,16}", r["slug"])
            and r.get("displayed"),
            "Profilga joylash tasdiqlanmadi.",
            502,
        )
        return r["slug"]
