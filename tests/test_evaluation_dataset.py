"""Frozen extraction scenarios and the production normalization boundary."""

import asyncio
import json
from pathlib import Path

import pytest
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel

ROOT = Path(__file__).resolve().parents[1]


def test_existing_dataset_selects_fifteen_and_keeps_blocked_context():
    from evals.dataset import load_dataset

    dataset = load_dataset(ROOT / "evals/extraction.json")
    assert len(dataset.cases) == 15
    assert dataset.blocked_ids == ["update-two-providers"]
    assert dataset.version == "1"
    assert len(dataset.sha256) == 64
    correction = next(
        case for case in dataset.cases if case.id == "update-corrected-day"
    )
    assert (
        correction.expected_suggestions[0].normalized_proposed_date.isoformat()
        == "2026-12-29"
    )
    assert correction.request.provider.name == "Dr. Kekoa Ejemplo"


@pytest.mark.parametrize(
    "change", ["duplicate", "invalid_request", "missing_id", "wrong_date"]
)
def test_invalid_expected_results_and_context_fail_closed(tmp_path, change):
    from evals.dataset import load_dataset

    source = json.loads((ROOT / "evals/extraction.json").read_text())
    case = source["cases"][0]
    if change == "duplicate":
        source["cases"].append(case.copy())
    elif change == "invalid_request":
        case["request"]["provider"]["proposed_start_date"] = "not a date"
    elif change == "missing_id":
        del case["id"]
    else:
        case["expected_suggestions"][1]["normalized_proposed_date"] = "2027-10-22"
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(source))
    with pytest.raises(ValueError):
        load_dataset(path)


def test_normalization_matches_application_without_second_generation(update_request):
    from app.agent import ExtractionResult
    from app.updates import normalize_update, process_update

    raw = ExtractionResult.model_validate(
        {
            "suggestions": [
                {
                    "requirement": "Drug screening",
                    "proposed_status": "Scheduled",
                    "supporting_text": "scheduled on the 18th",
                    "date": {"text": "the 18th", "day": 18},
                }
            ]
        }
    )
    original = update_request.model_dump()
    agent = Agent(
        TestModel(custom_output_args=raw.model_dump()), output_type=ExtractionResult
    )
    response = asyncio.run(process_update(update_request, agent))
    assert normalize_update(update_request, raw) == response
    assert update_request.model_dump() == original
    assert response.suggestions[0].proposed_date.isoformat() == "2026-12-18"
