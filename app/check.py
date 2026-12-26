"""Read-only startup check for the operator. Never creates a purchase, invoice or OAuth link."""

from .config import Settings
from .provider import Market, Problem
from .telegram import Telegram


def main():
    cfg = Settings()
    cfg.check()
    if cfg.mode != "live":
        print("Sinov rejimi. Tashqi so‘rov yuborilmadi.")
        return
    try:
        tg = Telegram(cfg)
        me = tg.call("getMe")
        url = tg.call("getWebhookInfo").get("url") or ""
        expected = cfg.url + "/telegram/webhook" if cfg.transport == "webhook" else ""
        if url != expected:
            raise SystemExit("Telegram qabul rejimi yoki webhook manzili mos emas.")
        print("Bot tayyor · @" + me["username"])
        page, _ = Market(cfg).catalog()
        print(f"Katalog javob berdi · birinchi sahifada {len(page)} mos sovg‘a.")
        print("Tranzaksiya va profil ruxsatlari tekshirilmadi.")
    except Problem as e:
        raise SystemExit(str(e)) from None


if __name__ == "__main__":
    main()
