"""Bozor ko'rsatkichlari: o'zgarish, likvidlik, volatillik, drawdown, SMA, RSI.

Muhim: narx qatorlari faqat **savdo bo'lgan kunlar** bo'yicha olinadi. Savdo bo'lmagan kunlar
"narx o'zgarmadi" deb to'ldirilmaydi; ular faqat likvidlik (savdo kunlari ulushi) uchun sanaladi.
"""

from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd

LIQ_WINDOW = 30          # oxirgi 30 savdo sessiyasi
MIN_RETURNS_RELIABLE = 60  # volatillik ishonchli bo'lishi uchun kamida 60 ta kunlik daromad
TRADING_DAYS = 252

METRIC_COLUMNS = [
    "isin", "last_close", "last_trade_date", "days_since_trade", "chg_1d", "chg_1w", "chg_1m",
    "chg_1y", "avg_daily_value_30", "traded_share_30", "trades_count_30", "volatility_1y",
    "vol_observations", "vol_reliable", "max_drawdown_1y", "sma20", "sma50", "sma200", "rsi14",
]


def rsi(closes: pd.Series, period: int = 14) -> float:
    """Wilder RSI. Ma'lumot yetarli bo'lmasa NaN."""
    if len(closes) <= period:
        return math.nan
    delta = closes.diff().dropna()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    g, lo = gain.iloc[-1], loss.iloc[-1]
    if lo == 0:
        return 100.0 if g > 0 else 50.0
    return float(100 - 100 / (1 + g / lo))


def max_drawdown(closes: pd.Series) -> float:
    if closes.empty:
        return math.nan
    peak = closes.cummax()
    return float((closes / peak - 1).min())


def _pct(new: float, old: float | None) -> float:
    if old is None or not old or pd.isna(old):
        return math.nan
    return new / old - 1


def _chg(last: float, t: pd.DataFrame, sessions: list | None, day: pd.Timestamp,
         max_stale_days: int) -> float:
    """Oxirgi narx vs `day` dagi (yoki undan oldingi eng yaqin) savdo narxi. Shu qog'ozning
    solishtirish narxi `max_stale_days` dan eski bo'lsa (oylab savdo bo'lmagan) — NaN:
    aks holda oylik o'zgarish aslida yillik bo'lib qoladi."""
    if not _covered(sessions, day):
        return math.nan
    ref = _close_at_or_before(t, day)
    if ref is None or (day - ref[0]).days > max_stale_days:
        return math.nan
    return _pct(last, ref[1])


def _close_at_or_before(t: pd.DataFrame, day: pd.Timestamp) -> tuple[pd.Timestamp, float] | None:
    s = t.loc[t["date"] <= day]
    return (s["date"].iloc[-1], float(s["close"].iloc[-1])) if not s.empty else None


REF_GAP_DAYS = 10  # solishtirish sanasidan oldin shuncha kun ichida bozor sessiyasi bo'lishi shart


def _covered(sessions: list | None, day: pd.Timestamp) -> bool:
    """Bazada `day` atrofida bozor ma'lumoti bormi (tarixda bo'shliq emasmi)?
    Bo'shliq bo'lsa, eski narx bilan solishtirish noto'g'ri o'zgarish beradi."""
    if not sessions:
        return True
    i = np.searchsorted(np.asarray(sessions, dtype="datetime64[ns]"), np.datetime64(day), side="right")
    return i > 0 and (day - pd.Timestamp(sessions[i - 1])).days <= REF_GAP_DAYS


def security_metrics(g: pd.DataFrame, sessions_30: list, as_of: pd.Timestamp,
                     sessions: list | None = None) -> dict | None:
    g = g.sort_values("date")
    t = g[g["traded"] & g["close"].notna()]
    if t.empty:
        return None
    closes = t["close"].reset_index(drop=True)
    last = float(closes.iloc[-1])
    last_date = t["date"].iloc[-1]

    w30 = g[g["date"].isin(sessions_30)]
    n_sessions = max(len(sessions_30), 1)

    t1y = t[t["date"] > as_of - pd.Timedelta(days=365)]
    rets = np.log(t1y["close"].astype(float)).diff().dropna()
    # daromadlar ketma-ket SAVDOLAR orasida: yiliga ~252 emas, shu qog'ozning savdo kunlari soni
    # bo'yicha yillashtiriladi (aks holda kam savdo qilinadigan qog'oz volatilligi oshib ketadi)
    obs_per_year = TRADING_DAYS
    if sessions:
        s1y = sum(1 for d in sessions if as_of - pd.Timedelta(days=365) < pd.Timestamp(d) <= as_of)
        if s1y >= 20:
            obs_per_year = TRADING_DAYS * min(1.0, len(t1y) / s1y)
    vol = float(rets.std(ddof=1) * math.sqrt(obs_per_year)) if len(rets) >= 10 else math.nan

    def sma(n: int) -> float:
        return float(closes.iloc[-n:].mean()) if len(closes) >= n else math.nan

    return {
        "isin": g["isin"].iloc[0],
        "last_close": last,
        "last_trade_date": last_date.date(),
        "days_since_trade": int((as_of - last_date).days),
        # kunlik o'zgarish: oldingi SAVDO kuniga nisbatan
        "chg_1d": _pct(last, float(closes.iloc[-2]) if len(closes) > 1 else None),
        "chg_1w": _chg(last, t, sessions, as_of - pd.Timedelta(days=7), 10),
        "chg_1m": _chg(last, t, sessions, as_of - pd.Timedelta(days=30), 21),
        "chg_1y": _chg(last, t, sessions, as_of - pd.Timedelta(days=365), 60),
        "avg_daily_value_30": float(w30["value"].sum()) / n_sessions,
        "traded_share_30": float(w30["traded"].sum()) / n_sessions,
        "trades_count_30": int(w30["trades_count"].sum()),
        "volatility_1y": vol,
        "vol_observations": int(len(rets)),
        "vol_reliable": bool(len(rets) >= MIN_RETURNS_RELIABLE),
        "max_drawdown_1y": max_drawdown(t1y["close"].astype(float).reset_index(drop=True)),
        "sma20": sma(20),
        "sma50": sma(50),
        "sma200": sma(200),
        "rsi14": rsi(closes),
    }


def compute_metrics(bars: pd.DataFrame, as_of: date | None = None) -> pd.DataFrame:
    """`bars`: isin, date, close, value, trades_count, traded ustunlari bilan."""
    if bars.empty:
        return pd.DataFrame(columns=METRIC_COLUMNS)
    bars = bars.copy()
    bars["date"] = pd.to_datetime(bars["date"])
    as_of_ts = pd.Timestamp(as_of) if as_of else bars["date"].max()
    bars = bars[bars["date"] <= as_of_ts]
    sessions = sorted(bars.loc[bars["traded"], "date"].unique())
    sessions_30 = sessions[-LIQ_WINDOW:]
    rows = [
        m for _, g in bars.groupby("isin", sort=False)
        if (m := security_metrics(g, sessions_30, as_of_ts, sessions)) is not None
    ]
    return pd.DataFrame(rows, columns=METRIC_COLUMNS)


def top_liquid(metrics: pd.DataFrame, n: int = 20) -> pd.DataFrame:
    """Eng likvid N ta qog'oz: oxirgi 30 sessiyadagi o'rtacha kunlik savdo hajmi (so'm) bo'yicha."""
    m = metrics[metrics["avg_daily_value_30"] > 0]
    return (m.sort_values(["avg_daily_value_30", "traded_share_30"], ascending=False)
             .head(n).reset_index(drop=True))
