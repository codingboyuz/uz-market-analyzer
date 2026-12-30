import math

import pandas as pd
import pytest
from openpyxl import load_workbook

from uzma.analytics.market import compute_metrics, max_drawdown, rsi, top_liquid
from uzma.reports.excel import write_report


def bars_frame(spec):
    """spec: {isin: [(date, close|None, value)]}"""
    rows = []
    for isin, items in spec.items():
        for d, close, value in items:
            rows.append(dict(isin=isin, date=pd.Timestamp(d), open=close, high=close, low=close,
                             close=close, volume=1, value=value, trades_count=1 if close else 0,
                             traded=close is not None))
    return pd.DataFrame(rows)


def test_max_drawdown():
    assert max_drawdown(pd.Series([100, 120, 60, 130])) == pytest.approx(-0.5)


def test_rsi_bounds():
    assert rsi(pd.Series(range(1, 30))) == 100.0
    assert math.isnan(rsi(pd.Series([1, 2, 3])))
    v = rsi(pd.Series([10, 11, 10, 12, 11, 13, 12, 14, 13, 15, 14, 16, 15, 17, 16, 18]))
    assert 50 < v < 100


def test_metrics_untraded_days_not_filled():
    days = pd.bdate_range("2026-01-01", periods=40)
    spec = {
        "LIQ": [(d, 100 + i, 1_000_000) for i, d in enumerate(days)],
        # har ikkinchi kuni savdo
        "ILL": [(d, 50.0 if i % 2 == 0 else None, 10_000 if i % 2 == 0 else 0)
                for i, d in enumerate(days)],
    }
    m = compute_metrics(bars_frame(spec)).set_index("isin")
    assert m.loc["LIQ", "traded_share_30"] == 1.0
    assert m.loc["ILL", "traded_share_30"] == pytest.approx(0.5)
    assert m.loc["LIQ", "last_close"] == 139
    assert m.loc["LIQ", "chg_1d"] == pytest.approx(139 / 138 - 1)
    assert m.loc["ILL", "chg_1d"] == 0.0  # oldingi SAVDO kuniga nisbatan
    assert m.loc["LIQ", "avg_daily_value_30"] == pytest.approx(1_000_000)
    assert not m.loc["LIQ", "vol_reliable"]  # 39 ta daromad < 60
    assert math.isnan(m.loc["LIQ", "sma50"])
    assert m.loc["LIQ", "sma20"] == pytest.approx(sum(range(120, 140)) / 20)
    top = top_liquid(m.reset_index(), 1)
    assert top.loc[0, "isin"] == "LIQ"


def test_report_written(tmp_path):
    days = pd.bdate_range("2026-01-01", periods=5)
    m = compute_metrics(bars_frame({"UZ1": [(d, 10.0 + i, 500) for i, d in enumerate(days)]}))
    secs = pd.DataFrame([{"isin": "UZ1", "ticker": "AAA", "short_name": "<A> AJ",
                          "stock_type": "01", "market_id": "STK"}])
    path = write_report(m, secs, top_liquid(m), days[-1].date(), tmp_path)
    assert path.name == f"market_{days[-1].date()}.xlsx"
    wb = load_workbook(path)
    assert wb.sheetnames == ["TOP-20 likvid", "Barcha aksiyalar", "Izohlar"]
    notes = " ".join(str(c.value) for row in wb["Izohlar"].iter_rows() for c in row if c.value)
    assert "Investitsiya maslahati emas" in notes and "openinfo.uz" in notes
    assert wb["TOP-20 likvid"]["B4"].value == "AAA"
