"""Telegram Bot API klienti (httpx, sinxron). Token hech qachon logga yozilmaydi."""

from __future__ import annotations

import logging
import re
import time
from typing import Any

import httpx

log = logging.getLogger(__name__)
MAX_LEN = 4000  # Telegram chegarasi 4096; zaxira bilan
_TOKEN_RX = re.compile(r"bot\d+:[A-Za-z0-9_-]+")


def redact(text: str) -> str:
    return _TOKEN_RX.sub("bot***", text)


class TelegramError(RuntimeError):
    pass


def split_message(text: str, limit: int = MAX_LEN) -> list[str]:
    """Uzun matnni qator chegarasida bo'lish (HTML teglar qator ichida yopiladi deb hisoblaymiz)."""
    if len(text) <= limit:
        return [text]
    parts, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:  # juda uzun bitta qator
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(line[:limit])
            line = line[limit:]
        if len(cur) + len(line) + 1 > limit:
            parts.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        parts.append(cur)
    return parts


class TelegramClient:
    def __init__(self, token: str, base_url: str = "https://api.telegram.org", *,
                 dry_run: bool = False, transport: httpx.BaseTransport | None = None,
                 max_retries: int = 3, sleep=time.sleep):
        if not token and not dry_run:
            raise TelegramError("UZMA_TELEGRAM_BOT_TOKEN .env da ko'rsatilmagan")
        self.dry_run = dry_run
        self.sent: list[tuple[int, str]] = []  # dry-run va testlar uchun
        self._base = f"{base_url.rstrip('/')}/bot{token}/"
        self._http = None if dry_run else httpx.Client(timeout=httpx.Timeout(10, read=45),
                                                        transport=transport)
        self._retries = max_retries
        self._sleep = sleep

    def close(self) -> None:
        if self._http:
            self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def call(self, method: str, payload: dict[str, Any] | None = None) -> Any:
        assert self._http is not None
        for attempt in range(self._retries + 1):
            try:
                r = self._http.post(self._base + method, json=payload or {})
            except httpx.HTTPError as e:
                if attempt >= self._retries:
                    raise TelegramError(f"{method}: tarmoq xatosi: {redact(repr(e))}") from None
                self._sleep(2 ** attempt)
                continue
            try:
                data = r.json()
            except ValueError:
                data = {"ok": False, "description": f"HTTP {r.status_code}"}
            if data.get("ok"):
                return data.get("result")
            retry_after = (data.get("parameters") or {}).get("retry_after")
            if (r.status_code == 429 or r.status_code >= 500) and attempt < self._retries:
                wait = min(float(retry_after or 2 ** attempt), 60)
                log.warning("Telegram %s: %s, %.0fs kutamiz", method, r.status_code, wait)
                self._sleep(wait)
                continue
            raise TelegramError(f"{method}: {r.status_code} {redact(str(data.get('description')))}")
        raise TelegramError(f"{method}: urinishlar tugadi")

    def send_message(self, chat_id: int, text: str) -> None:
        for part in split_message(text):
            if self.dry_run:
                self.sent.append((chat_id, part))
                print(f"--- [dry-run] chat {chat_id} ---\n{part}\n")
                continue
            self.call("sendMessage", {"chat_id": chat_id, "text": part, "parse_mode": "HTML",
                                      "link_preview_options": {"is_disabled": True}})
            self.sent.append((chat_id, part))

    def get_updates(self, offset: int | None, timeout: int = 30) -> list[dict]:
        payload: dict[str, Any] = {"timeout": timeout, "allowed_updates": ["message"]}
        if offset is not None:
            payload["offset"] = offset
        return self.call("getUpdates", payload) or []
