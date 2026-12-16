"""Load existing fictional cases and check expectations against approved policy."""

import hashlib
import json
from pathlib import Path

from app.agent import AnalyzeUpdateRequest
from app.rules.dates import resolve_date
from evals.models import DatasetSnapshot, ExtractionCase


def validate_case(case: ExtractionCase) -> None:
    names = {item.name for item in case.request.provider.requirements}
    seen: set[str] = set()
    for expected in case.expected_suggestions:
        if expected.requirement not in names or expected.requirement in seen:
            raise ValueError("Expected suggestion scope is invalid.")
        seen.add(expected.requirement)
        if expected.supporting_text_contains not in case.request.update_text:
            raise ValueError("Expected supporting text is not in the original update.")
        components = expected.stated_date_components
        if components is not None:
            resolved = resolve_date(
                **components.model_dump(),
                proposed_start_date=case.request.provider.proposed_start_date,
            )
            if (resolved.proposed_date, resolved.inferred) != (
                expected.normalized_proposed_date,
                expected.date_requires_confirmation,
            ):
                raise ValueError(
                    "Expected date conflicts with the approved date policy."
                )
        elif expected.normalized_proposed_date or expected.date_requires_confirmation:
            raise ValueError("Expected date has no stated components.")


def load_dataset(path: Path) -> DatasetSnapshot:
    content = path.read_bytes()
    source = json.loads(content)
    ids = [case.get("id") for case in source["cases"]]
    if not all(isinstance(value, str) and value for value in ids) or len(
        set(ids)
    ) != len(ids):
        raise ValueError("Case identities must be present and unique.")
    cases: list[ExtractionCase] = []
    blocked: list[str] = []
    for item in source["cases"]:
        if item["evaluation_status"] == "blocked":
            AnalyzeUpdateRequest.model_validate(item["request"])
            blocked.append(item["id"])
            continue
        case = ExtractionCase.model_validate(item)
        validate_case(case)
        cases.append(case)
    if len(cases) != 15:
        raise ValueError(
            "This comparison requires exactly 15 unblocked extraction cases."
        )
    return DatasetSnapshot(
        version=source["dataset_version"],
        sha256=hashlib.sha256(content).hexdigest(),
        cases=cases,
        blocked_ids=blocked,
        source_text=content.decode(),
    )


def load_cases(path: Path) -> list[ExtractionCase]:
    return load_dataset(path).cases
