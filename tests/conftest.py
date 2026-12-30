from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from uzma.clients.openinfo import OpenInfoClient
from uzma.config import Settings
from uzma.database import make_engine, make_session_factory, upgrade_db

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(database_url=f"sqlite:///{tmp_path / 'test.db'}", max_requests_per_minute=60,
                    contact="test@example.com", _env_file=None)


@pytest.fixture
def sf(settings):
    engine = make_engine(settings.database_url)
    upgrade_db(engine)
    yield make_session_factory(engine)
    engine.dispose()


def trade(isin, ticker, dt, price, qty, board="G1", stock_type="01"):
    return {"issuer_full_name": f"<{ticker}> AJ", "issuer_short_name": f"<{ticker}> AJ",
            "stock_type": stock_type, "ticker": ticker, "trade_datetime": dt, "isin_code": isin,
            "market_id": "STK", "board_id": board, "trade_price": price, "trade_quantity": qty,
            "trading_value": float(price) * float(qty)}


class FakeOpenInfo:
    """trade-results/ ni sahifalab qaytaradigan soxta server (API kabi yangidan eskiga)."""

    def __init__(self, days: dict[str, list[dict]]):
        self.days = days
        self.calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url))
        url = urlparse(str(request.url))
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path.endswith("/iuzse/trade-results/"):
            rows = sorted(self.days.get(q["start_date"], []),
                          key=lambda r: r["trade_datetime"], reverse=True)
        elif url.path.endswith("/iuzse/stock-screener/"):
            rows = load_fixture("stock_screener_page.json")["results"]
        else:
            return httpx.Response(404, text="Not Found")
        size, page = int(q.get("page_size", 100)), int(q.get("page", 1))
        chunk = rows[(page - 1) * size: page * size]
        total_pages = max(1, -(-len(rows) // size))
        return httpx.Response(200, json={
            "count": len(rows), "total_pages": total_pages, "page_size": size,
            "current_page": page, "has_previous": page > 1, "has_next": page < total_pages,
            "results": chunk})

    def client(self, settings) -> OpenInfoClient:
        return OpenInfoClient(settings, transport=httpx.MockTransport(self.handler),
                              sleep=lambda s: None)
