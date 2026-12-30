from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from uzma.copydb import check_lengths, copy_database
from uzma.database import make_engine, make_session_factory, upgrade_db
from uzma.models.db import DailyBar, IngestRun, Security, Trade


def _seed(url: str) -> None:
    engine = make_engine(url)
    upgrade_db(engine)
    with make_session_factory(engine)() as s:
        s.add(Security(isin="UZ7011340005", ticker="HMKB", short_name="Hamkorbank", market_id="STK"))
        s.add_all([Trade(isin="UZ7011340005", market_id="STK", board_id="G1",
                         trade_datetime=datetime(2025, 1, 2, 6, i), trade_date=date(2025, 1, 2), seq=i,
                         price=Decimal("12.5"), quantity=Decimal(100 + i), value=Decimal("1250"))
                   for i in range(30)])
        s.add(DailyBar(isin="UZ7011340005", date=date(2025, 1, 2), open=Decimal("12.5"),
                       high=Decimal("12.5"), low=Decimal("12.5"), close=Decimal("12.5"),
                       volume=Decimal(3000), value=Decimal("37500"), trades_count=30, traded=True))
        s.add(IngestRun(kind="backfill", endpoint="iuzse/trade-results", status="ok",
                        started_at=datetime(2025, 1, 2)))
        s.commit()
    engine.dispose()


def test_copy_database_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr("uzma.copydb.CHUNK", 7)  # bir nechta bo'lak
    src, dst = f"sqlite:///{tmp_path / 'a.db'}", f"sqlite:///{tmp_path / 'b.db'}"
    _seed(src)
    counts = copy_database(src, dst, progress=lambda _: None)
    assert counts["trades"] == 30 and counts["daily_bars"] == 1 and counts["securities"] == 1
    engine = make_engine(dst)
    with make_session_factory(engine)() as s:
        bar = s.scalars(select(DailyBar)).one()
        assert bar.close == Decimal("12.5") and bar.traded is True
        assert s.scalar(select(func.sum(Trade.quantity))) == sum(Decimal(100 + i) for i in range(30))
        # yangi yozuv id to'qnashmaydi
        s.add(IngestRun(kind="update", endpoint="x", status="ok", started_at=datetime(2025, 1, 3)))
        s.commit()
        assert s.scalar(select(func.count()).select_from(IngestRun)) == 2
    engine.dispose()


def test_copy_refuses_non_empty_target(tmp_path):
    src, dst = f"sqlite:///{tmp_path / 'a.db'}", f"sqlite:///{tmp_path / 'b.db'}"
    _seed(src)
    _seed(dst)
    with pytest.raises(ValueError, match="bo'sh emas"):
        copy_database(src, dst, progress=lambda _: None)


def test_check_lengths_finds_overflow(tmp_path):
    url = f"sqlite:///{tmp_path / 'a.db'}"
    _seed(url)
    engine = make_engine(url)
    with make_session_factory(engine)() as s:
        s.add(Security(isin="UZ0000000001", ticker="X" * 40, market_id="STK"))  # ticker String(16)
        s.commit()
    problems = check_lengths(engine)
    assert len(problems) == 1 and problems[0].startswith("securities.ticker")
