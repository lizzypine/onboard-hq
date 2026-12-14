"""Request-local generation ceilings without mutating shared model settings."""

from contextvars import ContextVar

from pydantic_ai.models.openai import OpenAIChatModelSettings

from app.demo_models import DEMO_LIMITS

demo_generation_active: ContextVar[bool] = ContextVar(
    "demo_generation_active", default=False
)


def apply_demo_generation_limits(
    settings: OpenAIChatModelSettings | None,
) -> OpenAIChatModelSettings | None:
    if not demo_generation_active.get():
        return settings
    merged: OpenAIChatModelSettings = {**(settings or {})}
    merged["max_tokens"] = min(
        merged.get("max_tokens") or DEMO_LIMITS.max_output_tokens,
        DEMO_LIMITS.max_output_tokens,
    )
    return merged
