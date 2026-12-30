"""5-bosqich: ML tajriba — look-ahead yo'qligi, embargo, baseline'lar, halol hukm."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from uzma.config import Settings
from uzma.ml.dataset import FEATURES, RawData, build_panel
from uzma.ml.experiment import _run_strategy, evaluate, walk_forward


def _raw(n_days=520, n_stocks=24, signal=0.0, seed=1) -> RawData:
    """Sintetik bozor. signal>0: hajm portlashidan keyin 5 kun davomida narx ko'tariladi
    (baseline'lar hajmni ishlatmaydi — faqat model topa oladi)."""
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2023-01-02", periods=n_days)
    rows = []
    for k in range(n_stocks):
        isin = f"UZ{k:010d}"
        price, spike_left = 1000.0, 0
        for d in days:
            traded = rng.random() < 0.9
            spike = rng.random() < 0.04
            drift = signal if spike_left > 0 else 0.0
            price *= float(np.exp(rng.normal(drift, 0.02)))
            spike_left = 5 if spike else max(spike_left - 1, 0)
            value = (50.0 if spike else 1.0) * rng.uniform(0.5, 1.5) * 1e6
            rows.append((isin, d.date(), price if traded else None, value if traded else 0.0, traded))
    bars = pd.DataFrame(rows, columns=["isin", "date", "close", "value", "traded"])
    usd = pd.Series(np.linspace(11000, 12900, 120),
                    index=pd.date_range("2022-12-01", periods=120, freq="7D"))
    empty = pd.DataFrame(columns=["organization_id", "pub_date"])
    divs = pd.DataFrame(columns=["organization_id", "pub_date", "common_amount"])
    return RawData(bars, {}, empty, divs, usd)


def _settings(**kw) -> Settings:
    return Settings(ml_min_train_sessions=120, ml_horizons="5,20", **kw)


def test_panel_has_no_look_ahead():
    """t gacha bo'lgan ma'lumot bilan va to'liq ma'lumot bilan qurilgan feature'lar bir xil."""
    raw = _raw(n_days=320, n_stocks=6)
    full, _ = build_panel(raw, [5, 20])
    cut = pd.Timestamp(raw.bars["date"].iloc[0]) + pd.Timedelta(days=300)
    raw_cut = RawData(raw.bars[pd.to_datetime(raw.bars["date"]) <= cut], {}, raw.facts,
                      raw.dividends, raw.usd)
    part, _ = build_panel(raw_cut, [5, 20])
    key = ["date", "isin"]
    m = part.merge(full, on=key, suffixes=("_p", "_f"))
    assert len(m) == len(part) > 100
    for f in FEATURES:
        a, b = m[f + "_p"].to_numpy(float), m[f + "_f"].to_numpy(float)
        assert np.allclose(a, b, equal_nan=True), f
    # kesilgan ma'lumotda oxirgi kunlar maqsadi noma'lum (kelajak yo'q)
    last = part[part["date"] == part["date"].max()]
    assert last["fwd_5"].isna().all() and last["fwd_20"].isna().all()


def test_target_uses_entry_lag_and_requires_trade():
    raw = _raw(n_days=300, n_stocks=3)
    p, _ = build_panel(raw, [5], lag=1)
    b = raw.bars.copy()
    b["date"] = pd.to_datetime(b["date"])
    isin = p["isin"].iloc[0]
    s = b[b["isin"] == isin].set_index("date")
    sessions = sorted(b.loc[b["traded"], "date"].unique())
    row = p[(p["isin"] == isin) & p["fwd_5"].notna()].iloc[10]
    i = sessions.index(row["date"])
    entry = s["close"].ffill().loc[sessions[i + 1]]
    exit_ = s["close"].ffill().loc[sessions[i + 6]]
    assert bool(s.loc[sessions[i + 1], "traded"])
    assert row["fwd_5"] == pytest.approx(np.log(exit_ / entry))


def test_walk_forward_embargo():
    raw = _raw(n_days=400, n_stocks=8)
    panel, _ = build_panel(raw, [5, 20])
    pred = walk_forward(panel, 20, lag=1, min_train_sessions=120)
    assert not pred.empty
    lab = panel[panel["y_20"].notna()]
    for m, g in pred.groupby("ym"):
        start = g["sidx"].min()
        allowed = lab[lab["sidx"] + 1 + 20 < start]
        assert g["train_rows"].iloc[0] == len(allowed), m


def test_commission_and_turnover():
    periods = [pd.DataFrame({"date": pd.to_datetime(["2024-01-01"] * 2), "isin": ["A", "B"],
                             "fwd_5": [0.0, 0.0]}) for _ in range(3)]
    c = _run_strategy(periods, 5, lambda g: ["A"], commission=0.01)
    # kirish 1% + chiqish 1%, oradagi davrlarda aylanma yo'q
    assert c.equity[-1] == pytest.approx(0.99 * 0.99)
    c2 = _run_strategy(periods, 5, lambda g: ["A"] if g is periods[1] else ["B"], commission=0.01)
    assert c2.equity[-1] < c.equity[-1]


def test_noise_is_not_declared_useful():
    """Sof tasodifiy bozorda model "foydali" deb e'lon qilinmasligi kerak."""
    rep = evaluate(_raw(signal=0.0), {}, _settings())
    assert rep["status"] == "ok"
    for h in ("5", "20"):
        hr = rep["horizons"][h]
        assert hr["verdict"]["useful"] is False
        assert "predictions" not in hr
        assert 0.4 < hr["classification"]["hgb"]["auc"] < 0.6
        assert set(hr["strategy"]["stats"]) == {"model", "momentum", "buyhold", "random"}


def test_planted_signal_is_found():
    rep = evaluate(_raw(signal=0.01), {}, _settings())
    hr = rep["horizons"]["5"]
    best = hr["verdict"]["best_model"]
    assert hr["classification"][best]["auc"] > 0.54
    assert hr["verdict"]["useful"] is True and hr["predictions"]
    assert hr["classification"][best]["auc"] > hr["classification"]["momentum"]["auc"]
    assert hr["strategy"]["stats"]["model"]["total_return"] > \
        hr["strategy"]["stats"]["buyhold"]["total_return"]


def test_insufficient_history_reports_honestly():
    rep = evaluate(_raw(n_days=100, n_stocks=4), {}, _settings())
    assert rep["status"] == "insufficient"
    assert "Tarix yetarli emas" in rep["message"]


def _news_raw():
    raw = _raw(n_days=260, n_stocks=3)  # likvidlik filtri >=120 sessiya tarix talab qiladi
    isin = "UZ0000000001"
    news = pd.DataFrame([
        (isin, pd.Timestamp("2023-06-01 09:00"), 2.0, 0.0),   # qamrov boshi
        (isin, pd.Timestamp("2023-08-01 16:00"), 4.0, 1.0),   # 17:00 gacha -> shu kun
        (isin, pd.Timestamp("2023-08-01 18:30"), 5.0, -1.0),  # 17:00 dan keyin -> ertangi kun
    ], columns=["isin", "published", "importance", "tone"])
    return RawData(raw.bars, {}, raw.facts, raw.dividends, raw.usd, news), isin


def test_news_features_cutoff_and_coverage():
    raw, isin = _news_raw()
    panel, meta = build_panel(raw, [5])
    p = panel[panel["isin"] == isin].set_index("date")
    assert meta["news_coverage_from"] == "2023-06-01"
    # qamrov + 30 kundan oldin: noma'lum (0 emas)
    early = p.loc[p.index < "2023-07-01", "news_7"]
    assert len(early) and early.isna().all()
    d1, d2 = pd.Timestamp("2023-08-01"), pd.Timestamp("2023-08-02")
    if d1 in p.index:
        assert p.loc[d1, "news_7"] == 1 and p.loc[d1, "news_imp_30"] == 4 and p.loc[d1, "news_tone_30"] == 1
    if d2 in p.index:
        assert p.loc[d2, "news_7"] == 2 and p.loc[d2, "news_imp_30"] == 5 and p.loc[d2, "news_tone_30"] == 0
    assert (d1 in p.index) or (d2 in p.index)
    # boshqa qog'ozda yangilik yo'q -> 0
    other = panel[(panel["isin"] != isin) & (panel["date"] >= "2023-07-10")]
    assert len(other) and (other["news_7"] == 0).all()


def test_news_features_no_look_ahead():
    raw, isin = _news_raw()
    full, _ = build_panel(raw, [5])
    cut = pd.Timestamp("2023-08-01")
    part_raw = RawData(raw.bars[pd.to_datetime(raw.bars["date"]) <= cut], {}, raw.facts, raw.dividends,
                       raw.usd, raw.news[raw.news["published"] <= cut + pd.Timedelta(hours=17)])
    part, _ = build_panel(part_raw, [5])
    m = part.merge(full, on=["date", "isin"], suffixes=("_p", "_f"))
    for f in ("news_7", "news_imp_30", "news_tone_30"):
        assert np.allclose(m[f + "_p"].to_numpy(float), m[f + "_f"].to_numpy(float), equal_nan=True), f


def test_load_news_from_db(sf):
    from datetime import datetime
    from decimal import Decimal

    from uzma.ml.dataset import load_news
    from uzma.models.db import NewsAnalysis, NewsEntity, NewsItem, NewsSource

    now = datetime(2026, 3, 1, 12, 0)
    with sf.begin() as s:
        s.add_all([NewsSource(id=1, key="rss_x", name="X", kind="rss", url="u"),
                   NewsSource(id=2, key="facts", name="F", kind="openinfo_facts", url="u")])
        for nid, src, rel, imp, impact in [(1, 1, True, 4, "salbiy"), (2, 2, True, 5, "ijobiy"),
                                            (3, 1, False, 3, "ijobiy")]:
            s.add(NewsItem(id=nid, source_id=src, title=f"t{nid}", collected_at=now,
                           published_at=datetime(2026, 2, 28, 13, 0), content_hash=f"h{nid}",
                           status="analyzed"))
            s.add(NewsAnalysis(news_id=nid, relevant=rel, category="boshqa", impact=impact, importance=imp,
                               confidence=Decimal("0.8"), summary_uz="", sources_json="{}", layers="rules",
                               created_at=now))
            s.add(NewsEntity(news_id=nid, isin="UZ7011340005", confidence=Decimal("0.9"), method="ticker"))
    df = load_news(sf())
    # faqat bozorga oid, rasmiy fakt manbasi emas; UTC 13:00 -> Toshkent 18:00 (ertangi sessiya)
    assert df.to_dict("records") == [{"isin": "UZ7011340005", "published": pd.Timestamp("2026-02-28 18:00"),
                                      "importance": 4.0, "tone": -1.0}]
