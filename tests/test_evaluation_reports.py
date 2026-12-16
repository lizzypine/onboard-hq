"""Reporting preserves denominators, comparison identity and actual human input."""

import asyncio
import csv
import json
from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from evals.runner import EvaluationConfig, run_comparison

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def experiment(tmp_path, request):
    root = tmp_path / "comparison"
    score = {
        "value": getattr(request, "param", 2),
        "reason": "Synthetic engineering fixture.",
    }
    judgment = {
        name: score for name in ("correctness", "completeness", "evidence", "outcome")
    } | {"hard_failure": False, "hard_failure_reason": ""}
    asyncio.run(
        run_comparison(
            EvaluationConfig(
                dataset_path=ROOT / "evals/extraction.json",
                output_dir=root,
                model_name="test",
            ),
            TestModel(custom_output_args={"suggestions": [], "ambiguities": []}),
            TestModel(custom_output_args=judgment),
        )
    )
    return root


@pytest.mark.parametrize(
    "experiment,false_failures,unpaired,agreement",
    [(0, 1, 0, 0), (99, 0, 1, None)],
    indirect=["experiment"],
)
def test_human_pass_distinguishes_false_failure_from_missing_judge(
    experiment, false_failures, unpaired, agreement
):
    from evals.human_review import compare_human_labels, prepare_human_review

    sheet = prepare_human_review(experiment)
    with (sheet / "scores.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    rows[0].update(
        correctness="2",
        completeness="2",
        evidence="2",
        outcome="2",
        hard_failure="false",
    )
    labels = experiment / "human-pass.csv"
    with labels.open("w") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    result = compare_human_labels(experiment, labels, "Synthetic human fixture")
    assert result.false_failures == false_failures
    assert result.unpaired == unpaired
    assert result.agreement_rate == agreement
    assert result.pending == 29


def test_report_separates_judge_deterministic_and_combined_counts(experiment):
    from evals.report import build_report

    report = build_report(experiment)
    baseline = report.variants["baseline"]
    assert baseline.planned == 15
    assert baseline.judge_passed == 15
    assert baseline.passed == 2
    assert baseline.failed == 13
    assert baseline.pass_rate == pytest.approx(2 / 15)
    assert report.blocked == 1
    assert report.human_comparison == "pending"


def test_partial_run_keeps_execution_failures_separate_from_not_run(experiment):
    from evals.report import build_report

    (experiment / "completion.json").unlink()
    for file in (experiment / "variant").glob("*.json"):
        file.unlink()
    for file in (experiment / "attempts/variant").rglob("*.json"):
        file.unlink()
    for file in (experiment / "calls").glob("*.json"):
        if json.loads(file.read_text())["variant"] == "variant":
            file.unlink()
    report = build_report(experiment)
    assert report.variants["variant"].not_run == 15
    assert report.variants["variant"].pass_rate is None
    assert report.variants["variant"].end_to_end_rate is None
    (experiment / "calls/00031.json").write_text(
        json.dumps(
            {
                "variant": "variant",
                "case_id": "update-license-received",
                "stage": "generation",
            }
        )
    )
    report = build_report(experiment)
    assert report.variants["variant"].execution_failed == 1
    assert report.variants["variant"].not_run == 14


def test_changed_frozen_evidence_is_rejected(experiment):
    from evals.report import build_report

    with (experiment / "dataset.json").open("a") as handle:
        handle.write(" ")
    with pytest.raises(ValueError, match="snapshot"):
        build_report(experiment)


def test_completed_response_edits_are_detected(experiment):
    from evals.report import build_report

    path = next((experiment / "baseline").glob("*.json"))
    path.write_text(path.read_text() + " ")
    with pytest.raises(ValueError, match="artifact"):
        build_report(experiment)


def test_replay_uses_frozen_prompt_delta_not_future_code(experiment, monkeypatch):
    from evals import prompts

    monkeypatch.setattr(prompts, "PROMPT_DELTA", "A different future prompt.")
    from evals import report

    monkeypatch.setattr(
        report, "PROMPT_DELTA", "A different future prompt.", raising=False
    )
    assert report.build_report(experiment).variants["baseline"].planned == 15


def test_blinded_scores_compare_actual_judge_false_passes(experiment):
    from evals.human_review import compare_human_labels, prepare_human_review

    sheet = prepare_human_review(experiment)
    rows = list(csv.DictReader((sheet / "scores.csv").open()))
    assert len(rows) == 30
    assert "variant" not in rows[0] and "judge_passed" not in rows[0]
    assert "Judge verdict" not in (sheet / "review.md").read_text()
    assert len({row["blind_id"] for row in rows}) == 30
    rows[0].update(
        correctness="0",
        completeness="2",
        evidence="2",
        outcome="2",
        hard_failure="false",
        reason="Incorrect synthetic status.",
    )
    labels = experiment / "human-labels.csv"
    with labels.open("w") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    result = compare_human_labels(
        experiment, labels, reviewer="Synthetic human fixture"
    )
    assert result.reviewed == 1
    assert result.pending == 29
    assert result.false_passes == 1
    assert result.agreement_rate == 0


@pytest.mark.parametrize("mutation", ["unknown", "duplicate", "invalid_score"])
def test_invalid_human_labels_cannot_join_silently(experiment, mutation):
    from evals.human_review import compare_human_labels, prepare_human_review

    sheet = prepare_human_review(experiment)
    rows = list(csv.DictReader((sheet / "scores.csv").open()))
    if mutation == "unknown":
        rows[0]["blind_id"] = "not-a-real-response"
    elif mutation == "duplicate":
        rows.append(rows[0].copy())
    else:
        rows[0]["correctness"] = "3"
    labels = experiment / "invalid.csv"
    with labels.open("w") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError):
        compare_human_labels(experiment, labels, reviewer="Synthetic human fixture")


def test_blank_human_import_remains_pending_and_retains_labels(experiment):
    from evals.human_review import prepare_human_review, save_human_comparison
    from evals.report import build_report

    sheet = prepare_human_review(experiment)
    result_path = save_human_comparison(
        experiment, sheet / "scores.csv", "Synthetic human fixture"
    )
    imported = json.loads(result_path.read_text())
    assert imported["comparison"]["reviewed"] == 0
    assert imported["comparison"]["agreement_rate"] is None
    assert (experiment / imported["labels_copy"]).read_text() == (
        sheet / "scores.csv"
    ).read_text()
    assert build_report(experiment).human_comparison == "pending"


def test_offline_commands_create_chart_without_live_initialization(
    experiment, tmp_path, monkeypatch
):
    from xml.etree import ElementTree

    from evals import __main__ as cli

    def forbidden(*args, **kwargs):
        raise AssertionError("Offline commands cannot initialize live services.")

    monkeypatch.setattr(cli, "configured_chat_model", forbidden)
    monkeypatch.setattr(cli, "configure_evaluation_telemetry", forbidden)
    destination = tmp_path / "report"
    assert cli.main(["report", str(experiment), "--output", str(destination)]) == 0
    assert ElementTree.fromstring(
        (destination / "comparison.svg").read_bytes()
    ).tag.endswith("svg")
    assert cli.main(["review-sheet", str(experiment)]) == 0
    assert (
        cli.main(
            [
                "compare-human",
                str(experiment),
                "--labels",
                str(experiment / "human-review/scores.csv"),
                "--reviewer",
                "Synthetic human fixture",
            ]
        )
        == 0
    )
