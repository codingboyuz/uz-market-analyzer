"""AI xarajatlari nazorati: `ai_usage` jurnali, kunlik/oylik byudjet, Ollama soatlik limiti."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from uzma.models.db import AiUsage


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def spent_usd(session, since: datetime) -> Decimal:
    v = session.execute(select(func.coalesce(func.sum(AiUsage.cost_usd), 0))
                        .where(AiUsage.at >= since)).scalar_one()
    return Decimal(str(v))


def calls_since(session, backend: str, since: datetime) -> int:
    return session.execute(select(func.count()).select_from(AiUsage)
                           .where(AiUsage.backend == backend, AiUsage.at >= since)).scalar_one()


def can_call(session, settings, backend: str) -> tuple[bool, str]:
    """LLM chaqirish mumkinmi (byudjet/limit). (ruxsat, sabab)."""
    now = _now()
    if backend == "ollama":
        n = calls_since(session, "ollama", now - timedelta(hours=1))
        if n >= settings.ollama_max_per_hour:
            return False, f"Ollama soatlik limiti ({settings.ollama_max_per_hour}) tugadi"
        return True, ""
    if backend == "claude":
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        month = day.replace(day=1)
        if spent_usd(session, day) >= Decimal(str(settings.ai_daily_budget_usd)):
            return False, "kunlik AI byudjeti tugadi"
        if spent_usd(session, month) >= Decimal(str(settings.ai_monthly_budget_usd)):
            return False, "oylik AI byudjeti tugadi"
        return True, ""
    return False, "LLM o'chiq"


def record(session, backend: str, model: str, news_id: int | None, input_tokens: int = 0,
           output_tokens: int = 0, cost_usd: float = 0.0, latency_ms: int = 0, ok: bool = True,
           error: str | None = None) -> None:
    session.add(AiUsage(at=_now(), backend=backend, model=model, news_id=news_id,
                        input_tokens=input_tokens, output_tokens=output_tokens,
                        cost_usd=Decimal(str(round(cost_usd, 6))), latency_ms=latency_ms,
                        ok=ok, error=(error or "")[:500] or None))
