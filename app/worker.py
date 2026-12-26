import time
from threading import Thread

from . import categories, feed
from .bot import monitor
from .config import Settings
from .provider import Market
from .store import Store
from .telegram import Telegram

if __name__ == "__main__":
    cfg = Settings()
    cfg.check()
    if cfg.mode != "live":
        raise SystemExit("Ishchi faqat live rejimda kerak.")
    db, market, tg = Store(cfg), Market(cfg), Telegram(cfg)
    for category in categories.CATEGORIES:
        Thread(target=feed.run, args=(db, market, category), daemon=True).start()
    while True:
        monitor(db, market, tg)
        time.sleep(20)
