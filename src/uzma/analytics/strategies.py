"""Mashhur aksiya strategiyalarini O'zbekiston bozorida halol sinash (TAJRIBA, maslahat emas).

G'oyalar va sinov qoidalari awesome-claude-trading (@RitOnchain, MIT kod + CC BY 4.0 matn,
https://github.com/RitOnchain/awesome-claude-trading) asosida, UZ bozoriga moslab qayta yozilgan:
* faqat sotib olish (UZ'da short sotuv yo'q), faqat likvid aksiyalar;
* signal oy oxiridagi sessiyada, kirish KEYINGI sessiya narxida (look-ahead yo'q);
* komissiya har ikki tomonga; stress: 2 barobar komissiya;
* oxirgi 30% oylar "hold-out" — natija faqat butun davrda emas, oxirgi qismda ham tekshiriladi;
* tasodifiy portfellar bilan solishtirish: xuddi shuncha aksiyani tasodifan tanlash qanday natija
  berardi (kichik bozorda omadni ajratish uchun eng muhim tekshiruv).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

MONTH = 21
WARMUP = 252           # 1 yillik tarix kerak (52 hafta, 12-1 momentum)
MIN_TRADED_SHARE = 0.6  # oxirgi 63 sessiyaning kamida 60% ida savdo
MIN_UNIVERSE = 10
TOP_SHARE = 0.3
HOLDOUT = 0.3
N_RANDOM = 1000
MIN_PERIODS = 24


@dataclass(frozen=True)
class Panel:
    price: pd.DataFrame    # oxirgi ma'lum narx (ffill), sana x isin
    traded: pd.DataFrame   # o'sha kuni savdo bo'lganmi
    share: pd.DataFrame    # 63 sessiyalik savdo kunlari ulushi
    vol: pd.DataFrame      # 252 sessiyalik kunlik log-daromad std (faqat savdo kunlari)
    high: pd.DataFrame     # 252 sessiyalik eng yuqori narx


def make_panel(bars: pd.DataFrame) -> Panel:
    t = bars[bars["traded"] & bars["close"].gt(0)]
    close = t.pivot_table(index="date", columns="isin", values="close", aggfunc="last").sort_index()
    traded = close.notna()
    price = close.ffill()
    logr = np.log(price).diff().where(traded)
    return Panel(
        price=price, traded=traded,
        share=traded.rolling(63, min_periods=63).mean(),
        vol=logr.rolling(252, min_periods=120).std(),
        high=price.rolling(252, min_periods=200).max(),
    )


Score = Callable[[Panel, int, pd.Index], pd.Series]

# key: (nom, ta'rif oddiy tilda, score funksiyasi, yuqori ball yaxshimi)
STRATEGIES: dict[str, tuple[str, str, Score, bool]] = {
    "low_vol": (
        "Eng tinch aksiyalar",
        "Har oy narxi eng kam tebranadigan 30% aksiyani olish. Dunyo bozorlarida tinch aksiyalar "
        "xavfiga nisbatan yaxshi natija bergani kuzatilgan.",
        lambda p, i, c: p.vol.iloc[i][c], False),
    "high_52w": (
        "52 haftalik cho'qqiga yaqinlar",
        "Har oy narxi o'zining 1 yillik eng yuqori darajasiga eng yaqin 30% aksiyani olish.",
        lambda p, i, c: p.price.iloc[i][c] / p.high.iloc[i][c], True),
    "momentum_12_1": (
        "Yil davomida o'sganlar (12-1 momentum)",
        "Har oy oxirgi 12 oyda (eng oxirgi oyni hisobga olmay) eng ko'p o'sgan 30% aksiyani olish.",
        lambda p, i, c: p.price.iloc[i - MONTH][c] / p.price.iloc[i - WARMUP][c], True),
    "reversal_1m": (
        "O'tgan oy eng ko'p tushganlar",
        "Har oy o'tgan oyda eng ko'p arzonlagan 30% aksiyani olish (\"arzonlaganda olish\").",
        lambda p, i, c: p.price.iloc[i][c] / p.price.iloc[i - MONTH][c], False),
}


def rebalance_points(p: Panel) -> list[int]:
    return list(range(WARMUP, len(p.price) - 1 - MONTH, MONTH))


def universe(p: Panel, i: int) -> pd.Index:
    ok = p.traded.iloc[i] & p.share.iloc[i].ge(MIN_TRADED_SHARE)
    return ok[ok].index


def forward_returns(p: Panel, i: int, cols: pd.Index) -> pd.Series:
    """Kirish i+1 sessiyada, chiqish i+1+MONTH sessiyada (signal kuni narxida savdo qilinmaydi)."""
    return p.price.iloc[i + 1 + MONTH][cols] / p.price.iloc[i + 1][cols] - 1


def pick(scores: pd.Series, higher: bool, top: float = TOP_SHARE) -> pd.Index:
    s = scores.dropna()
    k = max(3, int(round(len(s) * top)))
    return s.sort_values(ascending=not higher).index[:k]


def _stats(r: np.ndarray) -> dict:
    if len(r) < 2:
        return {"n": int(len(r))}
    eq = np.cumprod(1 + r)
    sd = r.std(ddof=1)
    return {"n": int(len(r)), "avg": float(r.mean()), "median": float(np.median(r)),
            "total": float(eq[-1] - 1), "yearly": float(eq[-1] ** (12 / len(r)) - 1),
            "sharpe": float(r.mean() / sd * math.sqrt(12)) if sd > 0 else None,
            "max_drawdown": float((eq / np.maximum.accumulate(eq) - 1).min())}


def run_strategy(p: Panel, key: str, commission: float, n_random: int = N_RANDOM, seed: int = 7) -> dict:
    name, about, score_fn, higher = STRATEGIES[key]
    cost = (1 - commission) ** 2
    cost2 = (1 - 2 * commission) ** 2
    rng = np.random.default_rng(seed)
    rows, rand = [], []
    for i in rebalance_points(p):
        cols = universe(p, i)
        sc = score_fn(p, i, cols).replace([np.inf, -np.inf], np.nan).dropna()
        if len(sc) < MIN_UNIVERSE:
            continue
        chosen = pick(sc, higher)
        fut = forward_returns(p, i, sc.index)
        g = float(fut[chosen].mean())
        rows.append({"date": p.price.index[i].date().isoformat(),
                     "ret": (1 + g) * cost - 1, "ret_stress": (1 + g) * cost2 - 1,
                     "market": float(fut.mean()), "picked": int(len(chosen)), "universe": int(len(sc))})
        # bir xil sondagi tasodifiy portfellar (o'sha oyning o'sha universidan)
        f = fut.to_numpy()
        idx = np.argsort(rng.random((n_random, len(f))), axis=1)[:, :len(chosen)]
        rand.append((1 + f[idx].mean(axis=1)) * cost - 1)
    if not rows:
        return {"key": key, "name": name, "about": about, "periods": []}
    r = np.array([x["ret"] for x in rows])
    m = np.array([x["market"] for x in rows])
    stress = np.array([x["ret_stress"] for x in rows])
    rand_avg = np.array(rand).mean(axis=0)  # har tasodifiy "strategiya"ning o'rtacha oylik natijasi
    split = int(round(len(r) * (1 - HOLDOUT)))
    out = {
        "key": key, "name": name, "about": about, "higher_is_better": higher,
        "periods": rows,
        "strategy": _stats(r), "market": _stats(m),
        "holdout": {"from": rows[split]["date"] if split < len(rows) else None,
                    "strategy": _stats(r[split:]), "market": _stats(m[split:])},
        "beat_share": float((r > m).mean()),
        "avg_stress": float(stress.mean()),
        # strategiya tasodifiy portfellarning necha foizidan yaxshi (0.95+ — omad bo'lishi qiyin)
        "random_percentile": float((rand_avg < r.mean()).mean()),
    }
    out["verdict"] = verdict(out)
    return out


def verdict(s: dict) -> dict:
    reasons = []
    n = s["strategy"]["n"]
    if n < MIN_PERIODS:
        reasons.append(f"kuzatuv kam: {n} oy (kamida {MIN_PERIODS} kerak)")
    if s["random_percentile"] < 0.05:
        reasons.append("aksiyalarni tasodifan tanlashdan ham yomon natija bergan")
    elif s["random_percentile"] < 0.95:
        reasons.append(f"tasodifiy tanlovlarning faqat {s['random_percentile']:.0%} idan yaxshi "
                       "(≥95% kerak) — omad bo'lishi mumkin")
    if s["beat_share"] < 0.55:
        reasons.append(f"oylarning atigi {s['beat_share']:.0%} ida bozordan yaxshi (≥55% kerak)")
    if s["avg_stress"] <= s["market"]["avg"]:
        reasons.append("komissiya 2 barobar bo'lsa bozordan yaxshi emas")
    ho = s["holdout"]
    if ho["strategy"].get("avg") is None or ho["strategy"]["avg"] <= ho["market"].get("avg", 0):
        reasons.append("oxirgi 30% davrda (hold-out) bozordan yaxshi emas")
    useful = not reasons
    text = ("Bu bozorda barcha tekshiruvlardan o'tdi. Baribir kelajakda ham ishlashi kafolatlanmaydi."
            if useful else "Ishonchli emas: " + "; ".join(reasons) + ".")
    return {"useful": useful, "reasons": reasons, "text": text}


def current_picks(p: Panel, key: str) -> list[str]:
    """Oxirgi sessiya bo'yicha strategiya hozir nimani tanlardi (isin ro'yxati)."""
    _, _, score_fn, higher = STRATEGIES[key]
    i = len(p.price) - 1
    cols = universe(p, i)
    sc = score_fn(p, i, cols).replace([np.inf, -np.inf], np.nan).dropna()
    return list(pick(sc, higher)) if len(sc) >= MIN_UNIVERSE else []


def run_all(bars: pd.DataFrame, commission: float) -> dict:
    p = make_panel(bars)
    if len(p.price) <= WARMUP + MONTH + 1:
        return {"strategies": [], "as_of": None}
    res = [run_strategy(p, k, commission) for k in STRATEGIES]
    for s in res:
        s["current"] = current_picks(p, s["key"])
    return {"strategies": res, "as_of": p.price.index[-1].date().isoformat(), "commission": commission,
            "top_share": TOP_SHARE, "holdout_share": HOLDOUT, "n_random": N_RANDOM}
