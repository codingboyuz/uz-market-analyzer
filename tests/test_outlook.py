"""Tavsiyalar bo'limi: trend, nisbiy kuch, kenglik, usullarni halol tekshirish."""

from __future__ import annotations

import numpy as np
import pandas as pd

from uzma.analytics.outlook import (
    evaluate_forecasts,
    market_breadth,
    momentum_persistence,
    relative_strength,
    trend_table,
)


def _bars(paths: dict[str, np.ndarray], start="2024-01-01", traded_p=1.0, seed=0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    days = pd.bdate_range(start, periods=len(next(iter(paths.values()))))
    rows = []
    for isin, prices in paths.items():
        for d, px in zip(days, prices, strict=True):
            t = bool(rng.random() < traded_p)
            rows.append((isin, d, px if t else np.nan, t))
    return pd.DataFrame(rows, columns=["isin", "date", "close", "traded"])


def test_trend_table_prefers_steady_growth():
    n = 120
    rng = np.random.default_rng(1)
    steady = 100 * np.exp(np.linspace(0, 0.3, n))  # bir tekis o'sish
    jumpy = 100 * np.exp(np.cumsum(rng.normal(0, 0.05, n)))  # shovqin
    jumpy[-1] = jumpy[-22] * 1.4  # oxirgi kun sakrash: o'zgarish katta, lekin barqaror emas
    falling = 100 * np.exp(np.linspace(0, -0.3, n))
    b = _bars({"A": steady, "B": jumpy, "C": falling})
    tt = trend_table(b, b["date"].max()).set_index("isin")
    assert tt.loc["A", "steady"] and tt.loc["A", "trend_r2"] > 0.99
    assert tt.loc["A", "growth_score"] > tt.loc["B", "growth_score"]
    assert not tt.loc["C", "steady"] and tt.loc["C", "trend_1m"] < 0


def test_trend_table_requires_enough_trading_days():
    b = _bars({"A": 100 * np.exp(np.linspace(0, 0.3, 120)), "B": np.full(120, 50.0)})
    b.loc[(b["isin"] == "A") & (b["date"] > b["date"].max() - pd.Timedelta(days=30)), "traded"] = False
    last = b[(b["isin"] == "A")].index[-3:]
    b.loc[last, "traded"] = True  # oyda atigi 3 kun savdo
    tt = trend_table(b, b["date"].max()).set_index("isin")
    assert pd.isna(tt.loc["A", "trend_1m"]) and not tt.loc["A", "steady"]


def test_relative_strength_ranks():
    n = 200
    b = _bars({"UP": 100 * np.exp(np.linspace(0, 0.5, n)), "FLAT": np.full(n, 100.0),
               "DOWN": 100 * np.exp(np.linspace(0, -0.5, n))})
    rs = relative_strength(b, ["UP", "FLAT", "DOWN"]).set_index("isin")
    assert rs.loc["UP", "rs_rank"] > rs.loc["FLAT", "rs_rank"] > rs.loc["DOWN", "rs_rank"]
    assert rs.loc["UP", "ret_3m"] > 0 > rs.loc["DOWN", "ret_3m"]


def test_market_breadth_bounds():
    n = 300
    paths = {f"S{i}": 100 * np.exp(np.linspace(0, 0.2 * (1 if i % 4 else -1), n)) for i in range(8)}
    br = market_breadth(_bars(paths))
    assert br["series"] and 0 <= br["current"] <= 1 and 0 <= br["percentile"] <= 1
    assert abs(br["current"] - 0.75) < 0.01  # 8 tadan 6 tasi o'smoqda
    assert br["stocks"] == 8


def test_evaluate_forecasts_on_noise_is_coin_flip():
    rng = np.random.default_rng(3)
    paths = {f"S{i}": 100 * np.exp(np.cumsum(rng.normal(0, 0.02, 800))) for i in range(6)}
    r = evaluate_forecasts(_bars(paths), list(paths))
    assert r["stocks"] == 6 and r["samples"] > 500
    assert 0.4 < r["direction_accuracy"] < 0.6
    assert 0.72 < r["band_coverage"] < 0.88


def test_momentum_no_edge_on_random_walk_and_gates():
    rng = np.random.default_rng(5)
    paths = {f"S{i}": 100 * np.exp(np.cumsum(rng.normal(0, 0.02, 700))) for i in range(20)}
    m = momentum_persistence(_bars(paths), {})
    assert m["n"] >= 25
    assert -0.03 < m["avg_top"] - m["avg_market"] < 0.03  # tasodifiy bozorda ustunlik yo'q
    assert m["avg_top_stress"] < m["avg_top"]  # 2x komissiya natijani pasaytiradi
    assert m["verdict"]["reasons"] or m["verdict"]["useful"]
    assert sum(y["periods"] for y in m["by_year"]) == m["n"]


def test_momentum_detects_real_persistence():
    """Ba'zi aksiyalar doimiy o'sadi, qolganlari tasodifiy: g'oliblar keyingi oyda ham yaxshi."""
    rng = np.random.default_rng(6)
    paths = {}
    for i in range(20):
        drift = 0.004 if i < 4 else 0.0
        paths[f"S{i}"] = 100 * np.exp(np.cumsum(rng.normal(drift, 0.01, 700)))
    m = momentum_persistence(_bars(paths), {})
    assert m["avg_top"] > m["avg_market"] and m["beat_share"] > 0.55
    assert m["verdict"]["useful"], m["verdict"]["reasons"]
