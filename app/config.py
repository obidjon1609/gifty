import os
import re
from dataclasses import dataclass, field
from pathlib import Path

WEB = Path(__file__).parent / "web"
DAY = 86400


def _text(name, default="", *, secret=False):
    # Read at Settings construction so startup and preflight see the same environment.
    return field(default_factory=lambda: os.getenv(name, default), repr=not secret)


def _integer(name):
    def read():
        try:
            return int(os.getenv(name, "0"))
        except ValueError:
            # int() errors otherwise include the raw input in the traceback.
            raise ValueError(
                f"GIFTY_CONFIG | {name} butun son bo‘lishi kerak"
            ) from None

    return field(default_factory=read)


def _origin(value):
    value = value.strip().lower().rstrip("/")
    if re.fullmatch(r"[a-z0-9-]+\.up\.railway\.app", value):
        return "https://" + value
    return value


@dataclass(frozen=True)
class Settings:
    mode: str = _text("MODE")
    transport: str = _text("BOT_TRANSPORT", "polling")
    webhook_secret: str = _text("TELEGRAM_WEBHOOK_SECRET", secret=True)
    db: str = _text("DB_FILE", "data/gifty.sqlite3")
    token: str = _text("BOT_TOKEN", secret=True)
    url: str = _text("APP_URL")
    provider: str = _text("MARKETAPP_TOKEN", secret=True)
    ton_token: str = _text("TONAPI_TOKEN", secret=True)
    admin: int = _integer("ADMIN_ID")
    wallet: str = _text("OPERATOR_WALLET")
    support: str = _text("SUPPORT_USERNAME")
    rate: int = _integer("STARS_PER_TON")
    fee: int = _integer("FEE_STARS")
    overhead: int = _integer("MAX_EXTRA_NANO")
    sales: bool = field(default_factory=lambda: os.getenv("ENABLE_SALES") == "yes")
    allow_sellable: bool = field(
        default_factory=lambda: os.getenv("ALLOW_SELLABLE") == "yes"
    )
    telegram_test: bool = field(
        default_factory=lambda: os.getenv("TELEGRAM_TEST") == "yes"
    )
    namespace: str = _text("CUSTOMER_PREFIX", "gifty")
    pilot: str = _text("PILOT_IDS")
    max_nano: int = _integer("MAX_RENT_NANO")

    uzs_rate: int = _integer("UZS_PER_TON")
    fee_uzs: int = _integer("FEE_UZS")
    web_url: str = _text("WEB_URL")
    client_id: str = _text("TELEGRAM_CLIENT_ID")
    click_id: str = _text("CLICK_MERCHANT_ID")
    click_service: str = _text("CLICK_SERVICE_ID")
    click_secret: str = _text("CLICK_SECRET", secret=True)
    payme_id: str = _text("PAYME_MERCHANT_ID")
    payme_key: str = _text("PAYME_KEY", secret=True)
    payme_login: str = _text("PAYME_LOGIN", "Paycom")

    def __post_init__(self):
        # Both the bot and Mini App add the @ when displaying the username.
        object.__setattr__(self, "support", self.support.strip().removeprefix("@"))
        # A pasted space, newline or quote would make Telegram reject the token.
        object.__setattr__(self, "token", self.token.strip().strip("\"'").strip())
        object.__setattr__(self, "url", _origin(self.url))
        object.__setattr__(self, "web_url", _origin(self.web_url))
        object.__setattr__(self, "wallet", self.wallet.strip())
        if re.fullmatch(r" *[0-9]+ *(, *[0-9]+ *)*", self.pilot):
            object.__setattr__(self, "pilot", self.pilot.replace(" ", ""))

    def gateways(self):
        if self.mode == "demo":
            return ["click", "payme", "stars"]
        if not self.web_url:
            return []
        result = []
        if (
            self.click_id.isdigit()
            and self.click_service.isdigit()
            and self.click_secret
        ):
            result.append("click")
        if (
            re.fullmatch(r"[A-Za-z0-9_-]+", self.payme_id)
            and self.payme_key
            and self.payme_login
        ):
            result.append("payme")
        return result

    def can_buy(self, uid):
        return self.sales and (
            uid == self.admin or self.pilot == "*" or str(uid) in self.pilot.split(",")
        )

    def check(self):
        if self.transport not in ("polling", "webhook"):
            raise ValueError("BOT_TRANSPORT xato")
        if self.transport == "webhook":
            if (
                self.mode != "live"
                or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", self.webhook_secret)
                or self.webhook_secret in (self.token, self.provider)
                or len(set(self.webhook_secret)) < 8
            ):
                raise ValueError("Webhook himoyasi sozlanmagan")
        elif self.webhook_secret:
            raise ValueError("Polling va webhook alohida ishlaydi")
        for flag in ("DEV_BYPASS", "AUTH_BYPASS", "ALLOW_DEMO_AUTH", "DISABLE_AUTH"):
            if os.getenv(flag, "").strip().lower() not in (
                "",
                "0",
                "no",
                "false",
                "off",
            ):
                raise ValueError("Autentifikatsiyani o‘chirish taqiqlangan")
        if self.mode not in ("demo", "live"):
            raise ValueError("MODE=demo yoki live")
        if self.mode == "demo":
            if (
                os.getenv("APP_ENV", "local").lower() not in ("local", "test")
                or os.getenv("ENV", "local").lower()
                not in ("local", "test", "development")
                or os.getenv("ENVIRONMENT", "local").lower()
                not in ("local", "test", "development")
                or any(
                    (
                        self.sales,
                        self.admin,
                        self.url,
                        self.web_url,
                        self.wallet,
                        self.token,
                        self.ton_token,
                        self.provider,
                        self.payme_key,
                        self.click_secret,
                        self.telegram_test,
                    )
                )
            ):
                raise ValueError("Demo faqat lokal, tashqi sozlamalarsiz ishlaydi")
            return
        if self.telegram_test:
            raise ValueError(
                "Telegram test serveri faqat ajratilgan mock provayder bilan ishlaydi."
            )
        errors = []
        if not self.provider.strip():
            errors.append("MARKETAPP_TOKEN kerak")
        if not self.token.strip():
            errors.append("BOT_TOKEN kerak")
        if not re.fullmatch(r"https://[a-z0-9.-]+", self.url):
            errors.append("APP_URL (https://domen, yo‘lsiz)")
        if type(self.admin) is not int or not 0 < self.admin < 2**53:
            errors.append("ADMIN_ID (musbat Telegram ID)")
        if not 0 < self.rate <= 1000000:
            errors.append("STARS_PER_TON (1–1000000)")
        if not 0 < self.uzs_rate <= 1000000000:
            errors.append("UZS_PER_TON (1–1000000000)")
        if not 0 <= self.fee_uzs <= 100000000:
            errors.append("FEE_UZS (0–100000000)")
        if self.web_url:
            if (
                not re.fullmatch(r"https://[a-z0-9.-]+", self.web_url)
                or self.web_url == self.url
            ):
                errors.append("WEB_URL (APP_URL dan alohida HTTPS domen)")
            if not self.client_id.isdigit():
                errors.append("TELEGRAM_CLIENT_ID (WEB_URL uchun raqamli ID)")
            if not self.gateways():
                errors.append("WEB_URL uchun Click yoki Payme rekvizitlari kerak")
        if not 0 <= self.fee <= 10000:
            errors.append("FEE_STARS (0–10000)")
        if self.overhead <= 0:
            errors.append("MAX_EXTRA_NANO (musbat son)")
        if self.max_nano <= 0:
            errors.append("MAX_RENT_NANO (musbat son)")
        if self.pilot not in ("", "*") and not re.fullmatch(
            r"[0-9]+(,[0-9]+)*", self.pilot
        ):
            errors.append("PILOT_IDS (vergul bilan ajratilgan raqamli ID’lar)")
        if not re.fullmatch(r"0:[A-Fa-f0-9]{64}", self.wallet):
            errors.append("OPERATOR_WALLET (0: va 64 ta hex belgi)")
        if not re.fullmatch(r"[a-zA-Z0-9_]{5,32}", self.support):
            errors.append("SUPPORT_USERNAME (5–32 ta lotin harfi, raqam yoki _)")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,24}", self.namespace):
            errors.append("CUSTOMER_PREFIX (1–24 ta lotin harfi, raqam, _ yoki -)")
        if errors:
            raise ValueError("GIFTY_CONFIG | " + " | ".join(errors))
