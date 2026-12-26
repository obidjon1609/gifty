"""Synthetic mainnet-shaped evidence. No wallet, keys or external HTTP."""

import time

from app.provider import Problem

HASH = "a" * 64
RETURN = "e" * 64


def transfer(wallet, contract, amount, stamp=None, refund=False):
    t = stamp or int(time.time())
    src, dest = (contract, wallet) if refund else (wallet, contract)
    msg = {
        "msg_type": "int_msg",
        "source": {"address": src},
        "destination": {"address": dest},
        "value": amount,
        "hash": "b" * 64,
        "bounced": False,
    }
    common = {
        "utime": t,
        "success": True,
        "aborted": False,
        "block": "(0,1,1)",
        "total_fees": 900,
    }
    return {
        "emulated": False,
        "transaction": common
        | {
            "in_msg": {"msg_type": "ext_in_msg"},
            "account": {"address": src},
            "hash": RETURN if refund else HASH,
            "out_msgs": [msg],
        },
        "children": [
            {
                "transaction": common
                | {
                    "in_msg": msg,
                    "account": {"address": dest},
                    "hash": "c" * 64,
                    "out_msgs": [],
                }
            }
        ],
    }


class Reader:
    def __init__(self):
        self.rows = {}
        self.calls = []

    def call(self, path):
        self.calls.append(path)
        if path not in self.rows:
            raise Problem("Mock trace yo‘q.", 404)
        return self.rows[path]
