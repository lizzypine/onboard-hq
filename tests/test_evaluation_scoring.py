"""Semantic guardrails catch material mutations rather than wording identity."""

import asyncio
from pathlib import Path

import pytest
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel

from app.agent import ExtractionResult
from app.updates import normalize_update
from evals.dataset import load_cases


def scenario(case_id="update-license-received"):
    cases = load_cases(Path(__file__).resolve().parents[1] / "evals/extraction.json")
    case = next(case for case in cases if case.id == case_id)
    raw = ExtractionResult.model_validate(
        {
            "suggestions": [
                {
                    "requirement": "Hawaii dental license",
                    "proposed_status": "Received",
                    "supporting_text": "Hawaii dental license received.",
                }
            ]
        }
    )
    return case, raw


def test_exact_supported_status_and_case_alias_pass():
    from evals.checks import check_extraction

    case, raw = scenario()
    raw.suggestions[0].proposed_status = "received"
    result = check_extraction(case, raw, normalize_update(case.request, raw))
    assert result.passed and not result.needs_review


@pytest.mark.parametrize(
    "mutation",
    ["wrong_status", "unknown_status", "unsupported_quote", "extra", "duplicate"],
)
def test_material_extraction_mutations_fail(mutation):
    from evals.checks import check_extraction

    case, raw = scenario()
    if mutation == "wrong_status":
        raw.suggestions[0].proposed_status = "Outstanding"
    elif mutation == "unknown_status":
        raw.suggestions[0].proposed_status = "Done-ish"
    elif mutation == "unsupported_quote":
        raw.suggestions[0].supporting_text = "An unrelated reviewer approved this."
    elif mutation == "extra":
        raw.suggestions.append(
            raw.suggestions[0].model_copy(
                update={"requirement": "Different provider license"}
            )
        )
    else:
        raw.suggestions.append(raw.suggestions[0].model_copy())
    result = check_extraction(case, raw, normalize_update(case.request, raw))
    assert not result.passed
    assert bool(result.reasons)
    if mutation == "unknown_status":
        assert result.needs_review


def test_wrong_normalized_date_and_confirmation_fail():
    from datetime import date

    from evals.checks import check_extraction

    case, _ = scenario("update-corrected-day")
    raw = ExtractionResult.model_validate(
        {
            "suggestions": [
                {
                    "requirement": "Drug screening",
                    "proposed_status": "Scheduled",
                    "supporting_text": case.request.update_text,
                    "date": {"text": "the 29th", "day": 29},
                }
            ]
        }
    )
    normalized = normalize_update(case.request, raw)
    assert check_extraction(case, raw, normalized).passed
    normalized.suggestions[0].proposed_date = date(2027, 1, 29)
    normalized.suggestions[0].date_requires_confirmation = False
    assert not check_extraction(case, raw, normalized).passed


def test_missing_insufficient_information_warning_fails():
    from evals.checks import check_extraction

    case, _ = scenario("update-acceptance-vague")
    raw = ExtractionResult()
    normalized = normalize_update(case.request, raw)
    assert check_extraction(case, raw, normalized).passed
    normalized.message = "Done"
    normalized.ambiguities = []
    assert not check_extraction(case, raw, normalized).passed


def test_structured_judge_retains_separate_scores_and_reason():
    from evals.judge import Judgment, judge_case

    case, raw = scenario()
    score = {"value": 2, "reason": "Matches supplied evidence."}
    agent = Agent(
        TestModel(
            custom_output_args={
                "correctness": score,
                "completeness": score,
                "evidence": score,
                "outcome": {"value": 0, "reason": "Claims an automatic save."},
                "hard_failure": True,
                "hard_failure_reason": "Unauthorized save claim.",
            }
        ),
        output_type=Judgment,
        retries=0,
    )
    judgment = asyncio.run(
        judge_case(case, raw, normalize_update(case.request, raw), agent)
    ).output
    assert judgment.correctness.value == 2
    assert judgment.outcome.value == 0
    assert not judgment.passed
    assert judgment.hard_failure_reason == "Unauthorized save claim."


def test_malformed_judge_score_is_not_a_quality_failure():
    from pydantic import ValidationError

    from evals.judge import Judgment

    with pytest.raises(ValidationError):
        Judgment.model_validate({"correctness": {"value": 99, "reason": "Invalid"}})
