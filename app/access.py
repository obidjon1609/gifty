"""Authentication for the Mini App. No identity or role comes from client hints."""

import hashlib
import hmac
import re
import secrets
import time

from fastapi import Request

from .provider import require
from .telegram import LAUNCH_TTL, validate_launch

SCHEMA = """
create table if not exists mini_launch(mark text primary key,expires integer not null);
create table if not exists mini_session(
 mark text primary key,uid integer not null,operator integer not null,expires integer not null);
create table if not exists request_once(
 uid integer not null,nonce text not null,expires integer not null,primary key(uid,nonce));
create index if not exists request_expiry on request_once(expires);
create table if not exists telegram_updates(
 update_id integer primary key,mark text not null,started integer not null,done integer not null);
"""
INIT = "x-telegram-init-data"
AUTH = "authorization"
SESSION_SECONDS = 3600
ADMIN_SECONDS = 900
EXCHANGE = "/v1/auth/telegram"
DENIED = "Mini App’ni botdan qayta oching."
IDENTITY_FIELDS = {
    "uid",
    "user_id",
    "userid",
    "telegram_id",
    "customer_id",
    "owner_id",
    "admin_id",
    "is_admin",
    "admin",
    "role",
    "initdata",
    "init_data",
    "access_token",
    "token",
}
HINTS = (
    "x-user-id",
    "x-telegram-user-id",
    "x-admin-id",
    "x-role",
    "x-admin",
    "x-debug-user",
    "x-dev-user",
    "x-auth-bypass",
    "x-customer-id",
    "x-forwarded-user",
)


def boundary(req, cfg):
    """Check routing and header ambiguity before parsing an application body."""
    from . import web_login

    headers = req.headers
    host = headers.get("host", "").lower()
    for name in (
        "host",
        "origin",
        INIT,
        AUTH,
        "x-request-id",
        "x-demo-id",
        "idempotency-key",
        "cookie",
        "content-type",
        "x-telegram-bot-api-secret-token",
    ):
        require(len(headers.getlist(name)) <= 1, "Takrorlangan sarlavha.", 400)
    if cfg.mode == "demo":
        require(
            req.client
            and req.client.host in {"127.0.0.1", "::1"}
            and re.fullmatch(r"(127\.0\.0\.1|localhost|\[::1\])(:[0-9]{1,5})?", host)
            and not any(
                k in headers
                for k in (
                    "forwarded",
                    "x-forwarded-for",
                    "x-real-ip",
                    "x-forwarded-host",
                    "x-forwarded-proto",
                )
            )
            and headers.get("origin") in (None, "http://" + host, "https://" + host)
            and headers.get("sec-fetch-site") != "cross-site",
            "Faqat mahalliy demo.",
            403,
        )
        return
    if req.url.path == "/health":
        return
    require(
        req.scope.get("scheme") == "https"
        and "https://" + host in (cfg.url, cfg.web_url),
        "HTTPS yoki domen mos emas.",
        403,
    )
    require(
        "x-demo-id" not in headers and not any(k in headers for k in HINTS), DENIED, 401
    )
    if not req.url.path.startswith("/v1/"):
        return
    require(
        not any(k.lower() in IDENTITY_FIELDS for k in req.query_params),
        "Mijoz va vakolatni server aniqlaydi.",
        400,
    )
    require(
        headers.get("origin") in (None, "https://" + host)
        and headers.get("sec-fetch-site") != "cross-site",
        "Manba mos emas.",
        403,
    )
    if (
        req.url.path.startswith(
            (
                "/v1/orders",
                "/v1/quote",
                "/v1/profile",
                "/v1/gifts",
                "/v1/rent/",
                "/v1/rent",
                "/v1/operator/",
            )
        )
        and req.url.path != "/v1/operator/feed"
    ):
        require("category" not in req.query_params, "Tur yo‘l orqali tanlanadi.", 422)
    if req.url.path.startswith("/v1/web/"):
        require(AUTH not in headers, "Kanal aralashgan.", 403)
    if req.url.path == EXCHANGE:
        require(
            not web_login.is_web(req, cfg)
            and AUTH not in headers
            and web_login.COOKIE not in req.cookies
            and not req.query_params,
            "Kirish kanali mos emas.",
            403,
        )
    else:
        require(INIT not in headers, DENIED, 401)


