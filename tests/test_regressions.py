"""Mustaqil kod tekshiruvida topilgan xatolar qaytmasligi uchun (2026-12-17)."""

from __future__ import annotations

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.conftest import FakeOpenInfo, trade
from uzma.analytics.forecast import forecast
from uzma.analytics.market import compute_metrics
from uzma.analytics.outlook import market_breadth
from uzma.ingest import trades
from uzma.ingest.trades import IncompleteFetch


def _bars(paths: dict[str, list], days: pd.DatetimeIndex) -> pd.DataFrame:
    rows = []
    for isin, prices in paths.items():
        for d, px in zip(days, prices, strict=True):
            t = px is not None and not (isinstance(px, float) and np.isnan(px))
            rows.append((isin, d, px if t else np.nan, 1e6 if t else 0.0, 1 if t else 0, t))
    return pd.DataFrame(rows, columns=["isin", "date", "close", "value", "trades_count", "traded"])


def test_breadth_short_history_is_json_safe():
    """#1: qisqa tarixda 8 kunlik o'rtachaning boshidagi NaN API'ni 500 bilan yiqitardi."""
    rng = np.random.default_rng(0)
    days = pd.bdate_range("2025-01-01", periods=280)
    paths = {f"S{i}": list(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 280)))) for i in range(12)}
    br = market_breadth(_bars(paths, days))
    assert br["series"]
    json.dumps(br, allow_nan=False)


def test_forecast_horizon_in_market_sessions():
    """#2: kam savdo qilinadigan qog'ozda 20 sessiya = ~10 savdo; oraliq toraymasa 2 barobar uzoq davr."""
    rng = np.random.default_rng(1)
    closes = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.02, 300))))
    full = forecast(closes, 20, traded_share=1.0)
    half = forecast(closes, 20, traded_share=0.5)
    w_full = np.log(full.high / full.low)
    w_half = np.log(half.high / half.low)
    assert w_half == pytest.approx(w_full * np.sqrt(0.5), rel=1e-6)


def test_volatility_annualised_per_session():
    """#2: har ikkinchi sessiyada savdo: kunlik σ=1% bo'lsa yillik ~16%, √2 barobar ko'p emas."""
    rng = np.random.default_rng(2)
    days = pd.bdate_range("2025-01-01", periods=500)
    px = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 500)))
    sparse = [p if i % 2 == 0 else None for i, p in enumerate(px)]
    m = compute_metrics(_bars({"A": sparse, "B": list(px)}, days)).set_index("isin")
    assert m.loc["A", "volatility_1y"] == pytest.approx(0.01 * np.sqrt(252), rel=0.2)
    assert m.loc["A", "volatility_1y"] == pytest.approx(m.loc["B", "volatility_1y"], rel=0.2)


def test_monthly_change_not_against_months_old_price():
    """#3: oylab savdo bo'lmagan qog'oz uchun "1 oylik" o'zgarish aslida yillik bo'lib qolardi."""
    days = pd.bdate_range("2025-01-01", "2025-12-31")
    a = [100.0 if i == 0 else (200.0 if i >= len(days) - 16 else None) for i in range(len(days))]
    m = compute_metrics(_bars({"A": a, "B": [50.0] * len(days)}, days)).set_index("isin")
    assert np.isnan(m.loc["A", "chg_1m"])
    assert m.loc["B", "chg_1m"] == 0


def test_empty_reply_does_not_erase_loaded_day(sf, settings):
    """#4: bo'sh/sxemasiz javob yuklangan kunni o'chirib, `ok` deb yozardi."""
    day = "2026-03-02"
    good = {day: [trade("UZ7000000009", "ZZZ", f"{day}T10:00:0{i}", 10, 1) for i in range(5)]}
    with FakeOpenInfo(good).client(settings) as c:
        trades.backfill(sf, c, date(2026, 3, 2), date(2026, 3, 2), settings=settings, respect_window=False)

    class NoCount:
        request_count = 0

        def trade_results(self, *a, **k):
            return [], None

    with pytest.raises(IncompleteFetch):
        trades.fetch_day(NoCount(), date(2026, 3, 2), "STK")
    with sf() as s, pytest.raises(IncompleteFetch):
        trades.store_day(s, date(2026, 3, 2), "STK", [])
    with sf() as s:
        assert len(trades.load_bars(s)) == 1  # kun joyida


def test_market_state_on_feb_29(sf, monkeypatch):
    """#5: date.replace(year=-3) 29-fevralda ValueError berardi."""
    import uzma.service as service

    class Feb29(date):
        @classmethod
        def today(cls):
            return cls(2028, 2, 29)

    monkeypatch.setattr(service, "date", Feb29)
    assert service.market_state(sf, use_cache=False) is None  # bo'sh baza, lekin yiqilmaydi


def test_trade_count_surplus_tolerance():
    """API sahifa chegarasida bir xil vaqtli savdolarni takrorlaydi (~1% gacha ortiqcha)."""
    from uzma.ingest.trades import within_tolerance

    assert within_tolerance(2909, 2906)
    assert within_tolerance(1059, 1049)  # 0.95%
    assert not within_tolerance(1100, 1000)  # 10% ortiqcha — xato
    assert not within_tolerance(2900, 2906)  # kamchilik qattiq qoladi
    assert within_tolerance(2905, 2906)
