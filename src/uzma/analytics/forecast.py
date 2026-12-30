"""Narx oralig'i "bashorati" (TAJRIBA). Kelajakni kafolatlamaydi.

Usul: oxirgi 1 yildagi savdo kunlari log-daromadlari asosida lognormal model.
* Tebranish (sigma): tarixiy standart chetlanish.
* Yo'nalish (drift): tarixiy o'rtacha 0 ga qarab qisqartiriladi (shrinkage), chunki o'tgan
  o'sish kelajakda takrorlanishi shart emas va qisqa tarixda o'rtacha juda shovqinli.
* Halollik tekshiruvi: xuddi shu usul o'tmishda keyingi N kun yo'nalishini qanchalik to'g'ri
  topganini hisoblaydi (tasodifiy taxmin ~50%). Natija shu bilan birga ko'rsatiladi.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

Z90 = 1.2815515655446004  # 10% / 90% kvantil
MIN_OBS = 20
RELIABLE_OBS = 60
SHRINK_K = 252  # drift og'irligi = n / (n + K)


def _phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


@dataclass
class Forecast:
    horizon: int                 # savdo kunlari
    last_close: float
    median: float
    low: float                   # 10% kvantil
    high: float                  # 90% kvantil
    prob_up: float               # narx oshish ehtimoli (model bo'yicha)
    observations: int
    reliable: bool
    backtest_hit_rate: float | None   # o'tmishda yo'nalishni to'g'ri topish ulushi
    backtest_samples: int
    path: list[dict]             # grafik uchun: step, median, low, high
    # o'tmishda haqiqiy narx 80% oraliqqa tushgan ulush (~0.8 bo'lishi kerak)
    band_coverage: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def model_params(rets: np.ndarray) -> tuple[float, float]:
    """(drift, sigma) bir kunlik log-daromad uchun. Drift 0 ga qarab qisqartiriladi."""
    n = len(rets)
    mu = float(rets.mean())
    sigma = float(rets.std(ddof=1))
    return mu * n / (n + SHRINK_K), sigma


_params = model_params  # eski nom


def backtest(log_closes: np.ndarray, horizon: int, step: int = 5, window: int = 252) -> dict:
    """Aynan `forecast()` modelini o'tmishda sinash: har nuqtada faqat t gacha bo'lgan oxirgi
    `window` kunlik ma'lumot (look-ahead yo'q). Yo'nalish aniqligi, "doim oshadi" baseline va
    80% oraliq qamrovi hisoblanadi."""
    hits = up_hits = directional = inside = total = 0
    for i in range(RELIABLE_OBS, len(log_closes) - horizon, step):
        mu, sigma = model_params(np.diff(log_closes[max(0, i - window): i + 1]))
        actual = log_closes[i + horizon] - log_closes[i]
        half = Z90 * sigma * math.sqrt(horizon)
        inside += int(mu * horizon - half <= actual <= mu * horizon + half)
        total += 1
        if actual != 0:
            directional += 1
            hits += int((mu >= 0) == (actual > 0))
            up_hits += int(actual > 0)
    return {"samples": total, "directional": directional, "direction_hits": hits,
            "always_up_hits": up_hits, "inside_band": inside}


def backtest_direction(log_closes: np.ndarray, horizon: int) -> tuple[float | None, int]:
    r = backtest(log_closes, horizon)
    n = r["directional"]
    return (r["direction_hits"] / n if n >= 10 else None), n


def session_factor(traded_share: float | None) -> float:
    """Bir bozor sessiyasiga to'g'ri keladigan savdolar soni (0.05..1)."""
    if traded_share is None or not np.isfinite(traded_share):
        return 1.0
    return float(min(1.0, max(traded_share, 0.05)))


def horizon_steps(horizon: int, traded_share: float | None) -> int:
    """`horizon` sessiya ichida kutiladigan savdolar soni (backtest shu birlikda o'lchaydi)."""
    return max(1, round(horizon * session_factor(traded_share)))


def forecast(
    closes: pd.Series | list[float], horizon: int = 20, traded_share: float = 1.0
) -> Forecast | None:
    arr = np.asarray(pd.Series(closes).dropna().astype(float))
    arr = arr[arr > 0]
    if len(arr) <= MIN_OBS:
        return None
    logs = np.log(arr)
    rets = np.diff(logs)[-252:]
    mu, sigma = _params(rets)
    # daromadlar ketma-ket SAVDOLAR orasida; gorizont esa bozor sessiyalarida. Savdo har kuni
    # bo'lmasa, bitta sessiyaga ulush bo'yicha qisqartiramiz (20 sessiya ~ 20*ulush ta savdo)
    eff = session_factor(traded_share)
    mu, sigma = mu * eff, sigma * math.sqrt(eff)
    last = float(arr[-1])
    path = []
    for h in range(0, horizon + 1):
        m, s = mu * h, sigma * math.sqrt(h)
        path.append({"step": h, "median": last * math.exp(m),
                     "low": last * math.exp(m - Z90 * s), "high": last * math.exp(m + Z90 * s)})
    end = path[-1]
    prob_up = _phi(mu * horizon / (sigma * math.sqrt(horizon))) if sigma > 0 else 0.5
    bt = backtest(logs, horizon_steps(horizon, traded_share))
    n = bt["directional"]
    hit = bt["direction_hits"] / n if n >= 10 else None
    coverage = bt["inside_band"] / bt["samples"] if bt["samples"] >= 10 else None
    return Forecast(
        horizon=horizon, last_close=last, median=end["median"], low=end["low"], high=end["high"],
        prob_up=prob_up, observations=len(rets),
        reliable=bool(len(rets) >= RELIABLE_OBS and traded_share >= 0.5),  # numpy.bool JSON bo'lmaydi
        backtest_hit_rate=hit, backtest_samples=n, path=path, band_coverage=coverage,
    )
