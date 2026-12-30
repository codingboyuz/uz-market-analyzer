import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from uzma.analytics.fundamental import compute_fundamentals, dividends_ttm
from uzma.analytics.screener import FilterError, apply_filters, parse_filter
from uzma.ingest.fundamentals import derive_shares, dividend_from_row
from uzma.ingest.reports_parse import parse_report

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def test_parse_jsc_annual_real_report():
    rep = parse_report("jsc", load("report_jsc_annual.json"))  # O'zbektelekom 2025, ming so'mda
    assert rep.period_end == date(2025, 12, 31)
    assert rep.revenue == Decimal("10512797471") * 1000
    assert rep.net_profit == Decimal("590906080") * 1000
    assert rep.prev_net_profit == Decimal("41629721") * 1000
    assert rep.total_assets == Decimal("13530348888") * 1000
    assert rep.equity == Decimal("3030753112") * 1000
    assert rep.liabilities == Decimal("10499595776") * 1000
    # balans tengligi: aktiv = kapital + majburiyatlar
    assert rep.total_assets == rep.equity + rep.liabilities


def test_parse_bank_annual_real_report():
    rep = parse_report("bank", load("report_bank_annual.json"))  # Hamkorbank 2025
    assert rep.form == "bank"
    assert rep.equity == Decimal("6704709904") * 1000
    assert rep.liabilities == Decimal("29206939823") * 1000
    assert rep.total_assets == rep.equity + rep.liabilities
    assert rep.net_profit == Decimal("1704969118") * 1000
    assert rep.revenue and rep.revenue > rep.net_profit


def test_parse_unsupported_and_broken():
    assert parse_report("insurance", load("report_jsc_annual.json")) is None
    assert parse_report("jsc", {"id": 1, "reporting_year": "2025-12-31"}) is None
    assert parse_report("jsc", {"id": 1, "reporting_year": "bad"}) is None


def test_derive_shares():
    n, how = derive_shares(Decimal("13531238568000"), Decimal("1000.00"))
    assert n == Decimal("13531238568") and "taxminiy" not in how
    n, how = derive_shares(Decimal("1000.5"), Decimal("1"))
    assert "taxminiy" not in how  # 0.05% farq — chegarada ichida
    assert "taxminiy" in derive_shares(Decimal("1050"), Decimal("100"))[1]
    assert derive_shares(None, Decimal(5)) == (None, "yo'q")
    assert derive_shares(Decimal(10), Decimal(0))[0] is None


def test_dividend_row_parsing():
    row = {"id": 4323, "organization_id": "8", "pub_date": "2026-12-07T14:48:43",
           "decision_date": "2026-11-26", "common_share_amount": 0.75,
           "common_share_percent": "15.0000000000", "common_share_start_date": "2026-12-03",
           "common_share_end_date": "2027-02-01", "priviliged_share_amount": 1.25,
           "priviliged_share_percent": "25.0000000000", "priviliged_share_start_date": "2026-12-03",
           "priviliged_share_end_date": None, "bond_percent": "0E-10", "link": "x"}
    d = dividend_from_row(row)
    assert d.organization_id == 8 and d.common_amount == Decimal("0.75")
    assert d.pref_amount == Decimal("1.25") and d.pref_end is None
    assert dividend_from_row({"id": 1, "organization_id": None}) is None


def _divs():
    return pd.DataFrame([
        # 400 kun oldin (hisobga olinmaydi), 100 kun oldin, kelajakda (hali to'lanmagan)
        {"organization_id": 8, "decision_date": date(2025, 11, 1), "common_amount": 9.0,
         "common_start": date(2025, 11, 5), "pref_amount": 0.0, "pref_start": None},
        {"organization_id": 8, "decision_date": date(2026, 9, 1), "common_amount": 1.0,
         "common_start": date(2026, 9, 6), "pref_amount": 2.0, "pref_start": date(2026, 9, 6)},
        {"organization_id": 8, "decision_date": date(2026, 12, 20), "common_amount": 5.0,
         "common_start": date(2027, 1, 5), "pref_amount": 5.0, "pref_start": date(2027, 1, 5)},
    ])


def test_dividends_ttm_window_and_class():
    as_of = date(2026, 12, 15)
    s, last, when = dividends_ttm(_divs(), "01", as_of)
    assert s == 1.0 and last == 1.0 and when == date(2026, 9, 6)
    s, last, _ = dividends_ttm(_divs(), "02", as_of)  # imtiyozli
    assert s == 2.0
    assert dividends_ttm(pd.DataFrame(), "01", as_of)[0] == 0.0


