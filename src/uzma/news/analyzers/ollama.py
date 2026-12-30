"""Mahalliy Ollama (`/api/chat`, JSON sxema bilan). Bepul, internetga ma'lumot chiqmaydi."""

from __future__ import annotations

import time

import httpx

from uzma.news.analyzers.base import (
    JSON_SCHEMA,
    SYSTEM_PROMPT,
    Analyzer,
    Candidate,
    LlmResult,
    parse_output,
    user_message,
)


class OllamaAnalyzer(Analyzer):
    backend = "ollama"

    def __init__(self, url: str, model: str, timeout: int = 90):
        self.url, self.model, self.timeout = url.rstrip("/"), model, timeout

    def analyze(self, title: str, text: str, candidates: list[Candidate], hints: str = "") -> LlmResult:
        payload = {"model": self.model, "stream": False, "format": JSON_SCHEMA,
                   "options": {"temperature": 0},
                   "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                {"role": "user", "content": user_message(title, text, candidates, hints)}]}
        t0 = time.monotonic()
        last = None
        for _ in range(2):  # 1 qayta urinish
            try:
                r = httpx.post(f"{self.url}/api/chat", json=payload, timeout=self.timeout)
                r.raise_for_status()
                d = r.json()
                out = parse_output(d["message"]["content"], candidates)
                return LlmResult(out, self.model, d.get("prompt_eval_count", 0), d.get("eval_count", 0),
                                 0.0, int((time.monotonic() - t0) * 1000), raw=out.model_dump())
            except (httpx.HTTPError, ValueError, KeyError) as e:
                last = e
        return LlmResult(None, self.model, latency_ms=int((time.monotonic() - t0) * 1000),
                         error=f"{type(last).__name__}: {last}"[:300])
