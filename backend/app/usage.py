"""Cost tracking and cost brake for LLM calls.

- Every call is logged with tokens, latency and an estimated cost (llm_calls) – the
  basis of the cost page and of "what did this document cost?".
- Cost brake: hard daily limits on requests and tokens, enforced in our own code.
  Cloud budgets only send alerts, they never stop spending. Since DocFlow is the only
  thing holding the LLM credentials, counting every request here is a real cap.
"""

from contextvars import ContextVar
from datetime import date, datetime, timezone

from sqlalchemy import func, select

from .config import settings
from .db import SessionLocal
from .models import LlmCall, LlmUsage

# Which document the current LLM calls belong to. Set by the pipeline worker; a ContextVar
# keeps the value separate per worker thread, so two parallel documents don't mix.
current_document: ContextVar[int | None] = ContextVar("current_document", default=None)


class UsageLimitReached(RuntimeError):
    pass


def reserve_request() -> None:
    """Count one request for today, or refuse if the daily limit is reached.
    Called before every API call (also retries – each one costs money)."""
    with SessionLocal() as db:
        row = db.get(LlmUsage, date.today()) or LlmUsage(day=date.today(), requests=0, tokens=0)
        # Two workers can race here and overshoot by a request or two – fine for a cost brake.
        if row.requests >= settings.llm_daily_request_limit:
            raise UsageLimitReached(
                f"Tageslimit von {settings.llm_daily_request_limit} KI-Anfragen erreicht (Kostenbremse). "
                "Morgen erneut versuchen oder LLM_DAILY_REQUEST_LIMIT erhöhen."
            )
        # Tokens are what is billed – long documents use many per request.
        if row.tokens >= settings.llm_daily_token_limit:
            raise UsageLimitReached(
                f"Tageslimit von {settings.llm_daily_token_limit:,} Tokens erreicht (Kostenbremse). "
                "Morgen erneut versuchen oder LLM_DAILY_TOKEN_LIMIT erhöhen."
            )
        # Money is what matters in the end: a hard cap on this month's estimated cost
        if month_cost(db) >= settings.llm_monthly_cost_limit_usd:
            raise UsageLimitReached(
                f"Monatslimit von {settings.llm_monthly_cost_limit_usd:.2f} $ KI-Kosten erreicht (Kostenbremse). "
                "Ab dem 1. des nächsten Monats wieder möglich, oder LLM_MONTHLY_COST_LIMIT_USD erhöhen."
            )
        row.requests += 1
        db.add(row)
        db.commit()


def month_cost(db) -> float:
    """Estimated LLM cost since the 1st of the current month (UTC)."""
    start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(select(func.coalesce(func.sum(LlmCall.cost_usd), 0.0)).where(LlmCall.created_at >= start))


def estimate_cost(input_tokens: int, output_tokens: int, reasoning_tokens: int, model: str = "") -> float:
    price_in, price_out = settings.llm_model_prices.get(
        model, (settings.llm_price_input_per_m, settings.llm_price_output_per_m))
    return (input_tokens * price_in + (output_tokens + reasoning_tokens) * price_out) / 1_000_000


def record_call(purpose: str, model: str, input_tokens: int = 0, output_tokens: int = 0,
                reasoning_tokens: int = 0, latency_ms: int = 0, error: str | None = None) -> None:
    """Log one LLM call and add its tokens to today's cost-brake counter."""
    total = input_tokens + output_tokens + reasoning_tokens
    with SessionLocal() as db:
        db.add(LlmCall(
            document_id=current_document.get(), purpose=purpose, model=model,
            input_tokens=input_tokens, output_tokens=output_tokens, reasoning_tokens=reasoning_tokens,
            latency_ms=latency_ms, cost_usd=estimate_cost(input_tokens, output_tokens, reasoning_tokens, model),
            error=error[:500] if error else None,
        ))
        row = db.get(LlmUsage, date.today())
        if row:
            row.tokens += total
        db.commit()


def today_usage() -> dict:
    with SessionLocal() as db:
        row = db.get(LlmUsage, date.today())
        return {
            "day": date.today().isoformat(),
            "requests": row.requests if row else 0,
            "tokens": row.tokens if row else 0,
            "limit": settings.llm_daily_request_limit,
            "token_limit": settings.llm_daily_token_limit,
            "month_cost_usd": round(month_cost(db), 4),
            "month_limit_usd": settings.llm_monthly_cost_limit_usd,
            "model": settings.llm_model,
            "provider": "Vertex AI" if settings.vertex_project
            else "Gemini API" if "generativelanguage" in (settings.llm_base_url or "") else "OpenAI-kompatibel",
        }
