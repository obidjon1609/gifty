"""Offline plans and in-process contract probes. No network adapter or signing."""

import json
import time
from decimal import Decimal
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from . import categories, control
from .config import DAY
from .provider import Problem, require
from .ton import canonical

BASE = {"nft_address", "min_duration", "max_duration", "price_per_day"}
REGULAR = {"is_auto_relist", "discount_pd"}


class ListingDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["rent-out", "update-settings"]
    items: list[dict] = Field(min_length=1, max_length=30)


def decimal(value, lo, hi):
    require(type(value) in (int, float), "Son talab qilinadi.", 422)
    n = Decimal(str(value))
    require(
        n.is_finite() and Decimal(str(lo)) <= n <= Decimal(str(hi)),
        "Qiymat chegaradan tashqarida.",
        422,
    )
    return n


def draft(category, data, allow_sellable):
    """Validate owner-side GRAM values, distinct from pay/ nanogram strings."""
    minimum = categories.floor_days(category) * DAY
    number = category == "numbers"
    mandatory = BASE if number else BASE | REGULAR
    allowed = (
        mandatory
        | {"agent_address"}
        | (set() if number else {"sale_price", "sale_during_rent"})
    )
    rows = []
    addresses = set()
    for item in data.items:
        require(
            mandatory <= item.keys() <= allowed,
            "Turga mos e’lon maydonlari kerak.",
            422,
        )
        row = dict(item)
        address = canonical(item["nft_address"])
        require(address not in addresses, "Manzil takrorlangan.", 422)
        addresses.add(address)
        row["nft_address"] = address
        if row.get("agent_address") is not None:
            row["agent_address"] = canonical(row["agent_address"])
        lo, hi = item["min_duration"], item["max_duration"]
        require(
            type(lo) is int
            and type(hi) is int
            and minimum <= lo <= hi <= 180 * DAY
            and lo % DAY == 0
            and hi % DAY == 0,
            "Muddat soniyalarda, butun kun bo‘lishi kerak.",
            422,
        )
        daily = decimal(item["price_per_day"], 1 if number else 0.001, 1_000_000)
        require(
            daily * (lo // DAY) >= Decimal("0.01"),
            "Eng qisqa ijara kamida 0.01 GRAM.",
            422,
        )
        if not number:
            require(
                type(row["is_auto_relist"]) is bool
                and type(row.get("sale_during_rent", False)) is bool,
                "Sotuv yoki qayta e’lon belgisi noto‘g‘ri.",
                422,
            )
            pct = decimal(row["discount_pd"], 0, 50)
            require(pct * 10 == int(pct * 10), "Chegirma qadami 0.1%.", 422)
            sale = decimal(row.get("sale_price", 0), 0, 1_000_000_000)
            require(
                sale == 0 or sale > daily,
                "Sotish narxi bir kunlik narxdan yuqori bo‘lsin.",
                422,
            )
            if row.get("sale_during_rent"):
                require(allow_sellable, "Ijara davomida sotish yopiq.", 403)
                require(
                    sale > daily * (hi // DAY),
                    "Sotuv narxi maksimal muddat va komissiyani qoplashi kerak.",
                    422,
                )
        rows.append(row)
    return {
        "category": category,
        "method": "POST",
        "path": f"/v1/rent/{category}/{data.action}/",
        "body": {"items": rows},
        "preview_only": True,
        "submitted": False,
        "owner_verified": False,
        "requires_token_owner_wallet": True,
        "requires_fee_check": any(x.get("sale_during_rent") for x in rows),
        "note": "Faqat maydonlar tekshirildi. NFT turi, egasi va komissiya provayderda tasdiqlanmagan.",
    }


def verify_owner(plan, inventory, token_wallet, signer):
    """Internal check on trusted inventory evidence. No caller-provided proof over HTTP."""
    wallet = canonical(token_wallet)
    require(wallet == canonical(signer), "Token egasi hamyoni kerak.", 403)
    for row in plan["body"]["items"]:
        record = inventory.get(row["nft_address"])
        require(
            record
            and record.get("category") == plan["category"]
            and canonical(record.get("owner")) == wallet,
            "NFT turi yoki egasi mos emas.",
            403,
        )
        if record.get("active"):
            require(
                plan["path"].endswith("/update-settings/")
                and not row.get("sale_during_rent"),
                "Faol ijara paytida sotishni yoqib bo‘lmaydi.",
                409,
            )
    return wallet


def fragment_plan(db, operator, uid, oid, *, consent, token_wallet, signer, network):
    """Only for the isolated adapter test. Never accepts or stores a wallet session URL."""
    control.authorize(db.cfg, operator)
    require(
        consent is True and network == "-239" and type(uid) is int and uid > 0,
        "Rozilik va tarmoqni tekshiring.",
        403,
    )
    wallet = canonical(db.cfg.wallet)
    require(
        canonical(signer) == canonical(token_wallet) == wallet,
        "Token egasi hamyoni kerak.",
        403,
    )
    with db.db() as c:
        order = db.get(oid, uid, c)
        item = json.loads(order["gift"])
        kind = item.get("category", "gifts")
        require(kind in categories.FRAGMENT, "Fragment bu turga tegishli emas.", 403)
        # Marketapp supports usernames in principle. The local activation gate stays shut.
        categories.require_gift(item)
        require(
            order["status"] == "active"
            and order["end"] > time.time()
            and order["item"] == item["id"],
            "Faol ijara topilmadi.",
        )
        f = c.execute(
            "select * from funding where oid=? and tx is not null and early is null",
            (oid,),
        ).fetchone()
        require(f, "Ijara to‘lovi zanjirda tasdiqlanmagan.")
        request = json.loads(f["request"])
        require(
            canonical(request.get("from")) == wallet
            and request.get("network") == network,
            "Tasdiqlangan ijara hamyoni mos emas.",
            403,
        )
    return {
        "method": "POST",
        "path": "/v1/rent/" + canonical(item["id"]) + "/tonconnect/",
        "fields": ["tonconnect_url"],
        "requires_token_owner_transaction": True,
        "transaction_verified": False,
        "activation": False,
        "displayed": False,
        "status": "unverified",
    }


def _probe(transport, path, payload):
    # Not accessible over HTTP. Accept only the in-process HTTP mock implementation.
    require(type(transport) is httpx.MockTransport, "Faqat mahalliy sinov.", 403)
    try:
        with httpx.Client(
            transport=transport,
            base_url="https://mock.invalid",
            trust_env=False,
            follow_redirects=False,
        ) as client:
            response = client.post(path, json=payload)
            require(response.status_code == 200, "Sinov javobi olinmadi.", 502)
            body = response.json()
            require(isinstance(body, dict), "Noma’lum javob.", 502)
            return body
    except (httpx.HTTPError, ValueError):
        raise Problem("Sinov natijasi noaniq.", 502) from None


def simulate_owner(
    transport,
    category,
    listing,
    inventory,
    *,
    token_wallet,
    signer,
    allow_sellable=False,
):
    plan = draft(category, listing, allow_sellable)
    verify_owner(plan, inventory, token_wallet, signer)
    reply = _probe(transport, plan["path"], plan["body"])
    require(
        isinstance(reply.get("transaction"), dict), "Tranzaksiya maydoni yo‘q.", 502
    )
    # Receiving a transaction object does not sign, broadcast or verify it.
    return plan | {"mock_only": True, "transaction_verified": False}


def simulate_fragment(transport, db, operator, uid, oid, **claims):
    plan = fragment_plan(db, operator, uid, oid, **claims)
    # Deliberately never accepts the customer's wallet URL or credentials.
    _probe(transport, plan["path"], {"tonconnect_url": "tc://mock.invalid"})
    # The published schema gives no typed transaction receipt. Discard even an
    # apparent success and keep the independent owner transaction unverified.
    return plan | {"mock_only": True}
