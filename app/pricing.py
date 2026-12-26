"""One non-stacking discount on the full rental, in whole UZS or Stars."""

from .provider import require

TIERS = ((51, 25), (26, 20), (16, 15))
METHODS = {"stars": "XTR", "payme": "UZS", "click": "UZS"}


def quote(g, days, currency, cfg):
    require(currency in ("UZS", "XTR"), "Valyuta noto‘g‘ri.", 422)
    require(
        type(days) is int and g["min"] <= days <= g["max"], "Muddat mos kelmadi.", 422
    )
    pct = next((p for start, p in TIERS if days >= start), 0)
    daily = g["daily_uzs"] if currency == "UZS" else g["daily_xtr"]
    require(daily > 0, "Valyuta kursi sozlanmagan.", 503)
    fee = 0 if cfg.mode == "demo" else (cfg.fee_uzs if currency == "UZS" else cfg.fee)
    base = daily * days
    net = (base * (100 - pct) + 50) // 100
    total = net + fee
    require(
        0 < total <= (100000 if currency == "XTR" else 1000000000),
        "To‘lov limitidan oshdi.",
        422,
    )
    return {
        "currency": currency,
        "days": days,
        "daily": daily,
        "subtotal": base,
        "discount_percent": pct,
        "discount": base - net,
        "fee": fee,
        "total": total,
    }
