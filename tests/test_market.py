

def test_change_is_nan_across_history_gap():
    """Tarixda bo'shliq bo'lsa (backfill to'liq emas), eski narx bilan solishtirilmaydi."""
    import math

    import pandas as pd

    from uzma.analytics.market import compute_metrics

    days = list(pd.bdate_range("2026-03-02", periods=20)) + list(pd.bdate_range("2026-11-02", periods=25))
    bars = pd.DataFrame({"isin": "X", "date": days, "close": [100.0] * 20 + [200.0] * 25,
                         "value": 1.0, "trades_count": 1, "traded": True})
    m = compute_metrics(bars).iloc[0]
    assert math.isnan(m["chg_1y"])  # 1 yil oldin ma'lumot yo'q
    assert m["chg_1w"] == 0.0
    # 30 kun oldin (noyabr boshi) ma'lumot bor -> hisoblanadi
    assert not math.isnan(m["chg_1m"])
    # 2026-10 dagi bo'shliqqa tushadigan solishtirish -> NaN
    bars2 = bars[bars["date"] < pd.Timestamp("2026-11-20")]
    m2 = compute_metrics(bars2).iloc[0]
    assert math.isnan(m2["chg_1m"])
