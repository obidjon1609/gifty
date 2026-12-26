"""Private Telegram screens. Only opaque user-bound references travel in callback_data."""

import html
import json
import secrets
import time
from datetime import UTC, datetime

from pydantic import ValidationError

from . import browse, categories, control, profiles, rental
from .pricing import quote
from .provider import Problem, require
from .store import public
from .telegram import EmojiUnsupported, Unsupported
from .ton_index import Index

STATES = {
    "paid": "To‘landi · operator kutilmoqda",
    "checkout": "To‘lov tekshirilmoqda",
    "reserved": "Band qilindi",
    "expired": "Hisob muddati tugadi",
    "signing": "Ijara tekshirilmoqda",
    "active": "Ijara faol",
    "shown": "Ko‘rsatish tasdiqlandi",
    "displaying": "Ulanmoqda",
    "refunded": "Qaytarildi",
    "refunding": "Qaytarish tekshirilmoqda",
    "review": "Tekshiruvda",
    "finished": "Tugadi",
    "cancelled": "Bekor qilindi",
}
LABELS = {
    "rate": "1 TON uchun Stars",
    "uzs_rate": "1 TON uchun so‘m",
    "fee": "Xizmat haqi · Stars",
    "fee_uzs": "Xizmat haqi · so‘m",
    "max_days": "Kun chegarasi",
    "maintenance": "Texnik rejim",
    "paused": "Yangi ijaralarni to‘xtatish",
    "rich": "Rich messages",
    "welcome": "Salomlashuv",
    "banner": "E’lon",
    "maintenance_text": "Texnik xabar",
    "help_text": "Yordam matni",
    "emoji_id": "Custom emoji",
}


def cb(text, *action, style=None):
    return {"text": text, "action": action, "style": style}


def url(text, link):
    return {"text": text, "url": link}


def home():
    return [cb("🏠 Bosh menyu", "home"), cb("🧾 Ijaralarim", "orders")]


def gift_name(g):
    return g["name"] + (" #" + g["serial"] if g.get("serial") else "")


def traits(g):
    return "  ·  ".join(
        f"{name}  {g.get(k) or '—'}"
        for k, name in (("model", "Model"), ("backdrop", "Fon"), ("pattern", "Naqsh"))
    )


def remember(c, uid, action, ttl=300):
    key = secrets.token_urlsafe(12)
    c.execute(
        "insert into actions values(?,?,?,?)",
        (key, uid, int(time.time()) + ttl, json.dumps(action, ensure_ascii=False)),
    )
    return key


def recall(db, uid, key):
    with db.db() as c:
        r = c.execute(
            "select data from actions where id=? and uid=? and expires>?",
            (key, uid, int(time.time())),
        ).fetchone()
        require(
            r, "Bu tugma eskirgan yoki sizga tegishli emas. /start orqali qayting.", 403
        )
        action = json.loads(r[0])
        if action[0] in ("unlink_confirm", "display", "cancel", "connect"):
            c.execute("delete from actions where id=? and uid=?", (key, uid))
        return action


def keyboard(db, uid, rows):
    result = []
    with db.db() as c:
        c.execute("delete from actions where expires<=?", (int(time.time()),))
        for row in rows:
            group = []
            for button in row:
                b = {k: v for k, v in button.items() if k != "action" and v is not None}
                if "action" in button:
                    b["callback_data"] = remember(c, uid, button["action"])
                group.append(b)
            if group:
                result.append(group)
    return result


