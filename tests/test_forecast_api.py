from datetime import date

import httpx
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from tests.conftest import FakeOpenInfo, trade
from uzma.analytics.forecast import forecast
from uzma.analytics.screener import score
from uzma.ingest import trades
from uzma.ingest.trades import IncompleteFetch

ISIN = "UZ7000000009"


class CountOff(FakeOpenInfo):
    """API kabi: count haqiqiy yozuvlar sonidan `off` ga farq qiladi."""

    def __init__(self, days, off):
        super().__init__(days)
        self.off = off

    def handler(self, request):
        resp = super().handler(request)
        data = resp.json()
        if "count" in data:
            data["count"] -= self.off
        return httpx.Response(200, json=data)


def _days(n):
    return {"2026-03-02": [trade(ISIN, "ZZZ", f"2026-03-02T10:{i // 60:02d}:{i % 60:02d}", 10, 1)
                           for i in range(n)]}


def test_small_count_mismatch_accepted_with_note(settings):
    with CountOff(_days(150), 1).client(settings) as c:
        records, note = trades.fetch_day(c, date(2026, 3, 2), "STK")
    assert len(records) == 150 and "count=149" in note


def test_large_count_mismatch_rejected(settings):
    with CountOff(_days(150), 20).client(settings) as c, pytest.raises(IncompleteFetch):
        trades.fetch_day(c, date(2026, 3, 2), "STK")


def test_forecast_band_and_backtest():
    rng = np.random.default_rng(1)
    closes = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, 300)))
    fc = forecast(pd.Series(closes), horizon=20)
    assert fc.low < fc.median < fc.high
    assert fc.path[0]["low"] == pytest.approx(closes[-1])
    assert 0 <= fc.prob_up <= 1 and fc.reliable
    assert fc.backtest_hit_rate is not None and 0 <= fc.backtest_hit_rate <= 1
    assert fc.band_coverage is not None and 0.5 < fc.band_coverage <= 1
    assert forecast(pd.Series(closes[:15])) is None  # tarix yetarli emas


def test_forecast_unreliable_when_illiquid():
    closes = pd.Series(np.linspace(100, 120, 100))
    assert forecast(closes, traded_share=0.2).reliable is False


def test_score_only_liquid():
    m = pd.DataFrame([
        dict(isin="A", traded_share_30=1.0, avg_daily_value_30=1e9, chg_1y=0.2, chg_1m=0.01,
             volatility_1y=0.2, max_drawdown_1y=-0.1),
        dict(isin="B", traded_share_30=0.9, avg_daily_value_30=1e6, chg_1y=-0.3, chg_1m=-0.1,
             volatility_1y=0.6, max_drawdown_1y=-0.5),
        dict(isin="C", traded_share_30=0.1, avg_daily_value_30=1e3, chg_1y=0.9, chg_1m=0.2,
             volatility_1y=0.1, max_drawdown_1y=-0.05),
    ])
    s = score(m).set_index("isin")
    assert s.loc["A", "score"] > s.loc["B", "score"]
    assert pd.isna(s.loc["C", "score"])  # likvid emas -> baholanmaydi


def _isolate(main, sf, settings, monkeypatch):
    """API faqat test bazasini va test sozlamalarini ishlatsin (haqiqiy data/uzma.db ga tegmasin)."""
    monkeypatch.setattr(main, "_sf", sf)
    monkeypatch.setattr(main, "_factory", lambda: sf)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    main._cache["key"] = None


def _seed_api(sf, settings):
    days = {d.strftime("%Y-%m-%d"): [trade(ISIN, "ZZZ", f"{d:%Y-%m-%d}T10:00:00", 100 + i, 5)]
            for i, d in enumerate(pd.bdate_range("2026-01-05", periods=40))}
    with FakeOpenInfo(days).client(settings) as c:
        trades.backfill(sf, c, date(2026, 1, 5), date(2026, 2, 28), settings=settings,
                        respect_window=False)


def test_api_endpoints(sf, settings, monkeypatch):
    days = {d.strftime("%Y-%m-%d"): [trade(ISIN, "ZZZ", f"{d:%Y-%m-%d}T10:00:00", 100 + i, 5)]
            for i, d in enumerate(pd.bdate_range("2026-01-05", periods=40))}
    with FakeOpenInfo(days).client(settings) as c:
        trades.backfill(sf, c, date(2026, 1, 5), date(2026, 2, 28), settings=settings,
                        respect_window=False)
    from uzma.api import main

    _isolate(main, sf, settings, monkeypatch)
    client = TestClient(main.app)
    ov = client.get("/api/overview").json()
    assert ov["meta"]["source"] == "openinfo.uz" and ov["top"][0]["ticker"] == "ZZZ"
    st = client.get("/api/stocks").json()
    assert st["stocks"][0]["score"] is not None
    d = client.get("/api/stocks/zzz").json()
    assert d["forecast"]["horizon"] == 20 and len(d["bars"]) == 40
    assert client.get("/api/stocks/NOPE").status_code == 404
    assert client.get("/api/status").status_code == 200
    assert d["events"] == [] and d["watched"] is False


def test_watchlist_api(sf, settings, monkeypatch):
    _seed_api(sf, settings)
    from uzma.api import main

    _isolate(main, sf, settings, monkeypatch)
    client = TestClient(main.app)
    assert client.get("/api/watchlist").json()["stocks"] == []
    assert client.post("/api/watchlist", json={"key": "zzz"}).json() == {"isin": ISIN, "added": True}
    assert client.post("/api/watchlist", json={"key": ISIN}).json()["added"] is False  # takror
    w = client.get("/api/watchlist").json()
    assert [s["ticker"] for s in w["stocks"]] == ["ZZZ"] and w["telegram_linked"] is False
    assert client.get("/api/stocks/ZZZ").json()["watched"] is True
    assert client.post("/api/watchlist", json={"key": "NOPE"}).status_code == 404
    assert client.post("/api/watchlist/remove", json={"key": "ZZZ"}).json()["removed"] is True
    assert client.get("/api/watchlist").json()["stocks"] == []


