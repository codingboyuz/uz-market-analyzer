"""Markaziy bank valyuta kurslari (ochiq JSON)."""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal

import httpx
from pydantic import BaseModel, field_validator

from uzma.config import Settings, get_settings
from uzma.models.schemas import to_decimal

log = logging.getLogger(__name__)

CBU_URL = "https://cbu.uz/uz/arkhiv-kursov-valyut/json/"
DEFAULT_CURRENCIES = ("USD", "EUR", "RUB", "CNY")


class CbuRate(BaseModel):
    Ccy: str
    Rate: Decimal
    Nominal: int = 1
    Date: date

    @field_validator("Rate", mode="before")
    @classmethod
    def _rate(cls, v):
        return to_decimal(v)

    @field_validator("Date", mode="before")
    @classmethod
    def _date(cls, v):
        if isinstance(v, str) and "." in v:  # 15.12.2026
            d, m, y = v.split(".")
            return date(int(y), int(m), int(d))
        return v


def fetch_rates(
    settings: Settings | None = None, transport: httpx.BaseTransport | None = None
) -> list[CbuRate]:
    settings = settings or get_settings()
    with httpx.Client(
        timeout=settings.http_timeout,
        headers={"User-Agent": settings.user_agent},
        transport=transport,
        follow_redirects=True,
    ) as http:
        resp = http.get(CBU_URL)
        resp.raise_for_status()
        data = resp.json()
    if not isinstance(data, list):
        raise ValueError("CBU javobi ro'yxat emas")
    out = []
    for row in data:
        if row.get("Ccy") in DEFAULT_CURRENCIES:
            try:
                out.append(CbuRate.model_validate(row))
            except Exception as e:  # noqa: BLE001
                log.warning("CBU yozuvi o'tkazib yuborildi: %s (%s)", row.get("Ccy"), e)
    return out


def fetch_rate_on(
    http: httpx.Client, currency: str, day: date
) -> CbuRate | None:
    """Arxiv: `.../json/{CCY}/{YYYY-MM-DD}/` — shu sanadagi rasmiy kurs (dam olishda oxirgisi)."""
    resp = http.get(f"{CBU_URL}{currency}/{day.isoformat()}/")
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, list) or not data:
        return None
    return CbuRate.model_validate(data[0])