def marker(cfg, token):
    return hmac.digest(
        cfg.token.encode(), ("mini-session:" + cfg.url + ":" + token).encode(), "sha256"
    ).hex()


def exchange(db, data):
    uid, stamp, mark = validate_launch(data, db.cfg.token)
    operator = uid == db.cfg.admin
    token = secrets.token_urlsafe(32)
    with db.db() as c:
        t = int(time.time())
        require(t < stamp + LAUNCH_TTL, DENIED, 401)
        c.execute("delete from mini_launch where expires<=?", (t,))
        c.execute("delete from mini_session where expires<=?", (t,))
        require(
            c.execute(
                "insert or ignore into mini_launch values(?,?)",
                (mark, stamp + LAUNCH_TTL),
            ).rowcount
            == 1,
            "Kirish ma’lumoti ishlatilgan. Botdan qayta oching.",
            409,
        )
        expiry = t + (ADMIN_SECONDS if operator else SESSION_SECONDS)
        c.execute(
            "insert into mini_session values(?,?,?,?)",
            (marker(db.cfg, token), uid, operator, expiry),
        )
    return {"access_token": token, "token_type": "Bearer", "expires": expiry}


def customer(req: Request, db):
    from . import web_login

    if db.cfg.mode == "demo":
        raw = req.headers.get("x-demo-id", "1")
        require(
            re.fullmatch("[1-9][0-9]{0,15}", raw) and int(raw) < 2**53,
            "Demo ID xato.",
            422,
        )
        return int(raw)
    web = web_login.is_web(req, db.cfg)
    if web:
        uid = web_login.identity(req, db)
        require(AUTH not in req.headers, "Kanal aralashgan.", 403)
        key = web_login.fingerprint(req.cookies.get(web_login.COOKIE, ""))
    else:
        match = re.fullmatch(r"Bearer ([a-zA-Z0-9_-]{43})", req.headers.get(AUTH, ""))
        require(match and web_login.COOKIE not in req.cookies, DENIED, 401)
        key = marker(db.cfg, match[1])
    with db.db() as c:
        t = int(time.time())
        if web:
            session = c.execute(
                "select uid,expires from browser where key=? and uid=? and expires>?",
                (key, uid, t),
            ).fetchone()
        else:
            session = c.execute(
                "select uid,expires,operator from mini_session where mark=? and expires>?",
                (key, t),
            ).fetchone()
        require(session and 0 < session["uid"] < 2**53, DENIED, 401)
        uid = session["uid"]
        if not web:
            require(session["operator"] == int(uid == db.cfg.admin), DENIED, 401)
            req.state.mini_key = key
        if req.method not in ("GET", "HEAD"):
            nonce = req.headers.get("x-request-id", "")
            require(
                re.fullmatch("[A-Za-z0-9_-]{16,80}", nonce),
                "Yangi X-Request-ID talab qilinadi.",
                400,
            )
            c.execute("delete from request_once where expires<=?", (t,))
            require(
                c.execute(
                    "insert or ignore into request_once values(?,?,?)",
                    (
                        uid,
                        hashlib.sha256(nonce.encode()).hexdigest(),
                        t + SESSION_SECONDS,
                    ),
                ).rowcount
                == 1,
                "Bu so‘rov qayta yuborildi.",
                409,
            )
    return uid


def logout(req, db, uid):
    key = getattr(req.state, "mini_key", None)
    require(key, "Mini App sessiyasi kerak.", 403)
    with db.db() as c:
        c.execute("delete from mini_session where mark=? and uid=?", (key, uid))
    return {"ok": True}