def test_watchlist_uses_admin_chat(sf, settings):
    from uzma import watchlist as wl
    from uzma.models.db import WatchItem

    settings.telegram_admin_chat_id = "777"
    assert wl.add(sf, settings, ISIN) is True
    with sf() as s:
        assert s.query(WatchItem).one().chat_id == 777  # Telegram ogohlantirishlari ham shu ro'yxatdan


def test_stock_events(sf):
    from datetime import datetime

    from uzma import watchlist as wl
    from uzma.models.db import Dividend, Fact

    with sf.begin() as s:
        s.add(Fact(id=1, organization_id=5, fact_number=32, title="Dividend hisoblandi",
                   pub_date=datetime(2026, 2, 3, 20, 0)))  # openinfo: mahalliy vaqt, siljitilmaydi
        s.add(Fact(id=4, organization_id=5, fact_number=2, title="Kichik e'lon",  # muhimlik 1: chiqmaydi
                   pub_date=datetime(2026, 2, 5, 6, 0)))
        s.add(Dividend(id=2, organization_id=5, pub_date=datetime(2026, 1, 10, 6), common_amount=12.5))
        s.add(Dividend(id=3, organization_id=5, pub_date=datetime(2024, 1, 10, 6), common_amount=1))  # eski
    ev = wl.stock_events(sf, ISIN, 5, "01", date(2025, 6, 1))
    assert [(e["kind"], e["date"]) for e in ev] == [("dividend", "2026-01-10"), ("fact", "2026-02-03")]
    assert "12.50" in ev[0]["title"]
    # imtiyozli aksiya: oddiy aksiya dividendi ko'rsatilmaydi
    assert [e["kind"] for e in wl.stock_events(sf, ISIN, 5, "02", date(2025, 6, 1))] == ["fact"]
    assert wl.stock_events(sf, ISIN, None, "01", date(2025, 6, 1)) == []


def test_forecast_reliable_is_plain_bool():
    # haqiqiy ma'lumotda traded_share numpy.float64 bo'ladi -> numpy.bool JSON'ga aylanmaydi (API 500)
    rng = np.random.default_rng(2)
    closes = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.02, 300))))
    fc = forecast(closes, horizon=20, traded_share=np.float64(0.9))
    assert type(fc.reliable) is bool and type(fc.to_dict()["reliable"]) is bool


def test_stock_events_news_tashkent_date(sf):
    from datetime import datetime
    from decimal import Decimal

    from uzma import watchlist as wl
    from uzma.models.db import NewsAnalysis, NewsEntity, NewsItem, NewsSource

    now = datetime(2026, 3, 1)
    with sf.begin() as s:
        s.add_all([NewsSource(id=1, key="rss", name="R", kind="rss", url="u"),
                   NewsSource(id=2, key="f", name="F", kind="openinfo_facts", url="u")])
        for nid, src, imp in [(1, 1, 4), (2, 1, 3), (3, 2, 5)]:  # 2: muhimligi past, 3: fakt manbasi
            s.add(NewsItem(id=nid, source_id=src, title=f"Yangilik {nid}", url=f"https://x/{nid}",
                           published_at=datetime(2026, 2, 10, 21, 0), collected_at=now,
                           content_hash=f"h{nid}", status="analyzed"))
            s.add(NewsAnalysis(news_id=nid, relevant=True, category="bitim", impact="ijobiy", importance=imp,
                               confidence=Decimal("0.7"), summary_uz="", sources_json="{}", layers="rules",
                               created_at=now))
            s.add(NewsEntity(news_id=nid, isin=ISIN, confidence=Decimal("0.9"), method="ticker"))
    ev = wl.stock_events(sf, ISIN, None, "01", date(2026, 1, 1))
    # UTC 21:00 -> Toshkent 02:00, ertasi kun
    assert ev == [{"date": "2026-02-11", "kind": "news", "importance": 4, "impact": "ijobiy",
                   "title": "Yangilik 1", "link": "https://x/1"}]


def test_backtest_is_honest_on_noise_and_trend():
    from uzma.analytics.forecast import backtest

    rng = np.random.default_rng(7)
    noise = np.cumsum(rng.normal(0, 0.02, 3000))  # driftsiz tasodifiy yurish
    r = backtest(noise, 20)
    assert 0.4 < r["direction_hits"] / r["directional"] < 0.6  # tanga tashlashdan yaxshi emas
    assert 0.72 < r["inside_band"] / r["samples"] < 0.88  # 80% oraliq ~80% holatda
    up = np.log(np.linspace(100, 300, 400))  # bir tekis o'sish
    r = backtest(up, 20)
    assert r["direction_hits"] == r["directional"] > 0


def test_recommendations_api(sf, settings, monkeypatch):
    _seed_api(sf, settings)
    from uzma.api import main

    _isolate(main, sf, settings, monkeypatch)
    main._rec_cache["key"] = None
    r = TestClient(main.app).get("/api/recommendations")
    assert r.status_code == 200
    d = r.json()
    assert d["universe"] >= 1 and "sotib oling" in d["note"]
    assert {"method_check", "momentum", "breadth", "growing", "falling"} <= set(d)
    # 40 kunlik tarix: oylik barqaror o'sish (narx har kuni +1) topiladi
    assert [c["stock"]["ticker"] for c in d["growing"]] == ["ZZZ"]
