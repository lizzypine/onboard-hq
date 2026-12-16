"""One shared, non-replenishing request ceiling across both evaluation runs."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


class CallBudgetExceeded(RuntimeError):
    pass


@dataclass
class CallBudget:
    limit: int = 60
    used: int = 0
    stopped: bool = False
    on_reserve: Callable[[dict[str, Any]], None] | None = None

    def __post_init__(self) -> None:
        if not 1 <= self.limit <= 60 or self.used != 0:
            raise ValueError("Evaluation budget must start unused and be at most 60.")

    def reserve(self, stage: str, *, case_id: str = "", variant: str = "") -> None:
        if stage not in {"generation", "judge"}:
            raise ValueError("Unknown model stage.")
        if self.stopped or self.used >= self.limit:
            raise CallBudgetExceeded("Evaluation model-call budget exhausted.")
        if self.on_reserve is not None:
            self.on_reserve(
                {
                    "number": self.used + 1,
                    "stage": stage,
                    "case_id": case_id,
                    "variant": variant,
                    "reserved_at": datetime.now(UTC).isoformat(),
                }
            )
        self.used += 1

    def halt(self) -> None:
        self.stopped = True
