"""Enforce the exact approved live dataset, model and durable retention scope."""

import json
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from evals.artifacts import checksum
from evals.models import DatasetSnapshot, ExtractionCase

APPROVED_MODEL = "gpt-6-luna"
APPROVED_DATASET_SHA256 = (
    "90f90b101d1d82b65c4cf94ab2ac06e0401ca6dbeee7de94be044001757feda2"
)
APPROVED_IDS = [
    "update-combined-example",
    "update-license-received",
    "update-screen-date",
    "update-credentialing-submitted",
    "update-ned-waiting",
    "update-two-requirements",
    "update-date-unknown",
    "update-relative-tuesday",
    "update-corrected-day",
    "update-credentialing-reversal",
    "update-vague-with-start",
    "update-acceptance-license",
    "update-acceptance-multiple",
    "update-acceptance-vague",
    "update-diagram-example",
]


def validate_gateway_url(value: str) -> None:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Evaluation gateway must be a valid HTTP(S) base URL.")
    if (
        parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "Evaluation gateway URLs cannot contain credentials, queries or fragments."
        )


def primary_checkout(root: Path) -> Path:
    result = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return Path(result.stdout.strip()).parent.resolve()


def validate_live_scope(
    snapshot: DatasetSnapshot, model: str, settings: dict, output: Path, primary: Path
) -> Path:
    if (
        snapshot.sha256 != APPROVED_DATASET_SHA256
        or checksum(snapshot.source_text) != APPROVED_DATASET_SHA256
        or snapshot.version != "1"
    ):
        raise ValueError("Live extraction dataset differs from the approved snapshot.")
    if [case.id for case in snapshot.cases] != APPROVED_IDS or snapshot.blocked_ids != [
        "update-two-providers"
    ]:
        raise ValueError("Live extraction selection differs from the approved cases.")
    original = json.loads(snapshot.source_text)
    expected = [
        ExtractionCase.model_validate(case)
        for case in original["cases"]
        if case["evaluation_status"] != "blocked"
    ]
    if snapshot.cases != expected:
        raise ValueError("Live extraction context differs from its frozen snapshot.")
    if model != APPROVED_MODEL or settings != {
        "max_tokens": 2048,
        "timeout": 60,
        "openai_reasoning_effort": "none",
    }:
        raise ValueError("Live model/settings differ from the approved comparison.")
    base = (primary / ".superpowers/evaluations").resolve()
    target = output.resolve()
    if target == base or not target.is_relative_to(base):
        raise ValueError(
            "Retain live evaluations under the primary checkout's private evaluation directory."
        )
    return target
