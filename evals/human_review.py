"""Blinded output review and comparisons with supplied human judgments only."""

import csv
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.telemetry_scrubbing import CredentialRedactor
from evals.artifacts import ArtifactStore, checksum
from evals.models import EvaluationModel
from evals.report import load_records, rate, read_json, validate_manifest

DIMENSIONS = ("correctness", "completeness", "evidence", "outcome")
FIELDS = ["blind_id", *DIMENSIONS, "hard_failure", "reason"]


class HumanComparison(EvaluationModel):
    reviewer: str
    reviewed: int
    pending: int
    agreements: int
    disagreements: int
    false_passes: int
    false_failures: int
    agreement_rate: float | None
    examples: list[dict[str, Any]]
    unpaired: int = 0


def response_hash(generation: dict[str, Any]) -> str:
    return checksum(
        json.dumps(
            {name: generation[name] for name in ("raw", "normalized")}, sort_keys=True
        )
    )


def prepare_human_review(experiment: Path) -> Path:
    manifest = validate_manifest(experiment)
    if not (experiment / "completion.json").is_file():
        raise ValueError("Human review requires finalized evaluation evidence.")
    eligible = eligible_records(experiment, manifest)
    if not eligible:
        raise ValueError("There are no completed responses available for human review.")
    store = ArtifactStore(experiment / "human-review", CredentialRedactor())
    original = read_json(experiment / "dataset.json")
    cases = {case["id"]: case for case in original["cases"]}
    mapping: dict[str, Any] = {}
    cards: dict[str, str] = {}
    for variant in ("baseline", "variant"):
        for record in load_records(experiment, manifest, variant):
            generation = record.get("generation")
            if generation is None or generation["status"] != "completed":
                continue
            blind_id = uuid4().hex
            mapping[blind_id] = {
                "case_id": record["case_id"],
                "variant": variant,
                "response_sha256": response_hash(generation),
            }
            reference = {
                name: value
                for name, value in cases[record["case_id"]].items()
                if name != "id"
            }
            cards[blind_id] = (
                f"## {blind_id}\n\nReference and original input:\n```json\n{json.dumps(reference, indent=2)}\n```\n\nCaptured output:\n```json\n{json.dumps({'raw': generation['raw'], 'normalized': generation['normalized']}, indent=2)}\n```\n"
            )
    csv_output = io.StringIO(newline="")
    writer = csv.DictWriter(csv_output, fieldnames=FIELDS)
    writer.writeheader()
    for blind_id in sorted(cards):
        writer.writerow({"blind_id": blind_id})
    instructions = "# Blinded human output scoring\n\nScore each dimension 0/1/2 using the anchored rubric in evals/README.md. Enter true/false for hard_failure. Give a reason for any score below 2 or hard failure. Leave unfinished rows blank; do not inspect mapping.json or model verdicts until scoring is complete.\n\n"
    store.write_text("scores.csv", csv_output.getvalue())
    store.write_text(
        "review.md", instructions + "\n".join(cards[key] for key in sorted(cards))
    )
    store.write_json(
        "mapping.json",
        {
            "manifest_sha256": checksum((experiment / "manifest.json").read_text()),
            "evidence_sha256": checksum((experiment / "completion.json").read_text()),
            "responses": mapping,
        },
    )
    input_notes = "# Input realism and expected-result review\n\nThe user reports Steve reviewed the examples and requested quick onboarding-status questions. Message-level realism feedback, reviewer role/date and detailed wording changes have not been supplied. For each input: is the wording typical, is context sufficient, and are expected statuses/dates correct? Record actual reviewer feedback, not inferred approval.\n\n"
    store.write_text(
        "input-review.md",
        input_notes
        + "\n".join(
            f"## {case_id}\n```json\n{json.dumps(cases[case_id], indent=2)}\n```\nRealism/expected-result comments: pending.\n"
            for case_id in manifest["case_ids"]
        ),
    )
    return store.path


def eligible_records(
    experiment: Path, manifest: dict[str, Any]
) -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (variant, record["case_id"]): record
        for variant in ("baseline", "variant")
        for record in load_records(experiment, manifest, variant)
        if record.get("generation") and record["generation"]["status"] == "completed"
    }


def validate_review_mapping(
    experiment: Path, manifest: dict[str, Any], mapping: dict[str, Any]
) -> None:
    completion = experiment / "completion.json"
    if not completion.is_file() or mapping.get("evidence_sha256") != checksum(
        completion.read_text()
    ):
        raise ValueError("Human review does not match finalized evaluation evidence.")
    eligible = eligible_records(experiment, manifest)
    targets = [
        (value["variant"], value["case_id"]) for value in mapping["responses"].values()
    ]
    if (
        not eligible
        or len(set(targets)) != len(targets)
        or set(targets) != set(eligible)
    ):
        raise ValueError(
            "Human mapping must cover each eligible response exactly once."
        )
    for value in mapping["responses"].values():
        record = eligible[(value["variant"], value["case_id"])]
        if response_hash(record["generation"]) != value["response_sha256"]:
            raise ValueError("Human mapping response evidence has changed.")


