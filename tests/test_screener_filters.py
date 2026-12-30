import pytest

from uzma.analytics.screener import FilterError, parse_filter


@pytest.mark.parametrize("expr", ["dy>1.2.3", "pe<.", "pe<..", "pe<-"])
def test_malformed_number_is_filter_error(expr):
    """Oddiy ValueError emas: API buni 400 qilib qaytaradi, 500 emas."""
    with pytest.raises(FilterError):
        parse_filter(expr)


@pytest.mark.parametrize(("expr", "expected"), [
    ("dy>10%", ("dividend_yield", "__gt__", 0.1)),
    ("pe <= 8.5", ("pe", "__le__", 8.5)),
    ("share>=.5", ("traded_share_30", "__ge__", 0.5)),
    ("pe<5.", ("pe", "__lt__", 5.0)),
    ("growth>-5%", ("earnings_growth_yoy", "__gt__", -0.05)),
])
def test_valid_filters(expr, expected):
    assert parse_filter(expr) == expected
