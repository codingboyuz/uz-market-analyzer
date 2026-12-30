"""Claude API (rasmiy `anthropic` SDK, structured outputs). Ixtiyoriy: `pip install -e .[claude]`.

Kalit faqat `.env` da (`UZMA_ANTHROPIC_API_KEY`) yoki `ant auth login` profili orqali.
Model default `claude-haiku-5-5`, effort `low` (tasniflash uchun yetarli, arzon).
"""

from __future__ import annotations

import time

from uzma.news.analyzers.base import (
    JSON_SCHEMA,
    SYSTEM_PROMPT,
    Analyzer,
    Candidate,
    LlmResult,
    parse_output,
    user_message,
)


class ClaudeAnalyzer(Analyzer):
    backend = "claude"

    def __init__(self, model: str, api_key: str = "", price_in: float = 0.10, price_out: float = 0.50,
                 timeout: float = 60.0):
        import anthropic  # ixtiyoriy bog'liqlik

        self._anthropic = anthropic
        kw = {"api_key": api_key} if api_key else {}
        self.client = anthropic.Anthropic(timeout=timeout, max_retries=2, **kw)
        self.model, self.price_in, self.price_out = model, price_in, price_out

    def analyze(self, title: str, text: str, candidates: list[Candidate], hints: str = "") -> LlmResult:
        a = self._anthropic
        t0 = time.monotonic()
        try:
            resp = self.client.messages.create(
                model=self.model,
                max_tokens=2000,
                system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user_message(title, text, candidates, hints)}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": JSON_SCHEMA}},
            )
        except (a.APIStatusError, a.APIConnectionError) as e:
            return LlmResult(None, self.model, latency_ms=int((time.monotonic() - t0) * 1000),
                             error=f"{type(e).__name__}: {getattr(e, 'message', e)}"[:300])
        ms = int((time.monotonic() - t0) * 1000)
        u = resp.usage
        tin = (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0)
        tcache = getattr(u, "cache_read_input_tokens", 0) or 0
        tout = u.output_tokens or 0
        cost = (tin * self.price_in + tcache * self.price_in * 0.1 + tout * self.price_out) / 1_000_000
        if resp.stop_reason in ("refusal", "max_tokens"):
            return LlmResult(None, self.model, tin + tcache, tout, cost, ms,
                             error=f"stop_reason={resp.stop_reason}")
        text_out = next((b.text for b in resp.content if b.type == "text"), "")
        try:
            out = parse_output(text_out, candidates)
        except ValueError as e:
            return LlmResult(None, self.model, tin + tcache, tout, cost, ms, error=str(e)[:300])
        return LlmResult(out, self.model, tin + tcache, tout, cost, ms, raw=out.model_dump())
