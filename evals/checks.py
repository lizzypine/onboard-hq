"""Conservative deterministic checks, with explicit status and warning aliases."""

from pydantic import Field

from app.agent import AnalyzeUpdateResponse, ExtractedSuggestion, ExtractionResult
from evals.models import EvaluationModel, ExpectedSuggestion, ExtractionCase

STATUS_ALIASES = {
    "received": {"received", "license received"},
    "signed": {"signed", "offer signed"},
    "scheduled": {"scheduled"},
    "submitted": {
        "submitted",
        "submitted; approval remains pending",
        "submitted, approval pending",
        "submitted (pending approval)",
        "submitted, pending approval",
    },
    "outstanding": {
        "outstanding",
        "still outstanding",
        "not received",
        "awaiting receipt",
    },
    "incomplete": {
        "incomplete",
        "returned for missing information",
        "returned for additional information",
    },
    "completed": {"completed", "complete", "finished"},
}
WARNING_ALIASES = {
    "update-date-unknown": ("missing", "unknown", "not supplied", "no complete date"),
    "update-relative-tuesday": (
        "relative",
        "unsupported",
        "weekday",
        "day is missing",
        "cannot resolve",
    ),
    "update-vague-with-start": (
        "insufficient",
        "no specific",
        "not enough information",
    ),
    "update-acceptance-vague": (
        "insufficient",
        "no specific",
        "not enough information",
    ),
    "update-diagram-example": (
        "yesterday",
        "unsupported",
        "day is missing",
        "cannot resolve",
    ),
}


class CheckResult(EvaluationModel):
    checks: dict[str, bool]
    reasons: list[str] = Field(default_factory=list)
    needs_review: bool = False

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(self.checks.values())


def key(value: str) -> str:
    return " ".join(value.casefold().split())


def status_meaning(value: str) -> str | None:
    normalized = key(value)
    return next(
        (
            meaning
            for meaning, aliases in STATUS_ALIASES.items()
            if normalized in aliases
        ),
        None,
    )


def _components(value) -> tuple[int | None, int | None, int | None]:
    return (
        (value.year, value.month, value.day)
        if value is not None
        else (None, None, None)
    )


def _item_checks(
    expected: ExpectedSuggestion, raw: ExtractedSuggestion, saved, text: str
) -> dict[str, bool]:
    return {
        "status": status_meaning(raw.proposed_status) is not None
        and status_meaning(raw.proposed_status)
        in {status_meaning(value) for value in expected.accepted_status_meanings},
        "quote": raw.supporting_text in text
        and key(expected.supporting_text_contains) in key(raw.supporting_text),
        "stated_date": _components(raw.date)
        == _components(expected.stated_date_components),
        "normalized_date": saved.proposed_date == expected.normalized_proposed_date,
        "confirmation": saved.date_requires_confirmation
        == expected.date_requires_confirmation,
    }


def check_extraction(
    case: ExtractionCase, raw: ExtractionResult, normalized: AnalyzeUpdateResponse
) -> CheckResult:
    expected = {key(item.requirement): item for item in case.expected_suggestions}
    actual = {key(item.requirement): item for item in raw.suggestions}
    saved = {key(item.requirement): item for item in normalized.suggestions}
    checks = {
        "raw_scope": actual.keys() == expected.keys(),
        "normalized_scope": saved.keys() == expected.keys(),
        "no_duplicates": len(actual) == len(raw.suggestions)
        and len(saved) == len(normalized.suggestions),
    }
    for name in expected.keys() & actual.keys() & saved.keys():
        checks.update(
            {
                f"{name}:{field}": passed
                for field, passed in _item_checks(
                    expected[name], actual[name], saved[name], case.request.update_text
                ).items()
            }
        )
    if case.required_warnings:
        wording = key(" ".join([normalized.message, *normalized.ambiguities]))
        checks["required_warning"] = any(
            alias in wording for alias in WARNING_ALIASES[case.id]
        )
    return CheckResult(
        checks=checks,
        reasons=[name for name, passed in checks.items() if not passed],
        needs_review=any(
            status_meaning(item.proposed_status) is None for item in raw.suggestions
        ),
    )
