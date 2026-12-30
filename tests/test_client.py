import httpx
import pytest

from tests.conftest import load_fixture
from uzma.clients.openinfo import OpenInfoClient, OpenInfoError, RateLimiter, parse_page


def make(settings, handler, sleeps=None):
    sleeps = sleeps if sleeps is not None else []
    return OpenInfoClient(settings, transport=httpx.MockTransport(handler),
                          sleep=sleeps.append)


def test_real_fixture_parses():
    page = parse_page(load_fixture("trade_results_page.json"))
    assert page.has_next is True
    assert page.count and page.count > 0
    assert len(page.results) == 5


def test_alt_pagination_format():
    page = parse_page({"current": 2, "previous_page": 1, "next_page": None, "results": [{}]})
    assert page.has_next is False
    page = parse_page({"current": 1, "next_page": 2, "results": [{}]})
    assert page.has_next is True


def test_trailing_slash_and_user_agent(settings):
    seen = {}

    def handler(req):
        seen["path"] = req.url.path
        seen["ua"] = req.headers["user-agent"]
        return httpx.Response(200, json={"results": [], "has_next": False, "count": 0})

    make(settings, handler).get_json("iuzse/stock-screener")
    assert seen["path"].endswith("/iuzse/stock-screener/")
    assert seen["ua"] == "uz-market-analyzer/0.1.0 (+test@example.com)"


def test_fetch_all_pages(settings):
    def handler(req):
        page = int(req.url.params["page"])
        return httpx.Response(200, json={"count": 3, "has_next": page < 2,
                                         "results": [{"n": page}] * (2 if page == 1 else 1)})

    items, count = make(settings, handler).fetch_all("x/")
    assert count == 3 and len(items) == 3


@pytest.mark.parametrize("bad_body", [{"error": "Upstream data unavailable"}, {}, None])
def test_200_with_error_body_is_retried(settings, bad_body):
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(200, json=bad_body)
        return httpx.Response(200, json={"results": [1], "has_next": False, "count": 1})

    sleeps = []
    data = make(settings, handler, sleeps).get_json("x/")
    assert data["results"] == [1]
    assert calls["n"] == 2
    assert any(s >= 2 for s in sleeps)  # backoff


def test_429_respects_retry_after(settings):
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "17"})
        return httpx.Response(200, json={"results": [], "has_next": False})

    sleeps = []
    make(settings, handler, sleeps).get_json("x/")
    assert any(17 <= s <= 19 for s in sleeps)


def test_404_not_retried(settings):
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(404)

    with pytest.raises(OpenInfoError):
        make(settings, handler).get_json("x/")
    assert calls["n"] == 1


def test_gives_up_after_max_retries(settings):
    def handler(req):
        return httpx.Response(503)

    client = make(settings, handler)
    with pytest.raises(OpenInfoError):
        client.get_json("x/")
    assert client.request_count == settings.max_retries


def test_rate_limiter_spacing():
    t = {"now": 0.0}
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        t["now"] += s

    lim = RateLimiter(60, clock=lambda: t["now"], sleep=sleep)
    for _ in range(3):
        lim.wait()
    assert sleeps == [1.0, 1.0]
