"""Openinfo NSBU hisobotlarini (detail javobi) asosiy raqamlarga aylantirish.

Muhim: hisobotlardagi summalar MING SO'MDA. Bu yerda hammasi so'mga o'giriladi (x1000).
Tekshirilgan (2026-12-15): O'zbektelekom 2025 tushumi 10 512 797 471 -> 10,5 trln so'm;
Hamkorbank kapitali 6 704 709 904 = market-screener `total_equity` bilan bir xil.

Ikki shakl:
* `jsc` (aksiyadorlik jamiyatlari): qatorlar `tnum` kodi bilan. Balans: value1 = davr boshi,
  value2 = davr oxiri. Moliyaviy natijalar: value1/value2 = o'tgan yil (daromad/xarajat ustuni),
  value3/value4 = joriy yil.
* `bank`: `tnum` yo'q, qatorlar raqamli sarlavha bilan ("14. Итого активов"), bitta `value`.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from uzma.models.schemas import to_decimal

log = logging.getLogger(__name__)
UNIT = Decimal(1000)  # ming so'm -> so'm

# AJ shakli: tnum kodlari (balans 1-shakl, moliyaviy natijalar 2-shakl)
JSC_BALANCE = {"total_assets": "400", "equity": "480", "liabilities": "770", "charter_capital": "410"}
JSC_REVENUE, JSC_NET_PROFIT = "010", "270"

# Bank shakli: sarlavha boshidagi raqam + matn
BANK_BALANCE = {
    "total_assets": r"^14\.\s*итого активов",
    "liabilities": r"^25\.\s*итого обязательств$",
    "equity": r"^30\.\s*итого собственного капитала",
    "charter_capital": r"^26\.\s*уставный капитал",
}
BANK_NET_PROFIT = r"^11\.\s*чистая прибыль"
BANK_REVENUE_PARTS = ("итого процентных доходов", "итого беспроцентных доходов")


@dataclass
class ParsedReport:
    form: str
    period_end: date
    revenue: Decimal | None = None
    net_profit: Decimal | None = None
    prev_net_profit: Decimal | None = None
    total_assets: Decimal | None = None
    equity: Decimal | None = None
    liabilities: Decimal | None = None
    charter_capital: Decimal | None = None


def _num(v: Any) -> Decimal | None:
    try:
        d = to_decimal(v)
    except ValueError:
        return None
    return None if d is None else d * UNIT


def _norm(title: str | None) -> str:
    return re.sub(r"\s+", " ", (title or "").strip().lower())


def _by_tnum(rows: list[dict]) -> dict[str, dict]:
    return {str(r.get("tnum")).strip(): r for r in rows if r.get("tnum") and not r.get("is_title")}


def _income(row: dict | None, inc: str, exp: str) -> Decimal | None:
    """Daromad ustuni minus xarajat (zarar) ustuni."""
    if row is None:
        return None
    a, b = _num(row.get(inc)), _num(row.get(exp))
    if a is None and b is None:
        return None
    return (a or Decimal(0)) - (b or Decimal(0))


def parse_jsc(detail: dict, period_end: date) -> ParsedReport:
    bal = _by_tnum(detail.get("balance_sheet_report") or [])
    fin = _by_tnum(detail.get("financial_results_report") or [])
    rep = ParsedReport(form="jsc", period_end=period_end)
    for field, code in JSC_BALANCE.items():
        if code in bal:
            setattr(rep, field, _num(bal[code].get("value2")))
    rep.revenue = _income(fin.get(JSC_REVENUE), "value3", "value4")
    rep.net_profit = _income(fin.get(JSC_NET_PROFIT), "value3", "value4")
    rep.prev_net_profit = _income(fin.get(JSC_NET_PROFIT), "value1", "value2")
    return rep


def _find(rows: list[dict], pattern: str) -> Decimal | None:
    rx = re.compile(pattern)
    for r in rows:
        if rx.search(_norm(r.get("title"))):
            return _num(r.get("value"))
    return None


def parse_bank(detail: dict, period_end: date) -> ParsedReport:
    bal = detail.get("balance_sheet_report") or []
    fin = detail.get("financial_results_report") or []
    rep = ParsedReport(form="bank", period_end=period_end)
    for field, pattern in BANK_BALANCE.items():
        setattr(rep, field, _find(bal, pattern))
    rep.net_profit = _find(fin, BANK_NET_PROFIT)
    parts = [_find(fin, re.escape(p)) for p in BANK_REVENUE_PARTS]
    rep.revenue = sum(parts) if all(p is not None for p in parts) else None
    return rep


def parse_report(org_type: str, detail: dict) -> ParsedReport | None:
    raw = detail.get("reporting_year")
    try:
        period_end = date.fromisoformat(str(raw)[:10])
    except ValueError:
        log.warning("Hisobot %s: reporting_year noto'g'ri: %r", detail.get("id"), raw)
        return None
    if org_type == "jsc":
        rep = parse_jsc(detail, period_end)
    elif org_type == "bank":
        rep = parse_bank(detail, period_end)
    else:
        return None  # sug'urta va boshqa shakllar hali qo'llab-quvvatlanmaydi
    if rep.equity is None and rep.net_profit is None:
        log.warning("Hisobot %s (%s): asosiy qatorlar topilmadi", detail.get("id"), org_type)
        return None
    return rep
