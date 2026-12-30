"""Openinfo API klienti (https://new-api.openinfo.uz/api/v2).

Fair use qoidalari (PROMPT.md, 2-bo'lim):
* bir vaqtda faqat 1 ta so'rov (lock), daqiqasiga <= N so'rov (default 60);
* 429 -> `Retry-After`ga amal qilish, aks holda exponential backoff + jitter;
* HTTP 200 bilan kelgan `{"error": ...}`, `{}` yoki `null` — xato deb qaraladi va qayta urinish;
* URL oxirida `/` bo'lishi shart.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import httpx
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
)

from uzma.config import Settings, get_settings

log = logging.getLogger(__name__)

MAX_PAGE_SIZE = 100  # trade-results bundan kattasini qaytarmaydi (tekshirilgan)
ABS_MAX_PAGE_SIZE = 500  # hujjatdagi eng katta qiymat (organizations, reports)


class OpenInfoError(Exception):
    """Qayta urinib bo'lmaydigan xato (masalan 404)."""


class RetryableError(OpenInfoError):
    """Qayta urinish mumkin bo'lgan xato (429, 5xx, tarmoq, bo'sh/xato body)."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class RateLimiter:
    """Oddiy interval limitchi: ketma-ket so'rovlar orasida kamida `60/rpm` soniya."""

    def __init__(
        self,
        per_minute: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.interval = 60.0 / per_minute
        self._clock = clock
        self._sleep = sleep
        self._next_at = 0.0

    def wait(self) -> None:
        now = self._clock()
        if now < self._next_at:
            self._sleep(self._next_at - now)
            now = self._next_at
        self._next_at = now + self.interval


@dataclass
class Page:
    results: list[dict[str, Any]]
    count: int | None
    has_next: bool


def parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def parse_page(data: Any) -> Page:
    """Ikkala ro'yxat formatini qo'llab-quvvatlaydi:
    `has_next/current_page` va `next_page/previous_page` (yoki DRF uslubidagi `next`)."""
    if not isinstance(data, dict):
        raise RetryableError(f"Kutilmagan javob turi: {type(data).__name__}")
    results = data.get("results")
    if results is None:
        results = []
    if not isinstance(results, list):
        raise RetryableError("`results` ro'yxat emas")
    if "has_next" in data:
        has_next = bool(data["has_next"])
    else:
        has_next = bool(data.get("next_page") or data.get("next"))
    count = data.get("count")
    try:
        count = int(count) if count is not None else None
    except (TypeError, ValueError):
        count = None
    return Page(results=results, count=count, has_next=has_next)


class OpenInfoClient:
    def __init__(
        self,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings or get_settings()
        self._sleep = sleep
        self._lock = threading.Lock()  # bir vaqtda faqat 1 ta so'rov
        self._limiter = RateLimiter(self.settings.max_requests_per_minute, clock, sleep)
        self._http = httpx.Client(
            base_url=self.settings.openinfo_base_url.rstrip("/") + "/",
            timeout=self.settings.http_timeout,
            headers={"User-Agent": self.settings.user_agent, "Accept": "application/json"},
            transport=transport,
            follow_redirects=False,
        )
        self.request_count = 0

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> OpenInfoClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # --- retry siyosati -------------------------------------------------
    def _wait(self, state: RetryCallState) -> float:
        exc = state.outcome.exception() if state.outcome else None
        backoff = min(120.0, 2.0 ** state.attempt_number) + random.uniform(0, 1.5)
        if isinstance(exc, RetryableError) and exc.retry_after is not None:
            return max(exc.retry_after, 1.0) + random.uniform(0, 1.0)
        return backoff

    @staticmethod
    def _normalize_path(path: str) -> str:
        path = path.lstrip("/")
        return path if path.endswith("/") else path + "/"

    def _request_once(self, path: str, params: dict[str, Any] | None) -> Any:
        with self._lock:
            self._limiter.wait()
            self.request_count += 1
            try:
                resp = self._http.get(path, params=params)
            except httpx.TransportError as e:
                raise RetryableError(f"Tarmoq xatosi: {e!r}") from e

        if resp.status_code == 429:
            raise RetryableError("429 Too Many Requests", parse_retry_after(resp.headers.get("Retry-After")))
        if resp.status_code >= 500:
            raise RetryableError(f"Server xatosi {resp.status_code}")
        if resp.status_code != 200:
            raise OpenInfoError(f"HTTP {resp.status_code}: {path} {params}")
        try:
            data = resp.json()
        except ValueError as e:
            raise RetryableError("Javob JSON emas") from e
        if data is None or data == {}:
            raise RetryableError("Bo'sh javob (200 + null/{})")
        if isinstance(data, dict) and "error" in data and "results" not in data:
            raise RetryableError(f"Upstream xatosi: {data.get('error')}")
        return data

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        path = self._normalize_path(path)
        retrying = Retrying(
            retry=retry_if_exception_type(RetryableError),
            stop=stop_after_attempt(self.settings.max_retries),
            wait=self._wait,
            sleep=self._sleep,
            reraise=True,
            before_sleep=lambda s: log.warning(
                "Qayta urinish %s (%s): %s", s.attempt_number, path,
                s.outcome.exception() if s.outcome else "",
            ),
        )
        return retrying(self._request_once, path, params)

    def iter_pages(
        self, path: str, params: dict[str, Any] | None = None, page_size: int = MAX_PAGE_SIZE
    ) -> Iterator[Page]:
        params = dict(params or {})
        params["page_size"] = min(page_size, ABS_MAX_PAGE_SIZE)
        page_no = 1
        while True:
            params["page"] = page_no
            page = parse_page(self.get_json(path, params))
            yield page
            if not page.has_next or not page.results:
                return
            page_no += 1

    def fetch_all(
        self, path: str, params: dict[str, Any] | None = None, page_size: int = MAX_PAGE_SIZE
    ) -> tuple[list[dict[str, Any]], int | None]:
        """Barcha sahifalarni o'qiydi. (natijalar, birinchi sahifadagi count) qaytaradi."""
        items: list[dict[str, Any]] = []
        count: int | None = None
        for i, page in enumerate(self.iter_pages(path, params, page_size)):
            if i == 0:
                count = page.count
            items.extend(page.results)
        return items, count

    # --- qulay metodlar ---------------------------------------------------
    def trade_results(self, day_from: str, day_to: str, market: str = "STK"):
        return self.fetch_all(
            "iuzse/trade-results/",
            {"mkt_id": market, "start_date": day_from, "end_date": day_to},
        )

    def stock_screener(self):
        return self.fetch_all("iuzse/stock-screener/")
