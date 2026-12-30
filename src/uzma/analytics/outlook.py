"""Tavsiyalar bo'limi (TAJRIBA): o'sib borayotgan aksiyalar va usullarning o'tmishdagi halol tekshiruvi.

Bu "sotib oling" ro'yxati emas. Har bir ro'yxat yonida shu usul o'tmishda qanchalik ishlagani
ko'rsatiladi, foydalanuvchi qarorni raqamlarga qarab o'zi qiladi.

* trend_table: har bir likvid aksiya uchun oxirgi oy trendi va uning barqarorligi (R²).
* evaluate_forecasts: `forecast()` modelining o'zi o'tmishda (walk-forward) qanchalik to'g'ri chiqqani:
  yo'nalish aniqligi, 80% oraliq qamrovi, "doim oshadi" baseline bilan solishtirish.
* momentum_persistence: "o'tgan oy eng ko'p o'sganlar keyingi oyda ham bozordan yaxshi bo'lganmi?"
  (komissiya bilan, kirish signaldan keyingi sessiyada — look-ahead yo'q).
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from uzma.analytics.forecast import backtest, horizon_steps

MONTH = 21  # savdo sessiyasi ~ 1 oy
STEADY_R2 = 0.5  # trend "barqaror" hisoblanadigan chegara
MIN_TREND_SHARE = 0.6  # oxirgi oydagi bozor sessiyalarining kamida 60% ida savdo bo'lsin
MIN_TREND_POINTS = 8


def _fit(logs: np.ndarray) -> tuple[float, float]:
    """Log narxga chiziqli moslik: (davr bo'yicha moslashtirilgan o'zgarish, R²)."""
    n = len(logs)
    x = np.arange(n, dtype=float)
    slope, intercept = np.polyfit(x, logs, 1)
    fitted = slope * x + intercept
    ss_res = float(((logs - fitted) ** 2).sum())
    ss_tot = float(((logs - logs.mean()) ** 2).sum())
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    return math.expm1(slope * (n - 1)), max(0.0, r2)


def trend_table(bars: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    """isin, trend_1m (moslashtirilgan oylik o'zgarish), trend_r2, up_days_1m, trend_points, steady."""
    start = as_of - pd.Timedelta(days=30)
    t = bars[bars["traded"] & bars["close"].gt(0) & (bars["date"] > start) & (bars["date"] <= as_of)]
    need = max(MIN_TREND_POINTS, int(math.ceil(t["date"].nunique() * MIN_TREND_SHARE)))
    rows = []
    for isin, g in t.sort_values("date").groupby("isin"):
        logs = np.log(g["close"].to_numpy(float))
        if len(logs) < need:
            rows.append({"isin": isin, "trend_points": len(logs)})
            continue
        chg, r2 = _fit(logs)
        rows.append({"isin": isin, "trend_1m": chg, "trend_r2": r2,
                     "up_days_1m": float((np.diff(logs) > 0).mean()), "trend_points": len(logs)})
    df = pd.DataFrame(rows, columns=["isin", "trend_1m", "trend_r2", "up_days_1m", "trend_points"])
    df["steady"] = df["trend_1m"].gt(0) & df["trend_r2"].ge(STEADY_R2)
    # barqaror o'sish balli: o'sish × barqarorlik (shovqinli sakrash emas, bir tekis o'sish yuqori)
    df["growth_score"] = df["trend_1m"] * df["trend_r2"]
    return df


def evaluate_one(closes: np.ndarray, horizon: int = 20, traded_share: float = 1.0) -> dict:
    """Bitta qog'oz uchun `forecast()` modelini o'tmishda sinash (faqat t gacha ma'lumot).
    Gorizont bozor sessiyalarida: savdo har kuni bo'lmasa, shuncha ulushdagi savdolar."""
    closes = closes[closes > 0]
    return backtest(np.log(closes), horizon_steps(horizon, traded_share))


def evaluate_forecasts(bars: pd.DataFrame, isins: list[str], horizon: int = 20) -> dict:
    """Barcha likvid qog'ozlar bo'yicha jamlangan halol tekshiruv."""
    traded = bars[bars["traded"] & bars["close"].gt(0)].sort_values("date")
    per: dict[str, dict] = {}
    agg = {"samples": 0, "directional": 0, "direction_hits": 0, "always_up_hits": 0, "inside_band": 0}
    all_sessions = np.sort(traded["date"].unique())
    for isin, g in traded[traded["isin"].isin(isins)].groupby("isin"):
        span = np.searchsorted(all_sessions, g["date"].max(), side="right") - np.searchsorted(
            all_sessions, g["date"].min())
        r = evaluate_one(g["close"].to_numpy(float), horizon, len(g) / max(span, 1))
        if not r["samples"]:
            continue
        per[isin] = r
        for k in agg:
            agg[k] += r[k]
    n, d = agg["samples"], agg["directional"]
    return {
        "horizon": horizon,
        "samples": n,
        "stocks": len(per),
        "direction_accuracy": agg["direction_hits"] / d if d else None,
        "always_up_accuracy": agg["always_up_hits"] / d if d else None,
        "band_coverage": agg["inside_band"] / n if n else None,  # 80% bo'lishi kerak
        "per_stock": {k: {"samples": v["samples"],
                          "direction_accuracy": (v["direction_hits"] / v["directional"]
                                                 if v["directional"] else None),
                          "band_coverage": v["inside_band"] / v["samples"]} for k, v in per.items()},
    }


def momentum_persistence(bars: pd.DataFrame, names: dict[str, str], commission: float = 0.003,
                         top_share: float = 0.2, min_traded_share: float = 0.6) -> dict:
    """Har oy (21 sessiya): o'tgan oyda eng ko'p o'sgan top-20% -> keyingi oy natijasi vs barcha
    likvid aksiyalar o'rtachasi. Kirish signal kunidan keyingi sessiya narxida, komissiya 2 tomonga."""
    t = bars[bars["traded"] & bars["close"].gt(0)]
    if t.empty:
        return {"periods": []}
    close = t.pivot_table(index="date", columns="isin", values="close", aggfunc="last").sort_index()
    traded = close.notna()
    p = close.ffill()
    share = traded.rolling(63, min_periods=63).mean()
    periods = []
    for i in range(63, len(p) - 1 - MONTH, MONTH):
        ok = traded.iloc[i] & share.iloc[i].ge(min_traded_share) & p.iloc[i - MONTH].gt(0)
        cols = ok[ok].index
        if len(cols) < 10:
            continue
        past = np.log(p.iloc[i][cols] / p.iloc[i - MONTH][cols])
        fut = p.iloc[i + 1 + MONTH][cols] / p.iloc[i + 1][cols] - 1
        k = max(3, int(round(len(cols) * top_share)))
        top = past.sort_values(ascending=False).index[:k]
        cost = (1 - commission) ** 2 - 1
        periods.append({
            "date": p.index[i].date().isoformat(),
            "exit": p.index[i + 1 + MONTH].date().isoformat(),
            "top_return": float((1 + fut[top].mean()) * (1 + cost) - 1),
            "market_return": float(fut.mean()),
            "top": [names.get(x, x) for x in top],
            "universe": int(len(cols)),
        })
    if not periods:
        return {"periods": []}
    for x in periods:  # stress: komissiya 2 barobar (slippage o'rniga)
        gross = (1 + x["top_return"]) / (1 + cost) - 1
        x["top_return_stress"] = float((1 + gross) * ((1 - 2 * commission) ** 2) - 1)
    top_r = np.array([x["top_return"] for x in periods])
    mkt_r = np.array([x["market_return"] for x in periods])
    stress = np.array([x["top_return_stress"] for x in periods])
    years: dict[str, list[tuple[float, float]]] = {}
    for x in periods:
        years.setdefault(x["date"][:4], []).append((x["top_return"], x["market_return"]))
    by_year = [{"year": y, "periods": len(v),
                "top": float(np.prod([1 + a for a, _ in v]) - 1),
                "market": float(np.prod([1 + b for _, b in v]) - 1)} for y, v in sorted(years.items())]
    summary = {
        "periods": periods,
        "n": len(periods),
        "avg_top": float(top_r.mean()),
        "avg_market": float(mkt_r.mean()),
        "median_top": float(np.median(top_r)),
        "median_market": float(np.median(mkt_r)),
        "avg_top_stress": float(stress.mean()),
        "beat_share": float((top_r > mkt_r).mean()),
        "top_total": float(np.prod(1 + top_r) - 1),
        "market_total": float(np.prod(1 + mkt_r) - 1),
        "by_year": by_year,
        "commission": commission,
        "top_share": top_share,
    }
    summary["verdict"] = momentum_verdict(summary)
    return summary


MIN_PERIODS = 24  # kamida 2 yillik oylik kuzatuv


def momentum_verdict(m: dict) -> dict:
    """Halol xulosa: usul ishonchli ishlaganmi? Barcha shartlar bajarilishi kerak."""
    reasons = []
    if m["n"] < MIN_PERIODS:
        reasons.append(f"kuzatuv kam: {m['n']} oy (kamida {MIN_PERIODS} kerak)")
    if m["avg_top_stress"] <= m["avg_market"]:
        reasons.append("komissiya 2 barobar bo'lsa o'rtacha natija bozordan yaxshi emas")
    if m["median_top"] <= m["median_market"]:
        reasons.append("median (odatiy oy) bo'yicha bozordan yaxshi emas")
    if m["beat_share"] < 0.55:
        reasons.append(f"oylarning atigi {m['beat_share']:.0%} ida bozordan yaxshi (≥55% kerak)")
    worse_years = [y["year"] for y in m["by_year"] if y["periods"] >= 6 and y["top"] < y["market"]]
    if worse_years:
        reasons.append("bozordan yomon yillar: " + ", ".join(worse_years))
    useful = not reasons
    text = ("O'tgan oy o'sganlar keyingi oyda ham bozordan yaxshi natija bergan (barcha tekshiruvlar o'tdi). "
            "Bu kelajakda ham shunday bo'lishini kafolatlamaydi." if useful else
            "O'tgan oy eng ko'p o'sganlarni tanlash bu bozorda ishonchli foyda bermagan: "
            + "; ".join(reasons) + ".")
    return {"useful": useful, "reasons": reasons, "text": text}


def _wide(bars: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    t = bars[bars["traded"] & bars["close"].gt(0)]
    close = t.pivot_table(index="date", columns="isin", values="close", aggfunc="last").sort_index()
    return close, close.notna()


RS_WEIGHTS = {MONTH: 0.4, 3 * MONTH: 0.3, 6 * MONTH: 0.3}


def relative_strength(bars: pd.DataFrame, isins: list[str]) -> pd.DataFrame:
    """Nisbiy kuch: 1/3/6 oylik o'sish (vazn 40/30/30) — boshqa likvid aksiyalarga nisbatan
    foizlik daraja (0–100). Faqat yetarli tarixi bor qog'ozlar. Bu xarid signali emas."""
    close, traded = _wide(bars)
    close = close.reindex(columns=[c for c in isins if c in close.columns])
    if close.empty:
        return pd.DataFrame(columns=["isin", "rs_rank", "ret_3m", "ret_6m"])
    p = close.ffill()
    out = pd.DataFrame(index=close.columns)
    score = pd.Series(0.0, index=close.columns)
    wsum = pd.Series(0.0, index=close.columns)
    for n, w in RS_WEIGHTS.items():
        if len(p) <= n:
            continue
        r = p.iloc[-1] / p.iloc[-1 - n] - 1
        ok = r.notna() & traded.iloc[-n:].mean().ge(0.5)
        out[f"ret_{n}"] = r.where(ok)
        score = score.add((r.rank(pct=True) * w).where(ok), fill_value=0)
        wsum = wsum.add(pd.Series(w, index=close.columns).where(ok), fill_value=0)
    out["rs_rank"] = (score / wsum.replace(0, np.nan)).rank(pct=True) * 100
    out = out.rename(columns={f"ret_{3 * MONTH}": "ret_3m", f"ret_{6 * MONTH}": "ret_6m"})
    for c in ("ret_3m", "ret_6m"):
        if c not in out:
            out[c] = np.nan
    return out.reset_index(names="isin")[["isin", "rs_rank", "ret_3m", "ret_6m"]]


def market_breadth(bars: pd.DataFrame, sessions: int = 250, min_traded_share: float = 0.6) -> dict:
    """Bozor kengligi: har sessiyada likvid aksiyalarning necha foizi o'z 50 kunlik o'rtacha
    narxidan yuqorida. 8 kunlik silliqlangan qiymat va tarixdagi o'rni (percentile)."""
    close, traded = _wide(bars)
    if len(close) < 60:
        return {"series": []}
    p = close.ffill()
    sma = p.rolling(50, min_periods=40).mean()
    liquid = traded.rolling(63, min_periods=40).mean().ge(min_traded_share)
    above = (p > sma) & liquid & sma.notna()
    n = (liquid & sma.notna()).sum(axis=1)
    share = (above.sum(axis=1) / n.replace(0, np.nan)).dropna()
    if share.empty:
        return {"series": []}
    ma8 = share.rolling(8, min_periods=4).mean().dropna()  # NaN JSON'ga aylanmaydi (API 500)
    if ma8.empty:
        return {"series": []}
    tail = share.reindex(ma8.index).tail(sessions)
    cur = float(ma8.iloc[-1])
    return {
        "series": [{"date": d.date().isoformat(), "share": float(v), "ma8": float(ma8.loc[d])}
                   for d, v in tail.items()],
        "current": cur,
        "percentile": float((ma8 <= cur).mean()),  # tarixdagi o'rni (0–1)
        "stocks": int(n.iloc[-1]),
    }
