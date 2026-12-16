"""Explicit offline checks and authorized, bounded synthetic live evaluations."""

import argparse
import asyncio
import json
import os
import subprocess
from pathlib import Path

from app.generation import configured_chat_model
from evals.dataset import load_dataset
from evals.live_profile import (
    APPROVED_MODEL,
    primary_checkout,
    validate_gateway_url,
    validate_live_scope,
)
from evals.runner import EvaluationConfig, run_comparison
from evals.telemetry import configure_evaluation_telemetry

ROOT = Path(__file__).resolve().parents[1]


def require_clean_sources() -> None:
    sources = ["app", "evals", "pyproject.toml", "uv.lock"]
    dirty = subprocess.run(
        ["git", "diff", "--quiet", "HEAD", "--", *sources], cwd=ROOT, check=False
    )
    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard", "--", *sources],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    if dirty.returncode or untracked.stdout.strip():
        raise ValueError("Commit evaluation sources before live generation.")


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    sub = result.add_subparsers(dest="operation", required=True)
    validate = sub.add_parser("validate")
    validate.add_argument(
        "--dataset", type=Path, default=ROOT / "evals/extraction.json"
    )
    preflight = sub.add_parser("trace-preflight")
    preflight.add_argument("--credentials", type=Path, required=True)
    preflight.add_argument("--experiment", required=True)
    run = sub.add_parser("run")
    run.add_argument("--dataset", type=Path, default=ROOT / "evals/extraction.json")
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--credentials", type=Path, required=True)
    report = sub.add_parser("report")
    report.add_argument("experiment", type=Path)
    report.add_argument("--output", type=Path, required=True)
    review = sub.add_parser("review-sheet")
    review.add_argument("experiment", type=Path)
    human = sub.add_parser("compare-human")
    human.add_argument("experiment", type=Path)
    human.add_argument("--labels", type=Path, required=True)
    human.add_argument("--reviewer", required=True)
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.operation == "validate":
            snapshot = load_dataset(args.dataset)
            print(
                json.dumps(
                    {
                        "selected": len(snapshot.cases),
                        "blocked": snapshot.blocked_ids,
                        "dataset_sha256": snapshot.sha256,
                    }
                )
            )
            return 0
        if args.operation in {"report", "review-sheet", "compare-human"}:
            return run_offline(args)
        if args.operation == "trace-preflight":
            if os.environ.get("LLM_API_GATEWAY"):
                validate_gateway_url(os.environ["LLM_API_GATEWAY"])
            telemetry, _ = configure_evaluation_telemetry(args.credentials)
            with telemetry.span(
                "Synthetic evaluation preflight",
                experiment_id=args.experiment,
                synthetic=True,
            ) as trace:
                pass
            flushed = telemetry.flush()
            print(
                json.dumps(
                    {
                        "trace": trace,
                        "flush_succeeded": flushed,
                        "ingestion_verified": False,
                    }
                )
            )
            return 0 if flushed else 1
        require_clean_sources()
        snapshot = load_dataset(args.dataset)
        validate_gateway_url(os.environ.get("LLM_API_GATEWAY", ""))
        if os.environ.get("LLM_MODEL", "").strip() != APPROVED_MODEL:
            raise ValueError("The live comparison requires the approved model.")
        if args.output.exists():
            raise FileExistsError
        model, settings = configured_chat_model(max_retries=0)
        judge_model, _ = configured_chat_model(max_retries=0)
        config = EvaluationConfig(
            dataset_path=args.dataset,
            output_dir=args.output,
            model_name=model.model_name,
            settings={**(settings or {}), "max_tokens": 2048, "timeout": 60},
        )
        output = validate_live_scope(
            snapshot,
            model.model_name,
            config.settings,
            args.output,
            primary_checkout(ROOT),
        )
        config = config.model_copy(update={"output_dir": output})
        telemetry, redactor = configure_evaluation_telemetry(args.credentials)
        path = asyncio.run(
            run_comparison(config, model, judge_model, telemetry, redactor, snapshot)
        )
        print(f"Evaluation artifacts retained: {path}")
        return completed_run_exit(path)
    except (ValueError, OSError, RuntimeError):
        print(
            "Evaluation operation failed. Check configuration, committed sources, and retained artifacts; no automatic retry."
        )
        return 1


def run_offline(args) -> int:
    from evals.human_review import prepare_human_review, save_human_comparison
    from evals.report import write_report

    if args.operation == "report":
        path = write_report(args.experiment, args.output)
    elif args.operation == "review-sheet":
        path = prepare_human_review(args.experiment)
    else:
        path = save_human_comparison(args.experiment, args.labels, args.reviewer)
    print(f"Offline evaluation artifact: {path}")
    return 0


def completed_run_exit(path: Path) -> int:
    completion = json.loads((path / "completion.json").read_text())
    if not completion["telemetry_flush_succeeded"]:
        print(
            "Model results retained, but telemetry export is incomplete. Do not repeat generation for export trouble."
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