def _inputs(net_profit=100.0, ttm=None, shares=(1000, None)):
    secs = pd.DataFrame([
        {"isin": "C", "organization_id": 8, "stock_type": "01", "shares_outstanding": shares[0],
         "shares_source": "t"},
        {"isin": "P", "organization_id": 8, "stock_type": "02", "shares_outstanding": shares[1],
         "shares_source": "t"},
    ])
    prices = pd.DataFrame([{"isin": "C", "last_close": 10.0}, {"isin": "P", "last_close": 8.0}])
    fin = pd.DataFrame([
        {"organization_id": 8, "period_end": date(2024, 12, 31), "revenue": 900.0, "net_profit": 80.0,
         "prev_net_profit": None, "equity": 500.0, "liabilities": 1000.0, "form": "jsc"},
        {"organization_id": 8, "period_end": date(2025, 12, 31), "revenue": 1000.0,
         "net_profit": net_profit, "prev_net_profit": 80.0, "equity": 700.0, "liabilities": 1400.0,
         "form": "jsc"},
    ])
    kpis = pd.DataFrame([{"isin": "C", "organization_id": 8, "market_cap": 99999.0,
                          "ttm_earnings": ttm, "ttm_cutoff": "Q3 2026", "total_equity": None}])
    orgs = pd.DataFrame([{"id": 8, "kind": "jsc"}])
    return secs, prices, fin, kpis, _divs(), orgs


def test_compute_fundamentals_company_level():
    out = compute_fundamentals(*_inputs(), as_of=date(2026, 12, 15), policy_rate=0.14,
                               inflation=0.07).set_index("isin")
    c = out.loc["C"]
    # jami aksiyalar (oddiy qatorda) x oddiy aksiya narxi; imtiyozli qatorda son yo'q
    assert c["market_cap"] == 1000 * 10
    assert out.loc["P", "market_cap"] == c["market_cap"]  # kompaniya bo'yicha bitta qiymat
    assert c["pe"] == pytest.approx(10000 / 100)
    assert c["pb"] == pytest.approx(10000 / 700)
    assert c["roe"] == pytest.approx(100 / 700)
    assert c["debt_to_equity"] == pytest.approx(2.0)
    assert c["earnings_growth_yoy"] == pytest.approx(0.25)
    assert c["dividend_yield"] == pytest.approx(0.1)
    assert c["div_vs_policy"] == pytest.approx(0.1 - 0.14)
    assert out.loc["P", "dividend_yield"] == pytest.approx(2 / 8)


def test_compute_fundamentals_ttm_loss_and_fallback_cap():
    out = compute_fundamentals(*_inputs(ttm=-50.0, shares=(None, None)), as_of=date(2026, 12, 15))
    c = out.set_index("isin").loc["C"]
    assert c["earnings"] == -50.0 and "TTM" in c["earnings_basis"]
    assert pd.isna(c["pe"])  # zarar -> P/E yo'q
    assert c["market_cap"] == 99999.0  # yig'ilmaydi
    assert pd.isna(c["pb"])  # kapitalizatsiya tekshirilmagan -> P/B ham yo'q
    assert "tekshirilmagan" in c["fund_flags"]


def test_quality_flags_stale_and_extreme():
    secs, prices, fin, kpis, divs, orgs = _inputs()
    fin = fin.assign(period_end=[date(2022, 12, 31), date(2023, 12, 31)], equity=[1.0, 1.0])
    out = compute_fundamentals(secs, prices, fin, kpis, divs, orgs, as_of=date(2026, 12, 15))
    flags = out.set_index("isin").loc["C", "fund_flags"]
    assert "hisobot eski (2023)" in flags and "g'ayrioddiy" in flags


def test_filters():
    assert parse_filter("dy>10%") == ("dividend_yield", "__gt__", 0.1)
    assert parse_filter(" liq >= 5e1 ".replace("5e1", "50")) == ("avg_daily_value_30", "__ge__", 50.0)
    df = pd.DataFrame({"dividend_yield": [0.2, 0.05, None], "pe": [5, 20, 3],
                       "avg_daily_value_30": [1, 2, 3]})
    assert len(apply_filters(df, ["dy>10%"])) == 1  # NaN filtrdan o'tmaydi
    assert len(apply_filters(df, ["pe<10", "liq>=1"])) == 2
    with pytest.raises(FilterError):
        parse_filter("dy >> 1")
    with pytest.raises(FilterError):
        apply_filters(df, ["nomalum>1"])