def deliver(tg, uid, p, title, lines, keys, simple=False):
    def markup(rows):
        return {"inline_keyboard": rows}

    escaped = html.escape(title)
    safe = [html.escape(str(line)) for line in lines if line]
    plain = [
        [{k: v for k, v in b.items() if k != "style"} for b in row] for row in keys
    ]
    if p.rich and not simple:
        icon = f'<tg-emoji emoji-id="{p.emoji_id}">👍</tg-emoji> ' if p.emoji_id else ""
        buttons = [[dict(b) for b in row] for row in keys]
        if p.emoji_id and buttons:
            buttons[0][0]["icon_custom_emoji_id"] = p.emoji_id
        highlight = ("Jami ·", "Faol ijaralar ·", "Chegirma ", "Yangi ·", "1 TON ·")
        content = "".join(
            "<p>" + ("<b>" + x + "</b>" if x.startswith(highlight) else x) + "</p>"
            for x in safe
        )
        body = f"<h2>{icon}{escaped}</h2>" + content
        try:
            return tg.call(
                "sendRichMessage",
                chat_id=uid,
                rich_message={"html": body},
                reply_markup=markup(buttons),
            )
        except EmojiUnsupported:
            if icon:
                if buttons:
                    buttons[0][0].pop("icon_custom_emoji_id", None)
                try:
                    return tg.call(
                        "sendRichMessage",
                        chat_id=uid,
                        rich_message={"html": f"<h2>{escaped}</h2>" + content},
                        reply_markup=markup(buttons),
                    )
                except Unsupported:
                    pass
        except Unsupported:
            pass
    try:
        return tg.call(
            "sendMessage",
            chat_id=uid,
            text=f"<b>{escaped}</b>\n\n" + "\n".join(safe),
            parse_mode="HTML",
            reply_markup=markup(plain),
        )
    except Unsupported:
        basic = [[b for b in row if "web_app" not in b] for row in plain]
        return tg.call(
            "sendMessage",
            chat_id=uid,
            text="\n".join(
                [title, *filter(None, lines), "/start · /rent · /orders · /help"]
            ),
            reply_markup=markup([row for row in basic if row]),
        )


