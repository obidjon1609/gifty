"""Marketapp rent types. Only a positive gift listing can enter the sales pipeline."""

import hashlib
import json
import math
import re
import time
from typing import Literal

from .config import DAY
from .provider import integer, require
from .ton import canonical

Category = Literal["gifts", "usernames", "numbers"]
CATEGORIES = ("gifts", "usernames", "numbers")
PREVIEW = ("usernames", "numbers")
FRAGMENT = ("gifts", "usernames")
NOTICE = 3 * DAY
MAX_DAYS = 180
CLOSED = "Faqat ko‘rish mumkin. To‘lov va faollashtirish yopiq."
NUMBER_WARNING = "Raqam ijarasi tugaganda foydalanish huquqi tugaydi. Akkauntga kirish yo‘qolishi mumkin. Kod so‘ramaymiz."
SALE_WARNING = "Sotilsa ijara erta tugaydi. Ijarachi to‘lagan GRAM to‘liq qaytishi kerak. Mijoz to‘lovi alohida tekshiriladi."


def floor_days(category):
    require(category in CATEGORIES, "Ijara turi noto‘g‘ri.", 422)
    return 34 if category == "numbers" else 1


def is_gift(g):
    # v5.1 paid orders predate category. Only recognisable historical gifts
    # may use that migration path. No default for an unknown type.
    return bool(
        isinstance(g, dict)
        and g.get("source") == "marketapp"
        and g.get("category", "gifts") == "gifts"
        and g.get("gift_type")
        and re.fullmatch(r"[0-9]{1,16}", str(g.get("serial", "")))
        and g.get("activation", True) is True
    )


def require_gift(g):
    require(is_gift(g), CLOSED, 403)


def terms(raw, category):
    minimum = integer(raw["min_duration"], zero=True)
    maximum = integer(raw["max_duration"])
    price = integer(raw["price_per_day"])
    lo = max(floor_days(category), (minimum + DAY - 1) // DAY)
    hi = min(MAX_DAYS, maximum // DAY)
    require(minimum <= maximum, "Ijara oralig‘i xato.", 502)
    return lo, hi, price


def parse_preview(raw, category, include_sellable):
    require(category in PREVIEW and isinstance(raw, dict), "Tur mos emas.", 502)
    require(raw.get("category", category) == category, "Aralash katalog.", 502)
    sell = raw.get("is_sellable_during_rent", False)
    require(
        type(sell) is bool and not (category == "numbers" and sell),
        "Sotish sharti mos emas.",
        502,
    )
    if sell and not include_sellable:
        return None
    lo, hi, price = terms(raw, category)
    if hi < lo:
        return None
    name = raw["nft_name"].strip()
    if category == "numbers":
        # Never copy raw phone, arbitrary attributes or extra provider fields.
        require(
            re.fullmatch(r"\+?[0-9][0-9 ()-]{5,31}", name),
            "Raqam formati noma’lum.",
            502,
        )
        digits = re.sub(r"[^0-9]", "", name)
        require(7 <= len(digits) <= 15, "Raqam formati noma’lum.", 502)
        label = "••• ••• " + digits[-3:]
    else:
        require(
            re.fullmatch(r"@?[A-Za-z0-9_]{1,64}", name),
            "Username formati noma’lum.",
            502,
        )
        label = "@" + name.lstrip("@")
    discount = raw.get("discount_per_day", 0)
    require(
        type(discount) in (float, int)
        and math.isfinite(discount)
        and 0 <= discount <= 100
        and (category != "numbers" or discount == 0),
        "Chegirma qiymati mos emas.",
        502,
    )
    listed = raw.get("listed_at")
    require(listed is None or type(listed) is int, "E’lon vaqti noma’lum.", 502)
    return {
        "id": canonical(raw["nft_address"]),
        "category": category,
        "name": label,
        "min": lo,
        "max": hi,
        "nano": price,
        "source": "marketapp",
        "activation": False,
        "sellable": sell,
        "provider_discount": discount,
        "listed_at": listed,
        "owner": canonical(raw["owner"]) if raw.get("owner") else None,
    }


def fingerprint(g):
    return hashlib.sha256(
        json.dumps(g, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def policy(category):
    return {
        "category": category,
        "activation": category == "gifts",
        "fragment_type_supported": category in FRAGMENT,
        "fragment_enabled": False,
        "telegram_display": category == "gifts",
        "early_sale_supported": category != "numbers",
        "min_days": floor_days(category),
        "max_days": MAX_DAYS,
        "warning": NUMBER_WARNING if category == "numbers" else SALE_WARNING,
    }


def timeline(category, end, *, at=None, cancelled=0, sellable=False):
    """A lifecycle projection, never a payment receipt or an activation."""
    floor_days(category)
    require(
        type(end) is int
        and end > 0
        and type(cancelled) is int
        and cancelled >= 0
        and type(sellable) is bool
        and not (category == "numbers" and sellable),
        "Muddat mos emas.",
        422,
    )
    t = int(time.time()) if at is None else at
    early = 0 < cancelled <= t and cancelled < end
    phase = "ended_early" if early else "expired" if t >= end else "in_term"
    return {
        "phase": phase,
        "end": end,
        "notice_at": end - NOTICE if category == "numbers" else None,
        "notice_due": category == "numbers"
        and phase == "in_term"
        and t >= end - NOTICE,
        "review": early,
        "check_gram_return": early and sellable,
        "automatic_refund": False,
    }
