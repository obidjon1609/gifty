"""Check public transaction evidence independently of the wallet UI.
No keys, no transaction broadcast, no conversion of GRAM to Stars.
"""

import base64
import json
import re

from .provider import Problem, require
from .store import now
from .ton import canonical


def verified_nodes(trace, txid):
    todo = [trace]
    result = []
    seen = set()
    while todo:
        node = todo.pop()
        require(
            isinstance(node, dict) and node.get("emulated", False) is False,
            "Emulyatsiya dalil emas.",
        )
        tx = node.get("transaction")
        require(
            isinstance(tx, dict)
            and tx.get("success") is True
            and tx.get("aborted") is False
            and tx.get("block")
            and type(tx.get("utime")) is int
            and tx["utime"] <= now() + 30
            and isinstance(tx.get("out_msgs"), list)
            and re.fullmatch("[0-9a-fA-F]{64}", str(tx.get("hash", ""))),
            "Tranzaksiya tasdiqlanmadi.",
        )
        require(
            tx["hash"] not in seen and len(seen) < 256,
            "Trace takroriy yoki juda katta.",
        )
        seen.add(tx["hash"])
        require(
            result or tx["hash"].lower() == txid, "Tranzaksiya identifikatori mos emas."
        )
        require(not (tx.get("in_msg") or {}).get("bounced"), "Qaytgan xabar.")
        children = node.get("children", [])
        require(isinstance(children, list), "Trace formati xato.", 502)
        delivery = {
            c["transaction"]["in_msg"]["hash"]: c["transaction"] for c in children
        }
        internal = [m["hash"] for m in tx["out_msgs"] if m["msg_type"] == "int_msg"]
        require(
            len(children) == len(delivery) == len(internal)
            and set(delivery) == set(internal),
            "Xabar va yetkazilish yozuvlari mos emas.",
        )
        for msg in tx["out_msgs"]:
            require(
                not msg.get("bounced")
                and msg.get("msg_type") in ("int_msg", "ext_out_msg"),
                "Xabar qaytdi yoki turi mos emas.",
            )
            if msg["msg_type"] == "int_msg":
                dest = delivery.get(msg["hash"])
                require(
                    dest
                    and canonical(dest["account"]["address"])
                    == canonical(msg["destination"]["address"])
                    and dest["in_msg"]["msg_type"] == "int_msg"
                    and canonical(dest["in_msg"]["destination"]["address"])
                    == canonical(msg["destination"]["address"])
                    and dest["in_msg"]["value"] == msg["value"]
                    and canonical(dest["in_msg"]["source"]["address"])
                    == canonical(tx["account"]["address"]),
                    "Yetkazilish hali tasdiqlanmadi.",
                )
        todo.extend(children)
        result.append(tx)
    return result


def same_cell(encoded, actual):
    if not encoded:
        # Missing body or a standard serialized empty cell only.
        return not actual or str(actual).lower() in (
            "b5ee9c72010101010002000000",
            "b5ee9c724101010100020000004cacb9cd",
        )
    return bool(actual) and base64.b64decode(encoded, validate=True) == bytes.fromhex(
        actual
    )


def compare_request(tx, request, r, wallet):
    require(
        canonical(tx["account"]["address"]) == wallet == canonical(request["from"])
        and tx["in_msg"]["msg_type"] == "ext_in_msg"
        and r["sign_time"] - 30 <= tx["utime"] <= request["validUntil"] + 30,
        "Hamyon yoki imzo vaqti mos emas.",
    )
    actual = [m for m in tx["out_msgs"] if m["msg_type"] == "int_msg"]
    require(len(actual) == len(request["messages"]), "Xabarlar soni mos emas.")
    for m, plan in zip(actual, request["messages"], strict=True):
        require(
            canonical(m["source"]["address"]) == wallet
            and canonical(m["destination"]["address"]) == canonical(plan["address"])
            and type(m["value"]) is int
            and m["value"] == int(plan["amount"])
            and same_cell(plan.get("payload"), m.get("raw_body"))
            and same_cell(plan.get("stateInit"), (m.get("init") or {}).get("boc")),
            "Pul, manzil yoki tranzaksiya mazmuni mos emas.",
        )
    require(
        type(tx["total_fees"]) is int and tx["total_fees"] >= 0, "Komissiya qaytmadi."
    )
    return sum(m["value"] for m in actual)


