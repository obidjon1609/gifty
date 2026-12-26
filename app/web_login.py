"""Separate web origin with Telegram Login, verified independently of Mini App initData."""

import hashlib
import secrets

import jwt
from fastapi import Request, Response
from pydantic import BaseModel, ConfigDict, Field

from .provider import Problem, require
from .store import now

ISSUER = "https://oauth.telegram.org"
KEYS = jwt.PyJWKClient(ISSUER + "/.well-known/jwks.json", timeout=6)
COOKIE = "__Host-gifty"


def is_web(req, cfg):
    return bool(cfg.web_url) and req.headers.get(
        "host", ""
    ).lower() == cfg.web_url.removeprefix("https://")


def web_only(req, cfg):
    require(is_web(req, cfg), "Veb domeni mos kelmadi.", 403)
    if req.method != "GET":
        require(req.headers.get("origin") == cfg.web_url, "Manba mos kelmadi.", 403)


def fingerprint(key):
    return hashlib.sha256(key.encode()).hexdigest()


def issue(db, res, uid, ttl):
    key = secrets.token_urlsafe(32)
    with db.db() as c:
        c.execute("delete from browser where expires<=?", (now(),))
        c.execute(
            "insert into browser values(?,?,?)", (fingerprint(key), uid, now() + ttl)
        )
    res.set_cookie(COOKIE, key, max_age=ttl, httponly=True, secure=True, samesite="lax")


def identity(req, db):
    web_only(req, db.cfg)
    with db.db() as c:
        row = c.execute(
            "select uid from browser where key=? and expires>?",
            (fingerprint(req.cookies.get(COOKIE, "")), now()),
        ).fetchone()
    require(row and row[0], "Telegram orqali kiring.", 401)
    return row[0]


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id_token: str = Field(max_length=8192)


def routes(api, db):
    cfg = db.cfg

    @api.get("/v1/web/login")
    def init_login(request: Request, response: Response):
        web_only(request, cfg)
        try:
            identity(request, db)
            return {"ready": True}
        except Problem:
            pass
        nonce = secrets.token_urlsafe(32)
        # A short-lived challenge is bound to this browser and consumed once.
        response.set_cookie(
            COOKIE, nonce, max_age=300, secure=True, httponly=True, samesite="lax"
        )
        with db.db() as c:
            c.execute("delete from browser where expires<=?", (now(),))
            c.execute(
                "insert into browser values(?,0,?)", (fingerprint(nonce), now() + 300)
            )
        return {"ready": False, "nonce": fingerprint(nonce), "client_id": cfg.client_id}

    @api.post("/v1/web/login")
    def login(data: Login, request: Request, response: Response):
        web_only(request, cfg)
        mark = fingerprint(request.cookies.get(COOKIE, ""))
        with db.db() as c:
            require(
                c.execute(
                    "select 1 from browser where key=? and uid=0 and expires>?",
                    (mark, now()),
                ).fetchone(),
                "Qayta kiring.",
                401,
            )
        try:
            key = KEYS.get_signing_key_from_jwt(data.id_token).key
            claims = jwt.decode(
                data.id_token,
                key,
                algorithms=["RS256"],
                audience=cfg.client_id,
                issuer=ISSUER,
                options={"require": ["exp", "iat", "sub", "nonce", "id"]},
            )
        except (jwt.PyJWTError, ValueError, TypeError):
            raise Problem("Telegram login tasdiqlanmadi.", 401) from None
        uid = claims.get("id")
        require(
            claims["nonce"] == mark and type(uid) == int and 0 < uid < 2**53,
            "Profil tasdiqlanmadi.",
            401,
        )
        with db.db() as c:
            require(
                c.execute(
                    "delete from browser where key=? and uid=0 and expires>?",
                    (mark, now()),
                ).rowcount
                == 1,
                "Qayta kiring.",
                401,
            )
        issue(db, response, uid, 3600)
        return {"ready": True}

    @api.post("/v1/web/logout")
    def logout(request: Request, response: Response):
        web_only(request, cfg)
        with db.db() as c:
            c.execute(
                "delete from browser where key=?",
                (fingerprint(request.cookies.get(COOKIE, "")),),
            )
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax")
        return {"ready": False}
