import json
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import (
    access,
    browse,
    categories,
    checkout,
    contracts,
    control,
    feed,
    profiles,
    rental,
    settlement,
    ton_index,
    web_login,
    webhook,
)
from .config import DAY, WEB, Settings
from .pricing import TIERS, quote
from .provider import Market, Problem, require
from .schema import Catalog, Currency, Gift, Method, Order, Quote
from .store import Store, now, public
from .telegram import Telegram
from .ton import TonAPI


class PreviewCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    item: str = Field(min_length=1, max_length=75)
    revision: str = Field(pattern="^[a-f0-9]{64}$")
    days: int = Field(ge=1, le=180)


class QuoteInput(BaseModel):
    category: Literal["gifts"] = "gifts"
    model_config = ConfigDict(extra="forbid")
    item: str = Field(min_length=1, max_length=75)
    days: int = Field(strict=True, ge=1, le=180)


class Booking(QuoteInput):
    total: int = Field(strict=True, ge=1, le=1000000000)
    method: Method | None = None
    accept_early_end: bool = Field(default=False, strict=True)


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tx_hash: str = Field(pattern="^[0-9a-fA-F]{64}$")
    kind: Literal["payment", "return"] = "payment"


class Consent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent: bool = Field(strict=True, default=False)


def create_app(settings=None, market=None, bot=None, ton_client=None):
    cfg = settings or Settings()
    cfg.check()
    demo = cfg.mode == "demo"
    db = Store(cfg)
    api = FastAPI(
        title="Gifty · NFT Renter API",
        version="5.2",
        description="Telegram Mini App va bot uchun ijara API. Mini App /v1/auth/telegram orqali bir marta kiradi. Keyin Bearer sessiya, mustaqil saytda Telegram Login cookie ishlatiladi. Himoyalangan POST uchun yangi X-Request-ID kerak.",
    )
    api.state.store = db
    if not demo:
        checkout.routes(api, db)
        web_login.routes(api, db)
        market = market or Market(cfg)
        bot = bot or Telegram(cfg)
        db.market = market
        webhook.routes(api, db, bot, market)
        ton_client = ton_client or TonAPI(cfg.ton_token)

    @api.exception_handler(Problem)
    async def errors(req: Request, e: Problem):
        return JSONResponse(
            {"detail": str(e), "retry_after": e.retry},
            status_code=e.code,
            headers={"Retry-After": str(e.retry)} if e.retry else {},
        )

    @api.exception_handler(RequestValidationError)
    async def invalid(req: Request, e: RequestValidationError):
        # FastAPI defaults can echo raw credentials or customer content.
        return JSONResponse(
            {"detail": "So‘rov maydonlarini tekshiring."}, status_code=422
        )

    @api.middleware("http")
    async def privacy(req, call_next):
        try:
            access.boundary(req, cfg)
            res = await call_next(req)
        except Problem as exc:
            res = await errors(req, exc)
        res.headers["Referrer-Policy"] = "no-referrer"
        res.headers["X-Content-Type-Options"] = "nosniff"
        # Versioned, public UI files are immutable. All other responses (including
        # HTML with authentication bootstrap, quotes, orders and webhook) are no-store.
        path = req.url.path
        versioned = {
            "/assets/" + name for name in (
                "style.css", "glass.css", "studio.css", "experience.css",
                "app.js", "admin.js", "experience.js", "logo.svg", "manrope.woff2",
                "loading.mp4", "loading.webp", "tonconnect-ui.min.js",
            )
        }
        if (
            req.method in ("GET", "HEAD")
            and res.status_code in (200, 206, 304)
            and path in versioned
        ):
            res.headers["Cache-Control"] = (
                "public, max-age=31536000, immutable"
                if req.url.query == "v=5.3.0"
                else "public, max-age=3600, must-revalidate"
            )
        elif (
            req.method in ("GET", "HEAD")
            and res.status_code in (200, 206, 304)
            and path.startswith(("/assets/gifts/", "/assets/ton/"))
            and path.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".svg"))
        ):
            res.headers["Cache-Control"] = "public, max-age=3600, must-revalidate"
        else:
            res.headers["Cache-Control"] = "no-store"
        return res

    def web(req):
        return not demo and web_login.is_web(req, cfg)

    def methods(req):
        if not web(req) and not demo:
            return ["stars"]
        return cfg.gateways()

    def customer(
        request: Request,
        authorization: Annotated[
            str | None, Header(description="Mini App Bearer")
        ] = None,
        x_request_id: Annotated[
            str | None, Header(description="POST uchun yangi 16–80 belgili so‘rov ID")
        ] = None,
    ):
        return access.customer(request, db)

    if not demo:

        @api.post(access.EXCHANGE, tags=["Auth"])
        def launch(
            x_telegram_init_data: Annotated[str, Header()] = "",
            data: Empty | None = None,
        ):
            return access.exchange(db, x_telegram_init_data)

        @api.post("/v1/auth/logout", tags=["Auth"])
        def logout(
            request: Request, data: Empty | None = None, uid: int = Depends(customer)
        ):
            return access.logout(request, db, uid)

    def admin(request: Request, uid: int = Depends(customer)):
        require(not web(request), "Faqat Mini App.", 403)
        control.authorize(cfg, uid)
        return uid

    protect = [Depends(admin)]
    ton_index.routes(api, cfg, db, customer, market, ton_client)

    @api.get("/v1/operator/panel", tags=["Operator"])
    def panel(uid: int = Depends(admin)):
        return control.dashboard(db, uid)

    @api.post("/v1/operator/settings", tags=["Operator"])
    def edit(data: control.Save, uid: int = Depends(admin)):
        return control.change(db, uid, data)

    @api.post("/v1/operator/listing", tags=["Operator"])
    def edit_listing(data: control.Listing, uid: int = Depends(admin)):
        return control.change(db, uid, data)

    @api.get("/", include_in_schema=False)
    def index(request: Request):
        if demo or web(request):
            src = (WEB / "index.html").read_text(encoding="utf-8")
            login = (
                '<script defer src="https://oauth.telegram.org/js/telegram-login.js?6"></script>'
                if web(request)
                else ""
            )
            if web(request):
                src = src.replace('<html lang="uz">', '<html lang="uz" data-web="1">')
            return HTMLResponse(
                src.replace(
                    '<script defer src="https://telegram.org/js/telegram-web-app.js?62"></script>',
                    login,
                )
            )
        return FileResponse(WEB / "index.html")

    @api.get("/tonconnect-manifest.json", include_in_schema=False)
    def manifest():
        return {
            "url": cfg.url,
            "name": "Gifty",
            "iconUrl": cfg.url + "/assets/logo.png",
        }

    @api.get("/health")
    def health():
        return {"mode": cfg.mode, "ok": True}

    @api.get("/v1/me")
    def me(request: Request, uid: int = Depends(customer)):
        p, open_for_user = rental.member(db, uid)
        return {
            "allow_sellable": not demo and cfg.allow_sellable,
            "maintenance": p.maintenance,
            "banner": p.maintenance_text if p.maintenance else p.banner,
            "help_text": p.help_text,
            "mode": cfg.mode,
            "channel": "telegram"
            if methods(request) == ["stars"]
            else ("demo" if demo else "web"),
            "methods": methods(request),
            "fee_uzs": 0 if demo else p.fee_uzs,
            "discounts": [
                {"from_days": d, "percent": pct} for d, pct in reversed(TIERS)
            ],
            "admin": not demo and not web(request) and uid == cfg.admin,
            "sales": open_for_user,
            "operator_wallet": cfg.wallet
            if not demo and not web(request) and uid == cfg.admin
            else None,
            "support": cfg.support,
            "fee": 0 if demo else p.fee,
        }

    def restrict(request, g):
        if methods(request) == ["stars"]:
            for key in ("daily_uzs", "nano", "owner", "provider_discount"):
                g.pop(key, None)
        return g

    @api.get(
        "/v1/rent/gifts",
        response_model=Catalog,
        response_model_exclude_unset=True,
        tags=["Rent"],
    )
    @api.get(
        "/v1/gifts",
        response_model=Catalog,
        response_model_exclude_unset=True,
        tags=["NFT Renter"],
    )
    def catalog(
        request: Request,
        limit: int = Query(10, ge=1, le=100),
        include_sellable: bool = False,
        cursor: str = Query("", max_length=2048),
        gift_type: str = Query("", max_length=100),
        model: str = Query("", max_length=100),
        backdrop: str = Query("", max_length=100),
        pattern: str = Query("", max_length=100),
        symbol: str = Query("", max_length=100),
        q: str = Query("", max_length=100),
        days: int | None = Query(None, ge=1, le=180),
        min_uzs: int = Query(0, ge=0),
        max_uzs: int = Query(1000000000, ge=0),
        min_xtr: int = Query(0, ge=0),
        max_xtr: int = Query(1000000000, ge=0),
        collection_address: str = Query("", max_length=70),
        sort_by: Literal[
            "price_per_day",
            "min_price",
            "duration_asc",
            "duration_desc",
            "item_num_asc",
            "item_num_desc",
            "recently_touch",
        ] = "recently_touch",
        uid: int = Depends(customer),
    ):
        """Kunlik so‘m narxi, tur, model, fon, naqsh va muddat bo‘yicha sahifalangan katalog."""
        require(
            not pattern or not symbol or pattern == symbol, "Naqsh mos kelmadi.", 422
        )
        require(
            min_uzs <= max_uzs and min_xtr <= max_xtr,
            "Narx chegarasini tekshiring.",
            422,
        )
        page = db.catalog(
            market,
            cursor,
            viewer=uid,
            limit=limit,
            include_sellable=include_sellable,
            gift_type=gift_type,
            model=model,
            backdrop=backdrop,
            symbol=pattern or symbol,
            days=days,
            q=q,
            min_uzs=min_uzs,
            max_uzs=max_uzs,
            min_xtr=min_xtr,
            max_xtr=max_xtr,
            collection_address=collection_address,
            sort_by=sort_by,
        )

        for g in page["items"]:
            restrict(request, g)
        return page

    @api.get("/v1/rent/{category}", tags=["Rent"])
    def preview_catalog(
        request: Request,
        category: Literal["usernames", "numbers"],
        cursor: str = Query("", max_length=128),
        limit: int = Query(10, ge=1, le=100),
        sort_by: str = Query("recently_touch", max_length=40),
        days: int | None = Query(None, ge=1, le=180),
        include_sellable: bool = False,
        uid: int = Depends(customer),
    ):
        """Faqat axborot. Raqam va username uchun ijara, to‘lov yoki aktivatsiya yo‘q."""
        keys = {"cursor", "sort_by", "limit", "days"}
        if category == "usernames":
            keys.add("include_sellable")
        require(set(request.query_params) <= keys, "Bu turga filtr mos emas.", 422)
        return browse.preview(
            db,
            market,
            uid,
            category,
            cursor=cursor,
            limit=limit,
            sort_by=sort_by,
            days=days,
            include_sellable=include_sellable,
            telegram=not web(request),
        )

    @api.post("/v1/rent/{category}/check", tags=["Rent"])
    def check_preview(
        request: Request,
        category: Literal["usernames", "numbers"],
        data: PreviewCheck,
        uid: int = Depends(customer),
    ):
        """Mijoz ko‘rgan taklifni qayta tekshiradi. Buyurtma ochmaydi."""
        return browse.recheck(
            db,
            market,
            uid,
            category,
            data.item,
            data.revision,
            data.days,
            not web(request),
        )

    @api.get(
        "/v1/gifts/{item}",
        response_model=Gift,
        response_model_exclude_unset=True,
        tags=["NFT Renter"],
    )
    def gift(item: str, request: Request, uid: int = Depends(customer)):
        """Oxirgi 5 daqiqada katalogdan olingan NFT tafsilotlari."""
        return restrict(request, db.cached(item))

    @api.post("/v1/quote", response_model=Quote, tags=["NFT Renter"])
    def pricing(
        data: QuoteInput,
        request: Request,
        currency: Currency | None = None,
        uid: int = Depends(customer),
    ):
        """Telegram uchun faqat XTR, mustaqil sayt uchun UZS."""
        permitted = (
            ("XTR",)
            if methods(request) == ["stars"]
            else (("UZS", "XTR") if demo else ("UZS",))
        )
        require(
            not currency or currency in permitted, "Valyuta bu kanalga mos emas.", 403
        )
        with db.db() as c:
            g = db.cached(data.item, c)
            current = control.tariff(cfg, control.settings(c, cfg))
        return {
            "item": data.item,
            "methods": methods(request),
            "prices": {
                k: quote(g, data.days, k, current)
                for k in ([currency] if currency else permitted)
            },
        }

    def visible(request, r):
        restrict(request, r["gift"])
        if r["method"] not in methods(request):
            r["invoice"] = None
        return r

    @api.get("/v1/orders", response_model=list[Order])
    def orders(request: Request, uid: int = Depends(customer)):
        rows = db.orders(uid)
        with db.db() as c:
            for row in rows:
                if not control.allowed(c, cfg, uid, row["gift"]["id"]):
                    row["invoice"] = None
        return [visible(request, r) for r in rows]

    @api.get("/v1/orders/{oid}", response_model=Order)
    def one_order(oid: str, request: Request, uid: int = Depends(customer)):
        row = public(db.get(oid, uid))
        with db.db() as c:
            if not control.allowed(c, cfg, uid, row["gift"]["id"]):
                row["invoice"] = None
        return visible(request, row)

    @api.post("/v1/orders", response_model=Order)
    def reserve(
        data: Booking,
        request: Request,
        idempotency_key: Annotated[str, Header(min_length=12, max_length=100)],
        uid: int = Depends(customer),
    ):
        provider = data.method or next(iter(methods(request)), None)
        require(demo or cfg.can_buy(uid), "Savdo vaqtincha yopiq.", 403)
        require(
            provider in methods(request),
            "Bu kanalda bu to‘lov usuli mavjud emas.",
            403,
        )
        return visible(
            request,
            rental.book(
                db,
                market,
                bot,
                uid,
                data.item,
                data.days,
                idempotency_key,
                data.total,
                provider,
                data.accept_early_end,
            ),
        )

    @api.post("/v1/orders/{oid}/cancel")
    def cancel(
        oid: str,
        request: Request,
        data: Empty | None = None,
        uid: int = Depends(customer),
    ):
        db.get(oid, uid)
        return visible(
            request, public(db.change(oid, "reserved", "cancelled", owner=uid))
        )

    if demo:

        @api.post("/v1/demo/reset")
        def reset(uid: int = Depends(customer)):
            with db.db() as c:
                c.execute("delete from orders where uid=?", (uid,))
            return {"ok": True}

        @api.post("/v1/orders/{oid}/demo")
        def simulate(oid: str, uid: int = Depends(customer)):
            r = db.get(oid, uid)
            return public(
                db.change(
                    oid, "reserved", "active", owner=uid, end=now() + r["days"] * DAY
                )
            )
    else:

        @api.post("/v1/profile/{action}")
        def connect(
            action: Literal["connect", "disconnect"],
            data: Consent | None = None,
            uid: int = Depends(customer),
        ):
            if action == "connect":
                require(
                    any(r["status"] == "active" for r in db.orders(uid)),
                    "Faol ijara topilmadi.",
                )
            require(data and data.consent, "Aniq rozilik talab qilinadi.", 422)
            return profiles.session(db, market, uid, action)

        @api.get("/v1/profile/status")
        def status(uid: int = Depends(customer)):
            return profiles.session(db, market, uid, "status")

    @api.post("/v1/orders/{oid}/display")
    def display(
        oid: str,
        request: Request,
        data: Consent | None = None,
        uid: int = Depends(customer),
    ):
        db.get(oid, uid)
        require(
            demo or (data and data.consent), "Profilga joylash uchun tasdiq kerak.", 422
        )
        return visible(request, rental.display(db, market, uid, oid))

    @api.get("/v1/operator/exceptions", dependencies=protect)
    def extra_receipts():
        with db.db() as c:
            return [
                dict(x)
                for x in c.execute("""select e.rowid as ref,e.uid,e.oid,e.amount,e.currency,e.created,coalesce(f.status,'review') as status
                        from exceptions e left join refund_extra f on f.charge=e.charge where coalesce(f.status,'')!='refunded' order by e.rowid limit 100""")
            ]

    @api.post("/v1/operator/exceptions/{ref}/refund", dependencies=protect)
    def refund_extra(ref: int, data: Empty | None = None):
        with db.db() as c:
            extra = c.execute(
                "select * from exceptions where rowid=? and currency='XTR'", (ref,)
            ).fetchone()
            require(extra and extra["amount"] > 0, "Stars kirimi tasdiqlanmagan.")
            require(
                c.execute(
                    "insert or ignore into refund_extra values(?,'refunding')",
                    (extra["charge"],),
                ).rowcount
                == 1,
                "Qaytarish allaqachon so‘ralgan.",
            )
        require(
            bot.call(
                "refundStarPayment",
                user_id=extra["uid"],
                telegram_payment_charge_id=extra["charge"],
            )
            is True,
            "Natija noaniq. Qayta yubormang.",
            502,
        )
        with db.db() as c:
            c.execute(
                "update refund_extra set status='refunded' where charge=?",
                (extra["charge"],),
            )
        return {"ref": ref, "status": "refunded"}

    @api.post(
        "/v1/operator/listings/{category}/preview",
        dependencies=protect,
        tags=["Operator"],
    )
    def preview_listing(category: categories.Category, data: contracts.ListingDraft):
        """E’lon maydonlarini tekshiradi. Provayderga yuborilmaydi."""
        return contracts.draft(category, data, cfg.allow_sellable)

    @api.get("/v1/operator/feed", dependencies=protect)
    def feed_status(category: categories.Category = "gifts"):
        with db.db() as c:
            return feed.report(c, category) | {"category": category}

    @api.post("/v1/operator/{oid}/proof", dependencies=protect)
    def proof(oid: str, data: Proof):
        return settlement.record(db, ton_client, oid, data.tx_hash, data.kind)

    @api.get("/v1/operator/{oid}/statement", dependencies=protect)
    def statement(oid: str):
        return settlement.statement(db, oid)

    @api.get("/v1/operator/orders", dependencies=protect)
    def queue():
        return db.orders(None)

    @api.post("/v1/operator/{oid}/prepare", dependencies=protect)
    def prepare(oid: str, data: Empty | None = None):
        with db.preparing(oid) as (r, lease):
            snapshot = json.loads(r["gift"])
            rental.confirm_offer(market, snapshot, r["days"])
            with db.db() as c:
                require(
                    feed.allows(c, snapshot), "Hodisa yoki narx o‘zgardi. Tekshiring."
                )
            tx = market.transaction(
                r["item"],
                r["days"],
                snapshot["nano"],
                snapshot.get("sellable", False),
                category=snapshot.get("category", "gifts"),
            )
            db.change(
                oid,
                "paid",
                "signing",
                request=tx,
                lease=lease,
                sign_time=now(),
                tx_until=tx["validUntil"],
            )
            return tx

    @api.post("/v1/operator/{oid}/reconcile", dependencies=protect)
    def reconcile(oid: str, data: Empty | None = None):
        return public(db.reconcile(oid, market))

    @api.post("/v1/operator/{oid}/refund", dependencies=protect)
    def refund(oid: str, data: Empty | None = None):
        r = db.get(oid)
        require(
            r["method"] == "stars",
            "So‘m to‘lovini tegishli provayderda tekshiring.",
            409,
        )
        ledger = settlement.statement(db, oid)["operator"]
        early = (
            r["status"] == "review"
            and ledger["early_cancel_at"]
            and ledger["return_state"] == "verified"
        )
        require((r["status"] in ("paid", "signing") or early) and r["charge"])
        if early:
            require(not market.rented(r["item"]), "Ijara hali mavjud.")
        if r["status"] == "signing":
            require(not ledger["tx"], "Imzo zanjirda. Qo‘lda tekshiring.")
            require(now() > r["tx_until"] + 300, "Imzo natijasi hali noma’lum.")
            require(not market.rented(r["item"]), "Ijara topildi. Holatni tekshiring.")
        db.change(oid, r["status"], "refunding")
        require(
            bot.call(
                "refundStarPayment",
                user_id=r["uid"],
                telegram_payment_charge_id=r["charge"],
            )
            is True
        )
        with db.db() as c:
            c.execute(
                "update orders set status='refunded' where id=? and status='refunding'",
                (oid,),
            )
            return public(db.get(oid, c=c))

    api.mount("/assets", StaticFiles(directory=WEB), name="assets")
    return api