def record(db, reader, oid, txid, kind):
    txid = txid.lower()
    with db.db() as c:
        r = db.get(oid, c=c)
        f = c.execute("select * from funding where oid=?", (oid,)).fetchone()
        require(f and kind in ("payment", "return"), "Tranzaksiya so‘rovi topilmadi.")
        key = "tx" if kind == "payment" else "returned_tx"
        if f[key] == txid:
            return {"recorded": True, "duplicate": True}
        require(not f[key], "Bu bosqich avval qayd etilgan.")
        if kind == "payment":
            require(r["status"] in ("signing", "review"), "Imzo bosqichi yopiq.")
        else:
            require(
                f["early"] and f["tx"] and json.loads(r["gift"]).get("sellable"),
                "Erta tugash va to‘lov dalili kerak.",
            )
    trace = reader.call("traces/" + txid)
    request = json.loads(f["request"])
    wallet = canonical(db.cfg.wallet)
    try:
        nodes = verified_nodes(trace, txid)
        root = nodes[0]
        if kind == "payment":
            sent = compare_request(root, request, r, wallet)
        else:
            # Only the directly funded contract can settle automatically. A different
            # route, multiple transfers or a provider discount needs operator review.
            g = json.loads(r["gift"])
            require(
                len(request["messages"]) == 1 and not g.get("provider_discount"),
                "Qaytuvni qo‘lda tekshiring.",
            )
            contract = canonical(request["messages"][0]["address"])
            matches = [
                t
                for t in nodes
                if canonical(t["account"]["address"]) == wallet
                and t["in_msg"]["msg_type"] == "int_msg"
                and canonical(t["in_msg"]["source"]["address"]) == contract
                and canonical(t["in_msg"]["destination"]["address"]) == wallet
                and f["early"] - 30 <= t["utime"] <= f["early"] + 86400
            ]
            require(len(matches) == 1, "Yagona kirim topilmadi.")
            incoming = matches[0]["in_msg"]["value"]
            require(
                type(incoming) is int
                and incoming == g["nano"] * r["days"]
                and incoming <= f["sent"],
                "Qaytgan GRAM to‘liq mos emas.",
            )
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError):
        raise Problem("Trace tarkibi to‘liq emas.", 502) from None
    with db.db() as c:
        require(
            not c.execute(
                "select 1 from funding where tx=? or returned_tx=?", (txid, txid)
            ).fetchone(),
            "Tranzaksiya avval ishlatilgan.",
        )
        if kind == "payment":
            require(db.get(oid, c=c)["status"] in ("signing", "review"))
            changed = c.execute(
                "update funding set tx=?,sent=?,fees=?,chain_time=? where oid=? and tx is null",
                (txid, sent, root["total_fees"], root["utime"], oid),
            ).rowcount
        else:
            changed = c.execute(
                "update funding set returned_tx=?,returned=?,returned_at=? where oid=? and returned_tx is null",
                (txid, incoming, matches[0]["utime"], oid),
            ).rowcount
        require(changed == 1)
    return {"recorded": True, "duplicate": False}


def statement(db, oid):
    with db.db() as c:
        r = db.get(oid, c=c)
        f = c.execute("select * from funding where oid=?", (oid,)).fetchone()
        f = dict(f) if f else {}
        gift = json.loads(r["gift"])
        received = r["total"] if r["charge"] else 0
        refunded = received if r["status"] == "refunded" else 0
        extra = c.execute(
            """select count(*),coalesce(sum(e.amount),0) from exceptions e left join refund_extra r on e.charge=r.charge
            where e.oid=? and e.currency=? and coalesce(r.status,'')!='refunded'""",
            (oid, r["currency"]),
        ).fetchone()
        extras = c.execute(
            """select coalesce(sum(e.amount),0),coalesce(sum(case when r.status='refunded' then e.amount else 0 end),0)
             from exceptions e left join refund_extra r on e.charge=r.charge where e.oid=? and e.currency=?""",
            (oid, r["currency"]),
        ).fetchone()
        return {
            "order": oid,
            "status": r["status"],
            "customer": {
                "currency": r["currency"],
                "received": received,
                "refunded": refunded,
                "net": received - refunded,
                "needs_review": bool(extra[0])
                or r["status"] in ("refunding", "review"),
                "all_receipts": received + extras[0],
                "all_returns": refunded + extras[1],
                "all_net": received - refunded + extras[0] - extras[1],
                "unresolved_receipts": extra[0],
                "unresolved_amount": extra[1],
            },
            "operator": {
                "unit": "nanogram",
                "planned": sum(
                    int(m["amount"]) for m in json.loads(f["request"])["messages"]
                )
                if f
                else None,
                "tx": f.get("tx"),
                "sent": f.get("sent"),
                "wallet_fees": f.get("fees"),
                "early_cancel_at": f.get("early"),
                "return_tx": f.get("returned_tx"),
                "returned": f.get("returned"),
                "expected_return": gift.get("nano", 0) * r["days"]
                if f.get("early")
                and gift.get("sellable")
                and not gift.get("provider_discount")
                else None,
                "return_state": "verified"
                if f.get("returned_tx")
                else "investigate"
                if f.get("early")
                else "none",
                "observed_outflow": f["sent"] + f["fees"] - (f.get("returned") or 0)
                if f.get("tx")
                else None,
            },
        }
