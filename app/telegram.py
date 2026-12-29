import hashlib
import hmac
import json
import re
import time
from urllib.parse import parse_qsl

import httpx

from .provider import Problem

LAUNCH_TTL = 300
CLOCK_SKEW = 30


def unique_fields(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate field")
    return values


def validate_launch(data, token):
    """Return only verified claims and a canonical replay marker. Never persist raw data."""
    try:
        if (
            not token
            or not data
            or len(data) > 8192
            or not data.isascii()
            or re.search(r"%(?![A-Fa-f0-9]{2})", data)
        ):
            raise ValueError
        fields = unique_fields(
            parse_qsl(
                data,
                keep_blank_values=True,
                strict_parsing=True,
                max_num_fields=32,
                errors="strict",
            )
        )
        signature = fields.pop("hash")
        if not re.fullmatch("[0-9a-f]{64}", signature) or any(
            not re.fullmatch("[a-zA-Z0-9_]+", k) or any(ch in v for ch in "\r\n\x00")
            for k, v in fields.items()
        ):
            raise ValueError
        check = "\n".join(k + "=" + v for k, v in sorted(fields.items()))
        secret = hmac.digest(b"WebAppData", token.encode(), "sha256")
        if not hmac.compare_digest(
            hmac.digest(secret, check.encode(), "sha256").hex(), signature
        ):
            raise ValueError
        if not re.fullmatch("[0-9]{1,12}", fields["auth_date"]):
            raise ValueError
        stamp = int(fields["auth_date"])
        if not -CLOCK_SKEW <= int(time.time()) - stamp < LAUNCH_TTL:
            raise ValueError
        user = json.loads(fields["user"], object_pairs_hook=unique_fields)
        uid = user["id"]
        if (
            type(uid) is not int
            or not 0 < uid < 2**53
            or user.get("is_bot", False) is not False
        ):
            raise ValueError
        return uid, stamp, hashlib.sha256(signature.encode()).hexdigest()
    except (
        TypeError,
        KeyError,
        ValueError,
        UnicodeError,
        RecursionError,
        AttributeError,
    ):
        raise Problem("Mini App’ni Telegram botidan qayta oching.", 401) from None


def verify(data, token):
    return validate_launch(data, token)[0]


class Unsupported(Problem):
    """An explicit Bot API rejection. Never retry a timeout as a new message."""


class EmojiUnsupported(Unsupported):
    """Rejected custom emoji. Rich messages can still be supported."""


class Telegram:
    def __init__(self, cfg, transport=None):
        self.cfg = cfg
        self.http = httpx.Client(
            base_url="https://api.telegram.org/bot"
            + cfg.token
            + ("/test/" if cfg.telegram_test else "/"),
            transport=transport,
            timeout=38,
        )

    def call(self, method, *, deadline_timeout=None, **body):
        try:
            res = self.http.post(
                method,
                json=body,
                timeout=deadline_timeout or (38 if method == "getUpdates" else 8),
            ).json()
            if isinstance(res, dict) and res.get("ok") is True and "result" in res:
                return res["result"]
            if (
                isinstance(res, dict)
                and res.get("error_code") in (400, 404)
                and method in ("sendRichMessage", "sendMessage")
            ):
                if "emoji" in str(res.get("description", "")).casefold():
                    raise EmojiUnsupported("Custom emoji rad etildi.", 400)
                raise Unsupported("Bu xabar shakli qabul qilinmadi.", 400)
            if isinstance(res, dict) and res.get("error_code") == 429:
                raise Problem(
                    "Telegram limiti.",
                    429,
                    (res.get("parameters") or {}).get("retry_after", 5),
                )
            reason = res.get("error_code") if isinstance(res, dict) else None
        except (httpx.HTTPError, ValueError) as exc:
            # Only the class name: the message can contain the URL with the token.
            reason = type(exc).__name__
        # 401 or 404 means Telegram does not recognise BOT_TOKEN.
        print(f"GIFTY_TELEGRAM | {method} | xato={reason}", flush=True)
        raise Problem("Telegram javobi tasdiqlanmadi.", 502)

    def invoice(self, r):
        return self.call(
            "createInvoiceLink",
            title="Gifty · sovg‘a ijarasi",
            description=f"{json.loads(r['gift'])['name']} · {r['days']} kun. Operator tasdiqlaydi.",
            payload=r["id"],
            currency="XTR",
            provider_token="",
            prices=[{"label": "Ijara", "amount": r["total"]}],
        )

    def send(self, uid, text):
        args = {}
        if self.cfg.url:
            args["reply_markup"] = {
                "inline_keyboard": [
                    [{"text": "Gifty’ni ochish", "web_app": {"url": self.cfg.url}}]
                ]
            }
        try:
            return self.call("sendMessage", chat_id=uid, text=text, **args)
        except Unsupported:
            if not args:
                raise
            return self.call(
                "sendMessage", chat_id=uid, text=text + "\n/orders · /help"
            )
