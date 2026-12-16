"""Offline comparison reports with honest denominators and frozen evidence checks."""

import json
from pathlib import Path
from typing import Any

from app.telemetry_scrubbing import CredentialRedactor
from evals.artifacts import ArtifactStore, checksum, file_checksum
from evals.checks import CheckResult
from evals.execution import GenerationResult
from evals.models import EvaluationModel
from evals.outcomes import assemble_record


class VariantSummary(EvaluationModel):
    planned: int
    passed: int
    failed: int
    execution_failed: int
    not_run: int
    deterministic_passed: int
    deterministic_graded: int
    judge_passed: int
    judge_graded: int
    pass_rate: float | None
    end_to_end_rate: float | None


class ComparisonReport(EvaluationModel):
    experiment_id: str
    variants: dict[str, VariantSummary]
    blocked: int
    completed: bool
    trace_ingestion_verified: bool
    human_comparison: str = "pending"


def read_json(path: Path) -> Any:
    return json.loads(path.read_text())


def validate_manifest(experiment: Path) -> dict[str, Any]:
    manifest = read_json(experiment / "manifest.json")
    if (
        checksum((experiment / "dataset.json").read_text())
        != manifest["dataset_sha256"]
    ):
        raise ValueError("Frozen dataset snapshot checksum mismatch.")
    if len(manifest["case_ids"]) != 15 or len(set(manifest["case_ids"])) != 15:
        raise ValueError("Comparison must retain fifteen unique cases.")
    prompts = manifest["prompts"]
    if prompts["variant"] != prompts["baseline"] + "\n" + manifest["prompt_delta"]:
        raise ValueError(
            "Comparison instructions differ beyond the frozen changed factor."
        )
    if manifest["prompt_sha256"] != {
        name: checksum(value) for name, value in prompts.items()
    }:
        raise ValueError("Frozen prompt snapshot checksum mismatch.")
    if manifest["judge_rubric_sha256"] != checksum(manifest["judge_rubric"]):
        raise ValueError("Frozen judge snapshot checksum mismatch.")
    completion = experiment / "completion.json"
    if completion.is_file():
        for relative, expected in read_json(completion)["artifact_sha256"].items():
            path = Path(relative)
            if (
                path.is_absolute()
                or ".." in path.parts
                or file_checksum(experiment / path) != expected
            ):
                raise ValueError("Retained artifact checksum mismatch.")
    return manifest


def load_records(
    experiment: Path, manifest: dict[str, Any], variant: str
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    calls = [read_json(path) for path in (experiment / "calls").glob("*.json")]
    framework_path = experiment / "framework" / f"{variant}.json"
    framework_failures = (
        set(read_json(framework_path).get("framework_failure_case_ids", []))
        if framework_path.is_file()
        else set()
    )
    for case_id in manifest["case_ids"]:
        path = experiment / variant / f"{case_id}.json"
        if path.is_file():
            record = read_json(path)
            if record["case_id"] != case_id or record["status"] not in {
                "passed",
                "failed",
                "execution_failed",
                "not_run",
            }:
                raise ValueError("Case result identity/status mismatch.")
        else:
            attempted = any(
                call["case_id"] == case_id and call["variant"] == variant
                for call in calls
            )
            receipt = experiment / "attempts" / variant / case_id / "generation.json"
            checks_path = receipt.parent / "checks.json"
            judge_path = receipt.parent / "judge.json"
            if receipt.is_file():
                generated = GenerationResult.model_validate(read_json(receipt))
                checks = (
                    CheckResult.model_validate(read_json(checks_path))
                    if checks_path.is_file()
                    else None
                )
                judge = read_json(judge_path) if judge_path.is_file() else None
                record = assemble_record(
                    case_id,
                    generated,
                    checks,
                    judge,
                    framework_failure=case_id in framework_failures,
                )
            else:
                record = {
                    "case_id": case_id,
                    "status": "execution_failed" if attempted else "not_run",
                    "generation": None,
                    "judge": None,
                    "deterministic_passed": None,
                    "judge_passed": None,
                }
        records.append(record)
    return records


def rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def summarize(records: list[dict[str, Any]]) -> VariantSummary:
    counts = {
        status: sum(record["status"] == status for record in records)
        for status in ("passed", "failed", "execution_failed", "not_run")
    }
    return VariantSummary(
        planned=len(records),
        **counts,
        deterministic_passed=sum(
            record.get("deterministic_passed") is True for record in records
        ),
        deterministic_graded=sum(
            record.get("deterministic_passed") is not None for record in records
        ),
        judge_passed=sum(record.get("judge_passed") is True for record in records),
        judge_graded=sum(record.get("judge_passed") is not None for record in records),
        pass_rate=rate(counts["passed"], counts["passed"] + counts["failed"]),
        end_to_end_rate=rate(
            counts["passed"],
            counts["passed"] + counts["failed"] + counts["execution_failed"],
        ),
    )


def build_report(experiment: Path) -> ComparisonReport:
    manifest = validate_manifest(experiment)
    verification = experiment / "trace-verification.json"
    human_status = "pending"
    results = sorted((experiment / "human-review/results").glob("*.json"))
    if results:
        human = read_json(results[-1])
        if human["manifest_sha256"] != checksum(
            (experiment / "manifest.json").read_text()
        ):
            raise ValueError("Human result comparison identity mismatch.")
        if human.get("evidence_sha256") != checksum(
            (experiment / "completion.json").read_text()
        ) or human.get("mapping_sha256") != checksum(
            (experiment / "human-review/mapping.json").read_text()
        ):
            raise ValueError("Human result finalized evidence mismatch.")
        from evals.human_review import eligible_records

        eligible_count = len(eligible_records(experiment, manifest))
        compared_count = (
            human["comparison"]["reviewed"]
            + human["comparison"]["pending"]
            + human["comparison"].get("unpaired", 0)
        )
        if not eligible_count or compared_count != eligible_count:
            raise ValueError("Human result does not cover the finalized response set.")
        if human["comparison"]["pending"] == 0:
            human_status = "complete"
        elif human["comparison"]["reviewed"] or human["comparison"].get("unpaired"):
            human_status = "partial"
    return ComparisonReport(
        experiment_id=manifest["experiment_id"],
        variants={
            variant: summarize(load_records(experiment, manifest, variant))
            for variant in ("baseline", "variant")
        },
        blocked=len(manifest["blocked_ids"]),
        completed=(experiment / "completion.json").is_file(),
        trace_ingestion_verified=bool(
            verification.is_file() and read_json(verification).get("verified")
        ),
        human_comparison=human_status,
    )


def write_report(experiment: Path, destination: Path) -> Path:
    from evals.chart import comparison_chart

    report = build_report(experiment)
    store = ArtifactStore(destination, CredentialRedactor())
    store.write_json("comparison.json", report.model_dump(mode="json"))
    lines = [
        "# Extraction comparison",
        "",
        "| Run | Passed | Failed | Execution failed | Not run | Response pass rate |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant, values in report.variants.items():
        percentage = (
            f"{values.pass_rate:.1%}" if values.pass_rate is not None else "undefined"
        )
        lines.append(
            f"| {variant} | {values.passed} | {values.failed} | {values.execution_failed} | {values.not_run} | {percentage} |"
        )
    lines += [
        "",
        f"Blocked cases outside the selected set: {report.blocked}.",
        "",
        f"Human output scoring: {report.human_comparison}.",
        "",
        "![Pass-rate comparison](comparison.svg)",
    ]
    store.write_text("comparison.md", "\n".join(lines) + "\n")
    store.write_bytes("comparison.svg", comparison_chart(report))
    return destination