class Dialog:
    def __init__(self, tg, db, market, uid):
        self.tg, self.db, self.market, self.uid = tg, db, market, uid
        self.cfg = db.cfg
        self.p, self.sales = rental.member(db, uid)

    def screen(self, title, lines, rows, simple=False):
        try:
            return deliver(
                self.tg,
                self.uid,
                self.p,
                title,
                lines,
                keyboard(self.db, self.uid, rows),
                simple,
            )
        except Problem as exc:
            exc.delivery = True
            raise

    def web(self, title, path=""):
        return {
            "text": title,
            "web_app": {"url": self.cfg.url + path},
            "style": "primary",
        }

    def command(self, text):
        name, _, arg = text.partition(" ")
        cmd = name.split("@")[0].lower()
        if cmd == "/set":
            control.authorize(self.cfg, self.uid)
            field, _, value = arg.strip().partition(" ")
            require(field in LABELS, "Parametr nomi noto‘g‘ri. /admin", 422)
            current = getattr(self.p, field)
            if isinstance(current, bool):
                require(value in ("on", "off"), "on yoki off kiriting.", 422)
                value = value == "on"
            elif isinstance(current, int):
                require(
                    value.isascii() and value.isdecimal() and len(value) <= 10,
                    "Butun son kiriting.",
                    422,
                )
                value = int(value)
            elif value == "-" and field in ("banner", "emoji_id"):
                value = ""
            return self.preview(field, value)
        if cmd == "/days":
            require(
                arg.isascii() and arg.isdecimal() and len(arg) <= 3,
                "Masalan, /days 26",
                422,
            )
            return self.run(
                [*recall(self.db, self.uid, "days:" + str(self.uid)), int(arg)]
            )
        if cmd in ("/numbers", "/usernames"):
            return self.run(["preview", cmd[1:], ""])
        if cmd == "/find":
            return self.run(["ton", arg.strip()[:100], 0])
        action = {
            "/help": "help",
            "/paysupport": "help",
            "/disconnect": "unlink",
            "/terms": "terms",
            "/orders": "orders",
            "/rent": "rent",
            "/catalog": "ton",
            "/discounts": "discounts",
            "/admin": "admin",
        }.get(cmd, "home")
        return self.run([action])

    def preview(self, key, value):
        state = control.dashboard(self.db, self.uid)
        control.Controls.model_validate(state["settings"] | {key: value})
        return self.screen(
            "O‘zgarishni tasdiqlang",
            [LABELS[key], f"Avval · {state['settings'][key]}", f"Yangi · {value}"],
            [
                [
                    cb(
                        "Saqlash", "save", state["version"], key, value, style="success"
                    ),
                    cb("Ortga", "admin"),
                ]
            ],
        )

    def run(self, action, nonce=""):
        op, *a = action
        p = self.p
        uid = self.uid
        if op == "home":
            with self.db.db() as c:
                active = c.execute(
                    "select count(*) from orders where uid=? and status in ('active','shown') and end>?",
                    (uid, time.time()),
                ).fetchone()[0]
            rows = [
                [self.web("Gifty’ni ochish")],
                [
                    cb("💎 TON katalogi", "ton"),
                    cb("🎁 Ijara takliflari", "rent", style="primary"),
                ],
                [
                    cb("@ Username", "preview", "usernames", ""),
                    cb("№ Raqamlar", "preview", "numbers", ""),
                ],
                [cb("🧾 Ijaralarim", "orders"), cb("🏷 Chegirmalar", "discounts")],
                [cb("Shartlar", "terms"), cb("Yordam", "help")],
            ]
            if uid == self.cfg.admin:
                rows.append([cb("⚙ Boshqaruv", "admin")])
            return self.screen(
                "🎁 Gifty · Sovg‘alar",
                [
                    p.welcome,
                    p.maintenance_text if p.maintenance else p.banner,
                    f"Faol ijaralar · {active}",
                    "Katalog ochiq. Yangi buyurtmalar yopiq."
                    if not self.sales
                    else "Ijara uchun Marketapp taklifini tanlang.",
                    "Qidirish · /find Plush Pepe",
                ],
                rows,
            )
        if op == "help":
            return self.screen(
                "Yordam",
                [
                    p.help_text,
                    "@" + self.cfg.support,
                    "/rent · /catalog · /orders · /terms",
                    "Marketapp bog‘lanishini uzish · /disconnect",
                ],
                [home()],
                True,
            )
        if op == "unlink":
            return self.screen(
                "Marketapp bog‘lanishi",
                ["Bog‘lanishni uzasizmi? Bu amal faol ijarani bekor qilmaydi."],
                [[cb("Bog‘lanishni uzish", "unlink_confirm", style="danger")], home()],
            )
        if op == "unlink_confirm":
            state = profiles.session(self.db, self.market, uid, "disconnect")
            require(
                state["status"] == "disconnected", "Uzilganligi tasdiqlanmadi.", 502
            )
            return self.screen(
                "Bog‘lanish uzildi", ["Keyingi ulashda qayta tasdiqlang."], [home()]
            )
        if op == "terms":
            return self.screen(
                "Ijara shartlari",
                [
                    "Ijara sovg‘ani vaqtincha ko‘rsatish huquqini beradi. Mulk egasi o‘zgarmaydi.",
                    "Telegram’da to‘lov Stars orqali. Ijara provayder tasdig‘idan boshlanadi.",
                    "Profilni o‘zingiz tasdiqlaysiz. Muammo bo‘lsa /paysupport.",
                ],
                [home()],
            )
        if op == "discounts":
            return self.screen(
                "🏷 Muddat chegirmalari",
                [
                    "1–15 kun  ·  0%",
                    "16–25 kun  ·  15%",
                    "26–50 kun  ·  20%",
                    "51 kundan  ·  25%",
                    "Eng katta mos chegirma ijara summasiga bir marta qo‘llanadi. Xizmat haqi alohida.",
                ],
                [[cb("Takliflar", "rent")], home()],
            )
        if op == "ton":
            q, off = a or ("", 0)
            data = Index(self.cfg).search(q, {}, "", "default", 5, off, False)
            rows = [[cb(gift_name(g), "info", g["id"])] for g in data["items"]]
            nav = []
            if off:
                nav.append(cb("Oldingi", "ton", q, off - 5))
            if data["next_offset"]:
                nav.append(cb("Keyingi", "ton", q, data["next_offset"]))
            return self.screen(
                "💎 TON katalogi",
                [
                    f"{data['total']} NFT  ·  {data['collections']} kolleksiya",
                    "Katalogda mavjudlik ijara taklifini bildirmaydi.",
                    "Qidirish · /find nom yoki raqam",
                ],
                [*rows, nav, [cb("Ijara takliflari", "rent")], home()],
            )
        if op == "info":
            g = Index(self.cfg).one(a[0])
            return self.screen(
                gift_name(g),
                [traits(g), "TonAPI yozuvi. Ijara tekshirilmagan."],
                [
                    [
                        url("Tonviewer", g["explorer"]),
                        url("Telegram", g["telegram_url"]),
                    ],
                    [cb("Taklifni tekshirish", "match", g["id"])],
                    home(),
                ],
            )
        if op == "match":
            from .ton_index import find_offer

            r = find_offer(self.db, self.market, Index(self.cfg).one(a[0]))
            if r["state"] == "listed":
                return self.run(["choose", r["offer"]["id"]])
            return self.screen(
                "Taklif holati",
                [
                    {"busy": "Sovg‘a band.", "not_listed": "Mos taklif topilmadi."}.get(
                        r["state"], "Ijara tasdiqlanmadi."
                    )
                ],
                [[cb("Boshqa takliflar", "rent")], home()],
            )
        if op == "preview":
            kind, cursor = a
            result = browse.preview(
                self.db,
                self.market,
                uid,
                kind,
                cursor=cursor,
                limit=5,
                sort_by="recently_touch",
                include_sellable=kind == "usernames" and self.cfg.allow_sellable,
            )
            lines = [categories.CLOSED]
            if kind == "numbers":
                lines.extend(
                    ["Kamida 34 kun · ko‘pi bilan 180 kun", categories.NUMBER_WARNING]
                )
            for item in result["items"]:
                lines.append(
                    f"{item['name']} · {item['min']}–{item['max']} kun · {item['daily_xtr']} ⭐/kun"
                    + (" · erta tugashi mumkin" if item["sellable"] else "")
                )
            if not result["items"]:
                lines.append("Ushbu sahifada mos taklif yo‘q.")
            if any(g["sellable"] for g in result["items"]):
                lines.append(categories.SALE_WARNING)
            rows = []
            if result["cursor"]:
                rows.append([cb("Keyingi", "preview", kind, result["cursor"])])
            rows.extend([[cb("Yangilash", "preview", kind, "")], home()])
            return self.screen(
                "№ Raqamlar" if kind == "numbers" else "@ Username", lines, rows
            )
        if op == "rent":
            cursor, skip = a or ("", 0)
            data = self.db.catalog(
                self.market,
                cursor,
                viewer=uid,
                include_sellable=self.cfg.allow_sellable,
            )
            offers = [g for g in data["items"] if not g["busy"]]
            rows = [
                [cb(f"{gift_name(g)} · {g['daily_xtr']} ⭐", "choose", g["id"])]
                for g in offers[skip : skip + 5]
            ]
            if len(offers) > skip + 5:
                rows.append([cb("Keyingi", "rent", cursor, skip + 5)])
            elif data["cursor"]:
                rows.append([cb("Keyingi", "rent", data["cursor"], 0)])
            return self.screen(
                "🎁 Marketapp takliflari",
                [
                    "Bir kunlik ijara · Stars"
                    if offers
                    else "Bu sahifada bo‘sh taklif yo‘q.",
                    "Tasdiqlashda narx va mavjudlik qayta tekshiriladi.",
                ],
                [*rows, [cb("Yangilash", "rent")], home()],
            )
        if op == "choose":
            g = self.db.cached(a[0])
            days = a[1] if len(a) > 1 else g["min"]
            price = quote(g, days, "XTR", control.tariff(self.cfg, p))
            with self.db.db() as c:
                key = "days:" + str(uid)
                c.execute(
                    "insert or replace into actions values(?,?,?,?)",
                    (key, uid, int(time.time()) + 300, json.dumps(["choose", g["id"]])),
                )
            choices = sorted(
                {
                    d
                    for d in (g["min"], 7, 16, 26, 51, g["max"])
                    if g["min"] <= d <= g["max"]
                }
            )
            controls = [
                cb(("✓ " if d == days else "") + str(d) + " kun", "choose", g["id"], d)
                for d in choices
            ]
            rows = [controls[i : i + 3] for i in range(0, len(controls), 3)]
            if self.sales:
                rows.append(
                    [
                        cb(
                            ("Roziman · " if g.get("sellable") else "")
                            + f"Band qilish · {price['total']} ⭐",
                            "book",
                            g["id"],
                            days,
                            price["total"],
                            bool(g.get("sellable")),
                            style="success",
                        )
                    ]
                )
            return self.screen(
                "🎁 " + gift_name(g),
                [
                    traits(g),
                    f"{g['min']}–{g['max']} kun · Boshqa muddat uchun /days 12",
                    f"{days} × {price['daily']} ⭐  =  {price['subtotal']} ⭐",
                    f"Chegirma {price['discount_percent']}%  ·  −{price['discount']} ⭐",
                    f"Xizmat haqi · {price['fee']} ⭐",
                    f"Jami · {price['total']} ⭐",
                    "⚠ Sotilsa ijara erta tugaydi. Provayder qaytimi operatorga tushadi. Sizning Stars to‘lovingiz alohida tekshirilib qaytariladi."
                    if g.get("sellable")
                    else "",
                    "To‘lovdan keyin operator tasdig‘i kerak."
                    if self.sales
                    else "Yangi buyurtmalar yopiq.",
                ],
                [*rows, [cb("Boshqa takliflar", "rent")], home()],
            )
        if op == "book":
            require(len(a) == 4, "Tugma eskirgan. /rent")
            item, days, total, sellable = a
            require(nonce and self.sales, "Savdo yopiq.", 403)
            r = rental.book(
                self.db,
                self.market,
                self.tg,
                uid,
                item,
                days,
                "bot:" + nonce,
                total,
                "stars",
                sellable,
            )
            return self.run(["order", r["id"]])
        if op == "orders":
            rows = self.db.orders(uid)
            skip = a[0] if a else 0
            buttons = [
                [
                    cb(
                        gift_name(r["gift"]) + " · " + STATES[r["status"]],
                        "order",
                        r["id"],
                    )
                ]
                for r in rows[skip : skip + 6]
            ]
            if skip + 6 < len(rows):
                buttons.append([cb("Keyingi", "orders", skip + 6)])
            return self.screen(
                "🧾 Ijaralarim",
                [
                    "Holat va amallar uchun buyurtmani tanlang."
                    if rows
                    else "Hali buyurtmangiz yo‘q."
                ],
                [*buttons, [cb("Takliflar", "rent"), cb("Bosh menyu", "home")]],
            )
        if op in ("order", "cancel", "connect", "check", "display"):
            oid = a[0]
            r = public(self.db.get(oid, uid))
            if op == "cancel":
                self.db.change(oid, "reserved", "cancelled", owner=uid)
                return self.run(["order", oid])
            if op == "display":
                rental.display(self.db, self.market, uid, oid)
                return self.run(["order", oid])
            if op in ("connect", "check"):
                require(r["status"] == "active", "Ijara faol emas.")
                result = profiles.session(
                    self.db,
                    self.market,
                    uid,
                    "connect" if op == "connect" else "status",
                )
                if result["status"] in ("ready", "confirmed"):
                    return self.screen(
                        "Profil tasdiqlandi",
                        [
                            gift_name(r["gift"]),
                            "Sovg‘ani profilingizda ko‘rsatishga rozimisiz?",
                        ],
                        [
                            [cb("Profilga joylash", "display", oid, style="success")],
                            home(),
                        ],
                    )
                links = (
                    [[url("Telegram’da tasdiqlash", result["link"])]]
                    if result["link"]
                    else []
                )
                return self.screen(
                    "Profilni ulash",
                    ["Ulanishni tasdiqlang va holatni tekshiring."],
                    [*links, [cb("Holatni tekshirish", "check", oid)], home()],
                )
            rows = []
            if r["status"] == "reserved":
                with self.db.db() as c:
                    can = control.allowed(c, self.cfg, uid, r["gift"]["id"])
                if can and r["method"] == "stars" and r["invoice"]:
                    rows.append([url(f"To‘lash · {r['total']} ⭐", r["invoice"])])
                rows.append([cb("Bekor qilish", "cancel", oid, style="danger")])
            if r["status"] == "active":
                rows.append([cb("Profilga ulash", "connect", oid, style="primary")])
            end = (
                datetime.fromtimestamp(r["end"], UTC).strftime("%d.%m.%Y %H:%M UTC")
                if r["end"]
                else ""
            )
            return self.screen(
                gift_name(r["gift"]),
                [
                    STATES[r["status"]],
                    f"{r['days']} kun · {r['total']} {r['currency']}",
                    end,
                    "ID · " + oid,
                ],
                [*rows, [cb("Yangilash", "order", oid)], home()],
            )
        if op in ("admin", "toggle", "save", "history"):
            control.authorize(self.cfg, uid)
            if op == "toggle":
                require(a[0] in ("maintenance", "paused", "rich"), "Parametr xato.")
                return self.preview(a[0], not getattr(p, a[0]))
            if op == "save":
                rev, field, value = a
                require(field in LABELS, "Parametr xato.")
                data = control.Save(
                    version=rev,
                    settings=control.Controls.model_validate(
                        p.model_dump() | {field: value}
                    ),
                )
                control.change(self.db, uid, data)
                return self.screen(
                    "✅ Saqlandi", [LABELS[field]], [[cb("Boshqaruv", "admin")], home()]
                )
            state = control.dashboard(self.db, uid)
            if op == "history":
                return self.screen(
                    "Oxirgi o‘zgarishlar",
                    [
                        f"№{r['rev']}  ·  {r['action']}  ·  {', '.join(r['changes'])}"
                        for r in state["history"][:8]
                    ]
                    or ["Hozircha bo‘sh."],
                    [[cb("Boshqaruv", "admin")]],
                )
            counts = state["counts"]
            return self.screen(
                "⚙ Gifty boshqaruvi",
                [
                    f"To‘langan · {counts.get('paid', 0)}   Tekshiruv · {counts.get('review', 0)}",
                    f"1 TON · {p.uzs_rate:,} so‘m  /  {p.rate} ⭐",
                    "Narx · /set uzs_rate 25000",
                    "Matn · /set welcome Salom!",
                    "Maydonlar · " + ", ".join(LABELS),
                    "Har bir tahrir tasdiqlashni talab qiladi.",
                ],
                [
                    [
                        cb(
                            LABELS[k] + (" · ON" if getattr(p, k) else " · OFF"),
                            "toggle",
                            k,
                        )
                    ]
                    for k in ("maintenance", "paused", "rich")
                ]
                + [
                    [self.web("Panelni ochish", "/?panel=1"), cb("Tarix", "history")],
                    home(),
                ],
            )
        raise Problem("Tugma eskirgan.")


def interact(update, tg, db, market):
    query = update.get("callback_query")
    msg = (query or {}).get("message", {}) if query else update.get("message", {})
    uid = (query or msg).get("from", {}).get("id")
    chat = msg.get("chat", {})
    if query:
        try:
            tg.call("answerCallbackQuery", callback_query_id=query["id"])
        except Problem:
            pass
    if (
        type(uid) is not int
        or not 0 < uid < 2**53
        or (query or msg).get("from", {}).get("is_bot")
        or chat.get("type") != "private"
        or type(chat.get("id")) is not int
        or chat.get("id") != uid
    ):
        return
    dialog = Dialog(tg, db, market, uid)
    try:
        if query:
            key = query.get("data", "")
            return dialog.run(recall(db, uid, key), key)
        return dialog.command((msg.get("text") or "/start").strip())
    except ValidationError:
        return tg.send(
            uid, "Qiymat mos emas. Maydon va chegaralarni panelda tekshiring."
        )
    except Problem as exc:
        if getattr(exc, "delivery", False):
            return
        return tg.send(uid, str(exc) + "\n/rent · /orders · /help")
