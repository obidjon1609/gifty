"""Server-side operator controls. No API keys or deployment flags are writable here."""

import json
import time
from dataclasses import replace

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .provider import require
from .ton import canonical


class Controls(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    rate: int = Field(ge=1, le=1000000)
    uzs_rate: int = Field(ge=1, le=1000000000)
    fee: int = Field(ge=0, le=10000)
    fee_uzs: int = Field(ge=0, le=100000000)
    max_days: int = Field(default=180, ge=1, le=180)
    maintenance: bool = False
    paused: bool = False
    rich: bool = True
    emoji_id: str = Field(
        default="5368324170671202286", pattern=r"^([1-9][0-9]{4,19})?$"
    )
    welcome: str = Field(
        default="Telegram sovg‘alarini toping va ijara takliflarini tekshiring.",
        min_length=1,
        max_length=280,
    )
    banner: str = Field(default="", max_length=180)
    maintenance_text: str = Field(
        default="Texnik ishlar davom etmoqda. Yangi buyurtmalar vaqtincha yopiq.",
        min_length=1,
        max_length=180,
    )
    help_text: str = Field(
        default="Yordam uchun buyurtma raqamini yuboring. Tasdiqlash kodini bermang.",
        min_length=1,
        max_length=300,
    )

    @field_validator("welcome", "banner", "maintenance_text", "help_text")
    @classmethod
    def check_text(cls, v):
        if any(ord(c) < 32 for c in v) or v.strip() != v:
            raise ValueError("Bir qator matn kiriting.")
        return v


class Save(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int = Field(ge=0)
    settings: Controls

    @field_validator("settings")
    @classmethod
    def full_state(cls, value):
        if set(Controls.model_fields) != value.model_fields_set:
            raise ValueError("Sozlamalarning to‘liq nusxasini yuboring.")
        return value


class Listing(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int = Field(ge=0)
    item: str = Field(max_length=70)
    hidden: bool
    daily_xtr: int | None = Field(default=None, ge=1, le=100000)
    daily_uzs: int | None = Field(default=None, ge=1, le=1000000000)


def authorize(cfg, uid):
    require(
        cfg.mode == "live" and uid == cfg.admin and type(uid) is int and uid > 0,
        "Faqat operator uchun.",
        403,
    )


def defaults(cfg):
    return Controls(
        rate=cfg.rate or 1, uzs_rate=cfg.uzs_rate or 1, fee=cfg.fee, fee_uzs=cfg.fee_uzs
    )


def settings(c, cfg):
    row = c.execute("select body from controls where id=1").fetchone()
    if not row:
        return defaults(cfg)
    data = json.loads(row[0])
    # A 5.1 operator could set a higher ceiling. Preserve all other controls.
    old = data.get("max_days")
    if type(old) is int and 180 < old <= 365:
        data["max_days"] = 180
    return Controls.model_validate(data)


def version(c):
    return c.execute("select coalesce(max(rev),0) from history").fetchone()[0]


def tariff(cfg, policy):
    return replace(
        cfg,
        rate=policy.rate,
        uzs_rate=policy.uzs_rate,
        fee=policy.fee,
        fee_uzs=policy.fee_uzs,
    )


def allowed(c, cfg, uid, item=None):
    if cfg.mode == "demo":
        return True
    p = settings(c, cfg)
    return (
        cfg.can_buy(uid)
        and not p.maintenance
        and not p.paused
        and not (
            item
            and c.execute(
                "select 1 from listing where item=? and hidden=1", (item,)
            ).fetchone()
        )
    )


def apply_price(c, cfg, g, p=None):
    if cfg.mode == "demo":
        require(g.get("source") == "sample", "Sinov manbasi mos emas.")
        return g
    require(
        g.get("source") == "marketapp" and g.get("nano", 0) > 0,
        "Marketapp taklifi kerak.",
    )
    p = p or settings(c, cfg)
    row = c.execute("select * from listing where item=?", (g["id"],)).fetchone()
    if row and row["hidden"]:
        return None
    hi = min(g["max"], p.max_days)
    if hi < g["min"]:
        return None
    xtr = (row and row["daily_xtr"]) or (g["nano"] * p.rate + 999999999) // 1000000000
    uzs = (row and row["daily_uzs"]) or (
        g["nano"] * p.uzs_rate + 999999999
    ) // 1000000000
    return dict(g, daily=xtr, daily_xtr=xtr, daily_uzs=uzs, max=hi)


def change(db, uid, data):
    authorize(db.cfg, uid)
    with db.db() as c:
        require(
            data.version == version(c),
            "Panel o‘zgargan. Yangilang va qayta tekshiring.",
            409,
        )
        if isinstance(data, Save):
            prev = settings(c, db.cfg).model_dump()
            updated = data.settings.model_dump()
            changed = {k: [v, updated[k]] for k, v in prev.items() if v != updated[k]}
            require(changed, "O‘zgarish kiritilmadi.", 422)
            c.execute(
                "insert or replace into controls values (1,?)",
                (data.settings.model_dump_json(),),
            )
            action = "settings"
        else:
            key = canonical(data.item)
            old = c.execute("select * from listing where item=?", (key,)).fetchone()
            entry = c.execute(
                "select data from catalog where item=?", (key,)
            ).fetchone()
            require(
                old or (entry and json.loads(entry[0]).get("source") == "marketapp"),
                "Faqat Marketapp taklifini sozlash mumkin.",
                404,
            )
            action = "listing"
            changed = {
                "old": dict(old) if old else None,
                "new": data.model_dump(exclude={"version"}),
            }
            if not data.hidden and not (data.daily_xtr or data.daily_uzs):
                c.execute("delete from listing where item=?", (key,))
            else:
                c.execute(
                    "insert or replace into listing values (?,?,?,?)",
                    (key, int(data.hidden), data.daily_xtr, data.daily_uzs),
                )
        c.execute(
            "insert into history(uid,created,action,changes) values(?,?,?,?)",
            (uid, int(time.time()), action, json.dumps(changed, ensure_ascii=False)),
        )
        return {"version": version(c), "ok": True}


def dashboard(db, uid):
    authorize(db.cfg, uid)
    with db.db() as c:
        db.sweep(c)
        counts = {
            r[0]: r[1]
            for r in c.execute("select status,count(*) from orders group by status")
        }
        listing = [
            dict(r) for r in c.execute("select * from listing order by rowid desc")
        ]
        offers = []
        for r in c.execute(
            "select data from catalog where seen>=? order by seen desc limit 100",
            (int(time.time()) - 300,),
        ):
            g = json.loads(r[0])
            if g.get("source") != "marketapp":
                continue
            offers.append(
                {
                    "id": g["id"],
                    "title": g["name"] + " #" + g["serial"],
                    "nano": g["nano"],
                }
            )
        history = [
            dict(r) | {"changes": json.loads(r["changes"])}
            for r in c.execute("select * from history order by rev desc limit 30")
        ]
        return {
            "version": version(c),
            "settings": settings(c, db.cfg).model_dump(),
            "counts": counts,
            "history": history,
            "offers": offers,
            "listing": listing,
            "deployment_sales": db.cfg.sales,
            "exceptions": c.execute(
                "select count(*) from exceptions e left join refund_extra x on x.charge=e.charge where coalesce(x.status,'')!='refunded'"
            ).fetchone()[0],
        }
