import os
import re
from dataclasses import dataclass, field
from pathlib import Path

WEB = Path(__file__).parent / "web"
DAY = 86400


@dataclass(frozen=True)
class Settings:
    mode: str = field(default_factory=lambda: os.getenv("MODE", ""))
    transport: str = field(
        default_factory=lambda: os.getenv("BOT_TRANSPORT", "polling")
    )
    webhook_secret: str = field(
        default_factory=lambda: os.getenv("TELEGRAM_WEBHOOK_SECRET", ""), repr=False
    )
    db: str = os.getenv("DB_FILE", "data/gifty.sqlite3")
    token: str = field(default=os.getenv("BOT_TOKEN", ""), repr=False)
    url: str = os.getenv("APP_URL", "").rstrip("/")
    provider: str = field(default=os.getenv("MARKETAPP_TOKEN", ""), repr=False)
    ton_token: str = field(default=os.getenv("TONAPI_TOKEN", ""), repr=False)
    admin: int = int(os.getenv("ADMIN_ID", "0"))
    wallet: str = os.getenv("OPERATOR_WALLET", "")
    support: str = os.getenv("SUPPORT_USERNAME", "")
    rate: int = int(os.getenv("STARS_PER_TON", "0"))
    fee: int = int(os.getenv("FEE_STARS", "0"))
    overhead: int = int(os.getenv("MAX_EXTRA_NANO", "0"))
    sales: bool = os.getenv("ENABLE_SALES", "no") == "yes"
    allow_sellable: bool = os.getenv("ALLOW_SELLABLE", "no") == "yes"
    telegram_test: bool = os.getenv("TELEGRAM_TEST", "no") == "yes"
    namespace: str = os.getenv("CUSTOMER_PREFIX", "gifty")

    pilot: str = os.getenv("PILOT_IDS", "")
    max_nano: int = int(os.getenv("MAX_RENT_NANO", "0"))

    uzs_rate: int = int(os.getenv("UZS_PER_TON", "0"))
    fee_uzs: int = int(os.getenv("FEE_UZS", "0"))
    web_url: str = os.getenv("WEB_URL", "").rstrip("/")
    client_id: str = os.getenv("TELEGRAM_CLIENT_ID", "")
    click_id: str = os.getenv("CLICK_MERCHANT_ID", "")
    click_service: str = os.getenv("CLICK_SERVICE_ID", "")
    click_secret: str = field(default=os.getenv("CLICK_SECRET", ""), repr=False)
    payme_id: str = os.getenv("PAYME_MERCHANT_ID", "")
    payme_key: str = field(default=os.getenv("PAYME_KEY", ""), repr=False)
    payme_login: str = os.getenv("PAYME_LOGIN", "Paycom")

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
        if not (
            self.provider.strip()
            and self.token.strip()
            and re.fullmatch(r"https://[a-z0-9.-]+", self.url)
            and type(self.admin) is int
            and 0 < self.admin < 2**53
            and 0 < self.rate <= 1000000
            and 0 < self.uzs_rate <= 1000000000
            and 0 <= self.fee_uzs <= 100000000
            and (
                not self.web_url
                or (
                    re.fullmatch(r"https://[a-z0-9.-]+", self.web_url)
                    and self.web_url != self.url
                    and self.client_id.isdigit()
                    and self.gateways()
                )
            )
            and 0 <= self.fee <= 10000
            and self.overhead > 0
            and self.max_nano > 0
            and (
                self.pilot in ("", "*") or re.fullmatch(r"[0-9]+(,[0-9]+)*", self.pilot)
            )
            and re.fullmatch(r"0:[A-Fa-f0-9]{64}", self.wallet)
            and re.fullmatch(r"[a-zA-Z0-9_]{5,32}", self.support)
            and re.fullmatch(r"[A-Za-z0-9_-]{1,24}", self.namespace)
        ):
            raise ValueError("Live sozlamalarini .env.example bo‘yicha tekshiring")
