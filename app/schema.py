"""Public REST models shared by API validation and OpenAPI clients."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Method = Literal["stars", "payme", "click"]
Currency = Literal["UZS", "XTR"]


class Gift(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(description="Marketapp NFT manzili yoki namuna identifikatori")
    source: Literal["sample", "marketapp"]
    name: str
    gift_type: str
    serial: str
    model: str | None
    backdrop: str | None
    pattern: str | None
    symbol: str | None = Field(description="pattern bilan bir xil qiymat")
    attributes: list[dict] = Field(default_factory=list)
    daily_uzs: int | None = None
    sellable: bool = False
    daily_xtr: int
    min: int
    max: int
    image: str
    telegram_url: str | None


class ListedGift(Gift):
    busy: bool


class Catalog(BaseModel):
    items: list[ListedGift]
    cursor: str | None
    facets: dict[str, list[str]]


class Amount(BaseModel):
    currency: Currency
    days: int
    daily: int
    subtotal: int
    discount_percent: int
    discount: int
    fee: int
    total: int


class Quote(BaseModel):
    item: str
    methods: list[Method]
    prices: dict[Currency, Amount]


class Order(BaseModel):
    id: str
    gift: dict
    days: int
    total: int
    status: str
    created: int
    expires: int
    end: int | None
    method: Method
    currency: Currency
    breakdown: Amount | None
    invoice: str | None
    slug: str | None