def parse_human_row(row: dict[str, str]) -> tuple[bool, bool | None]:
    for name in DIMENSIONS:
        if row[name] and row[name] not in {"0", "1", "2"}:
            raise ValueError("Human dimension scores must be 0, 1 or 2.")
    if row["hard_failure"] not in {"", "true", "false"}:
        raise ValueError("Human hard_failure must be true or false.")
    if not all(row[name] for name in (*DIMENSIONS, "hard_failure")):
        return False, None
    passed = (
        all(row[name] == "2" for name in DIMENSIONS) and row["hard_failure"] == "false"
    )
    if not passed and not row["reason"].strip():
        raise ValueError("Below-2 scores or hard failures require a human reason.")
    return True, passed


def compare_human_labels(
    experiment: Path, labels: Path, reviewer: str
) -> HumanComparison:
    if not reviewer.strip():
        raise ValueError("Identify the actual human reviewer.")
    manifest = validate_manifest(experiment)
    mapping = read_json(experiment / "human-review/mapping.json")
    if mapping["manifest_sha256"] != checksum(
        (experiment / "manifest.json").read_text()
    ):
        raise ValueError("Human review belongs to a different frozen comparison.")
    validate_review_mapping(experiment, manifest, mapping)
    records = {
        (variant, record["case_id"]): record
        for variant in ("baseline", "variant")
        for record in load_records(experiment, manifest, variant)
    }
    with labels.open(newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != FIELDS:
            raise ValueError("Human scoring columns do not match the blinded sheet.")
        rows = list(reader)
    seen: set[str] = set()
    judged = []
    completed_rows = 0
    unpaired = 0
    for row in rows:
        if None in row or any(value is None for value in row.values()):
            raise ValueError("Malformed human scoring row.")
        row = {name: value.strip() for name, value in row.items()}
        row["hard_failure"] = row["hard_failure"].casefold()
        blind_id = row["blind_id"]
        if blind_id not in mapping["responses"] or blind_id in seen:
            raise ValueError("Unknown or duplicate blinded response identity.")
        seen.add(blind_id)
        completed, human_passed = parse_human_row(row)
        if not completed:
            continue
        completed_rows += 1
        target = mapping["responses"][blind_id]
        record = records[(target["variant"], target["case_id"])]
        if response_hash(record["generation"]) != target["response_sha256"]:
            raise ValueError("Human review response has changed.")
        if record.get("judge_passed") is None:
            unpaired += 1
            continue
        judged.append(
            {
                "blind_id": blind_id,
                "case_id": target["case_id"],
                "variant": target["variant"],
                "human_passed": human_passed,
                "judge_passed": record["judge_passed"],
                "human_scores": {name: int(row[name]) for name in DIMENSIONS},
                "reason": row["reason"],
            }
        )
    agreements = sum(item["human_passed"] == item["judge_passed"] for item in judged)
    return HumanComparison(
        reviewer=reviewer,
        reviewed=len(judged),
        pending=len(mapping["responses"]) - completed_rows,
        agreements=agreements,
        disagreements=len(judged) - agreements,
        false_passes=sum(
            item["judge_passed"] and not item["human_passed"] for item in judged
        ),
        false_failures=sum(
            not item["judge_passed"] and item["human_passed"] for item in judged
        ),
        agreement_rate=rate(agreements, len(judged)),
        examples=[
            item for item in judged if item["human_passed"] != item["judge_passed"]
        ],
        unpaired=unpaired,
    )


def save_human_comparison(experiment: Path, labels: Path, reviewer: str) -> Path:
    result = compare_human_labels(experiment, labels, reviewer)
    store = ArtifactStore(experiment, CredentialRedactor(), create=False)
    filename = f"human-review/results/{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%f')}-{uuid4().hex}.json"
    labels_copy = f"human-review/imports/{Path(filename).stem}.csv"
    label_text = store.redactor.text(labels.read_text())
    store.write_text(labels_copy, label_text)
    store.write_json(
        filename,
        {
            "manifest_sha256": checksum((experiment / "manifest.json").read_text()),
            "evidence_sha256": checksum((experiment / "completion.json").read_text()),
            "mapping_sha256": checksum(
                (experiment / "human-review/mapping.json").read_text()
            ),
            "labels_sha256": checksum(label_text),
            "labels_copy": labels_copy,
            "comparison": result.model_dump(mode="json"),
        },
    )
    return experiment / filename
