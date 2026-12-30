"""API javoblari uchun Pydantic sxemalar.

Sayt "test rejimida" — sxema o'zgarishi mumkin. Shuning uchun:
* sonlar string bo'lib kelsa ham xavfsiz `Decimal`ga o'giriladi;
* kutilmagan maydonlar logga yoziladi (bir marta), dastur yiqilmaydi.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from uzma.config import TASHKENT

log = logging.getLogger(__name__)
_seen_unknown: set[tuple[str, str]] = set()


def to_decimal(v: Any) -> Decimal | None:
    if v is None or v == "":
        return None
    if isinstance(v, Decimal):
        return v
    if isinstance(v, bool):
        raise ValueError("bool son emas")
    if isinstance(v, (int, float)):
        return Decimal(str(v))
    if isinstance(v, str):
        s = v.strip().replace(" ", "").replace(" ", "").replace(",", ".")
        try:
            return Decimal(s)
        except InvalidOperation as e:
            raise ValueError(f"son emas: {v!r}") from e
    raise ValueError(f"son emas: {v!r}")


class _Base(BaseModel):
    model_config = ConfigDict(extra="allow", str_strip_whitespace=True)

    def model_post_init(self, __context: Any) -> None:
        for key in self.model_extra or {}:
            marker = (type(self).__name__, key)
            if marker not in _seen_unknown:
                _seen_unknown.add(marker)
                log.info("Yangi/kutilmagan maydon %s.%s", *marker)


class TradeRecord(_Base):
    """`iuzse/trade-results/` yozuvi."""

    isin_code: str
    market_id: str
    board_id: str = ""
    ticker: str | None = None
    issuer_short_name: str | None = None
    issuer_full_name: str | None = None
    stock_type: str | None = None
    trade_datetime: datetime
    trade_price: Decimal
    trade_quantity: Decimal
    trading_value: Decimal | None = None

    @field_validator("trade_price", "trade_quantity", "trading_value", mode="before")
    @classmethod
    def _num(cls, v):
        return to_decimal(v)

    @field_validator("board_id", mode="before")
    @classmethod
    def _board(cls, v):
        return v or ""

    @property
    def local_dt(self) -> datetime:
        """API vaqti Toshkent vaqtida (tz'siz) keladi."""
        dt = self.trade_datetime
        return dt.replace(tzinfo=TASHKENT) if dt.tzinfo is None else dt.astimezone(TASHKENT)

    @property
    def trade_date(self) -> date:
        return self.local_dt.date()

    @property
    def value(self) -> Decimal:
        if self.trading_value is not None:
            return self.trading_value
        return self.trade_price * self.trade_quantity


class ScreenerRecord(_Base):
    """`iuzse/stock-screener/` yozuvi."""

    isin_code: str
    ticker: str | None = None
    issuer_short_name: str | None = None
    stock_type: str | None = None
    tin: str | None = None
    market_id: str | None = None
    board_id: str | None = None
    trade_price: Decimal | None = None
    trade_datetime: datetime | None = None

    @field_validator("trade_price", mode="before")
    @classmethod
    def _num(cls, v):
        return to_decimal(v)


def parse_many[T: BaseModel](model: type[T], rows: list[dict[str, Any]]) -> tuple[list[T], int]:
    """Yaroqli yozuvlarni qaytaradi; yaroqsizlari logga yoziladi va sanaladi."""
    ok: list[T] = []
    bad = 0
    for row in rows:
        try:
            ok.append(model.model_validate(row))
        except ValidationError as e:
            bad += 1
            if bad <= 3:
                log.warning("%s validatsiyadan o'tmadi: %s | %s", model.__name__, e.errors()[:2], row)
    if bad:
        log.warning("%s: %d ta yaroqsiz yozuv o'tkazib yuborildi", model.__name__, bad)
    return ok, bad
