"""Mezonlar bo'yicha reyting. Bu TAVSIYA EMAS: faqat ochiq formula bo'yicha tartiblash.

Har bir mezon 0–100 foizlik daraja (percentile) sifatida hisoblanadi, faqat yetarlicha likvid
qog'ozlar orasida (oxirgi 30 sessiyaning kamida yarmida savdo bo'lgan).
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

MIN_TRADED_SHARE = 0.5

CRITERIA = {
    # kalit: (vazn, nomi, izoh)
    "liquidity": (0.35, "Likvidlik",
                  "O'rtacha kunlik savdo hajmi qancha katta bo'lsa, ball shuncha yuqori."),
    "trend": (0.25, "Trend",
              "Oxirgi yil (yo'q bo'lsa oy yoki hafta) narx o'zgarishi. "
              "O'tgan o'sish kelajakni kafolatlamaydi."),
    "stability": (0.20, "Barqarorlik",
                  "Volatillik past bo'lsa ball yuqori (narx kamroq tebranadi)."),
    "drawdown": (0.20, "Tushishga chidamlilik",
                 "Oxirgi yildagi maksimal tushish kichik bo'lsa ball yuqori."),
}


def _rank(s: pd.Series, ascending: bool = True) -> pd.Series:
    r = s.rank(pct=True, ascending=ascending) * 100
    return r.fillna(50.0)  # ma'lumot yo'q -> neytral


def score(metrics: pd.DataFrame) -> pd.DataFrame:
    m = metrics.copy()
    m["eligible"] = (m["traded_share_30"] >= MIN_TRADED_SHARE) & (m["avg_daily_value_30"] > 0)
    e = m[m["eligible"]].copy()
    if e.empty:
        for k in CRITERIA:
            m[f"score_{k}"] = np.nan
        m["score"] = np.nan
        return m
    # eng uzun mavjud davr: 1 yil -> 1 oy -> 1 hafta
    trend = e["chg_1y"]
    for col in ("chg_1m", "chg_1w"):
        if col in e:
            trend = trend.fillna(e[col])
    e["score_liquidity"] = _rank(np.log1p(e["avg_daily_value_30"]))
    e["score_trend"] = _rank(trend)
    e["score_stability"] = _rank(e["volatility_1y"], ascending=False)
    e["score_drawdown"] = _rank(e["max_drawdown_1y"])  # -0.1 > -0.5 -> yuqori
    e["score"] = sum(w * e[f"score_{k}"] for k, (w, _, _) in CRITERIA.items())
    cols = [f"score_{k}" for k in CRITERIA] + ["score"]
    return m.join(e[cols])


# --- Filtrlar (screener) -------------------------------------------------------------------
# Foydalanuvchi qulayligi uchun qisqa nomlar. Foizli maydonlar ulushda: 10% = 0.1.
FILTER_ALIASES = {
    "dy": "dividend_yield", "div": "dividend_yield", "pe": "pe", "pb": "pb", "roe": "roe",
    "de": "debt_to_equity", "liq": "avg_daily_value_30", "share": "traded_share_30",
    "vol": "volatility_1y", "growth": "earnings_growth_yoy", "cap": "market_cap",
}
_OPS = {">=": "__ge__", "<=": "__le__", ">": "__gt__", "<": "__lt__", "=": "__eq__"}
_RX = re.compile(r"^\s*([a-z_0-9]+)\s*(>=|<=|>|<|=)\s*(-?(?:[0-9]+\.?[0-9]*|\.[0-9]+))\s*(%?)\s*$")


class FilterError(ValueError):
    pass


def parse_filter(expr: str) -> tuple[str, str, float]:
    """'dy>10%' -> ('dividend_yield', '__gt__', 0.1)."""
    m = _RX.match(expr.lower())
    if not m:
        raise FilterError(f"Filtr tushunilmadi: {expr!r} (misol: dy>10%, pe<8, liq>=50000000)")
    field, op, value, percent = m.groups()
    field = FILTER_ALIASES.get(field, field)
    v = float(value) / 100 if percent else float(value)
    return field, _OPS[op], v


def apply_filters(df: pd.DataFrame, exprs: list[str]) -> pd.DataFrame:
    out = df
    for expr in exprs:
        field, op, v = parse_filter(expr)
        if field not in out.columns:
            raise FilterError(f"Noma'lum maydon: {field}. Mavjud: {', '.join(sorted(FILTER_ALIASES))}")
        col = pd.to_numeric(out[field], errors="coerce")
        out = out[getattr(col, op)(v).fillna(False)]  # ma'lumot yo'q -> filtrdan o'tmaydi
    return out
