from datetime import date
from decimal import Decimal

import pytest

from tests.conftest import load_fixture
from uzma.clients import cbu
from uzma.models.schemas import ScreenerRecord, TradeRecord, parse_many, to_decimal


@pytest.mark.parametrize("raw,expected", [
    ("12 345,50", Decimal("12345.50")), ("7.7", Decimal("7.7")), (6.44, Decimal("6.44")),
    (100, Decimal("100")), (None, None), ("", None),
])
def test_to_decimal(raw, expected):
    assert to_decimal(raw) == expected


def test_real_trade_fixture():
    rows = load_fixture("trade_results_page.json")["results"]
    recs, bad = parse_many(TradeRecord, rows)
    assert bad == 0 and len(recs) == 5
    r = recs[0]
    assert isinstance(r.trade_price, Decimal)
    assert r.trade_date == date(2026, 12, 11)
    assert r.local_dt.utcoffset().total_seconds() == 5 * 3600


def test_string_numbers_and_unknown_fields(caplog):
    row = {"isin_code": "UZ1", "market_id": "STK", "trade_datetime": "2026-01-05T10:00:00",
           "trade_price": "1 500,25", "trade_quantity": "10", "brand_new_field": 1}
    with caplog.at_level("INFO"):
        recs, bad = parse_many(TradeRecord, [row, {"isin_code": "bad"}])
    assert bad == 1
    assert recs[0].trade_price == Decimal("1500.25")
    assert recs[0].value == Decimal("15002.50")  # trading_value yo'q -> narx*miqdor
    assert "brand_new_field" in caplog.text


def test_screener_fixture():
    recs, bad = parse_many(ScreenerRecord, load_fixture("stock_screener_page.json")["results"])
    assert bad == 0 and recs[0].isin_code.startswith("UZ")


def test_cbu_fixture():
    rates = [cbu.CbuRate.model_validate(r) for r in load_fixture("cbu_rates.json")]
    usd = next(r for r in rates if r.Ccy == "USD")
    assert usd.Rate > 1000 and usd.Date.year >= 2024
