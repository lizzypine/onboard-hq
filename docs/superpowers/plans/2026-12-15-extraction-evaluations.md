# Extraction Evaluations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run and retain a controlled, 15-case extraction comparison with deterministic and LLM scoring, traces, human review inputs and an honest final report.

**Architecture:** A standalone evaluation CLI uses typed frozen cases and Pydantic Evals. It generates once per case, shares the app's pure normalization, judges once, and records both runs without persistence API calls. Offline reporting consumes immutable artifacts and separately supplied human scores.

**Tech Stack:** Python, Pydantic AI/Evals 2.61.0, existing OpenAI-compatible gateway, Logfire's fixed redacted exporter, matplotlib for a standalone chart.

**Spec:** `docs/superpowers/specs/2026-12-15-extraction-evaluations-design.md`

## Global Constraints

- Exactly 15 existing unblocked extraction cases; keep the two-provider case blocked.
- One repetition per case/run; at most 60 total generation/judge requests, with SDK and output retries disabled.
- Change only extraction instructions between the two runs; freeze inputs, expected results, model/settings, judge rubric and implementation.
- No database connections or persistence endpoints; no production config, secret, source or schema changes.
- Automated tests use TestModel and in-memory exporters, with existing real-request guards intact.
- Private run artifacts stay under the primary checkout's ignored `.superpowers/evaluations/`, not Git or disposable worktrees.
- Record Steve's specific reported feedback; no invented realism confirmation or human output scores.
- Do not edit `docs/proposal.md`; human comparison remains pending until actual human labels arrive.

## Review Focus

- A partially failed run remains inspectable, cannot overwrite a retained run, and is never automatically repeated (Task 3).
- Equivalent but unlisted status wording is flagged for review rather than accepted through fuzzy matching (Task 2).
- Judge/transport/structured-output failures are execution failures, not ordinary negative answers (Tasks 2–3).
- Secrets or native exception bodies cannot enter artifacts or traces (Task 3).
- Human labels cannot accidentally join to the wrong run/case or invent a denominator (Task 4).

---

### Task 1: Share pure normalization and validate frozen cases

**Files:** `app/updates.py`, `evals/__init__.py`, `evals/models.py`, `evals/dataset.py`, `tests/test_evaluation_dataset.py`, `tests/test_updates.py`.

**Interfaces:** `normalize_update(request: AnalyzeUpdateRequest, extracted: ExtractionResult) -> AnalyzeUpdateResponse`; `load_cases(path: Path) -> list[ExtractionCase]`; frozen `ExtractionCase` contains `id`, validated `request`, expected suggestions/warnings and original source metadata.

- [ ] Write failing tests for exactly 15 selected cases, preserved blocked coverage, invalid contexts, missing/duplicate IDs, supported expected dates, and matching normalization without another model call.
- [ ] Run `uv run pytest tests/test_evaluation_dataset.py tests/test_updates.py -q`; observe the missing interfaces.
- [ ] Extract the existing deterministic body of `process_update` into `normalize_update`; retain the async extraction path as its caller. Implement typed case loading and version/checksum snapshots without changing the dataset.
- [ ] Run the focused tests and Ruff; commit the shared normalization and dataset layer.

### Task 2: Deterministic checks and anchored judge

**Files:** `evals/checks.py`, `evals/judge.py`, `evals/prompts.py`, `tests/test_evaluation_scoring.py`, `pyproject.toml`, `uv.lock`.

**Interfaces:** `check_extraction(case: ExtractionCase, raw: ExtractionResult, normalized: AnalyzeUpdateResponse) -> CheckResult`; `Judgment` with four 0/1/2 scores, hard failure and reasons; deterministic and judge `Evaluator` classes for Pydantic Evals. `PROMPT_DELTA` is exactly the approved block; `JUDGE_RUBRIC` freezes the existing anchors.

- [ ] Write failing behavior tests: wrong date/provider scope, extra/duplicate suggestion, unsupported quote, required warning absent, known status aliases, unfamiliar status flagged, and malformed/failed judge output.
- [ ] Run the scoring tests and observe missing behavior.
- [ ] Add development-only `pydantic-evals==2.61.0` and matplotlib; inspect installed APIs. Implement bounded aliases/checks and a structured, single-request judge using the existing configured model; tests inject TestModel.
- [ ] Verify the focused tests, Ruff and mypy; commit scoring and dependency changes.

### Task 3: Bounded execution, private artifacts and Logfire

**Files:** `evals/runner.py`, `evals/artifacts.py`, `evals/telemetry.py`, `evals/__main__.py`, `tests/test_evaluation_runner.py`, `tests/test_evaluation_telemetry.py`.

**Interfaces:** `run_comparison(config: EvaluationConfig, generation_model: Model, judge_model: Model) -> Path`; `CallBudget.reserve(stage: str) -> None`; `validate` and `run` CLI operations. Live CLI uses the existing gateway with zero SDK retries, agent retries zero, `UsageLimits(request_limit=1)`, a 60-second stage deadline and 2,048 output tokens. Both roles keep the configured reasoning setting.

- [ ] Write failing tests for the 60-call ceiling, one generation per case, skipped judge after generation failure, no database access, fixed comparison inputs/settings, timeout/invalid output, partial artifacts, non-overwrite, sanitized errors and test-only telemetry sink.
- [ ] Run the runner/telemetry tests and observe missing behavior.
- [ ] Implement Cases/Dataset with sequential execution. Save raw/normalized results from the same generation. Freeze both prompts before the first call. Save configuration, dependency/app/dataset identities, usage, outcomes and checked trace IDs in private run directories. Keep final completion separate from initial frozen manifest.
- [ ] Reuse the fixed Logfire exporter/redactor in a separate evaluation process; instrument synthetic generation/judge stages and fail live preflight if credentials/configuration are unusable. Offline commands never initialize exports or real models. Never serialize native exception messages.
- [ ] Verify focused tests plus Ruff/mypy and commit the runner.

### Task 4: Offline reports and actual human comparison

**Files:** `evals/report.py`, `evals/human_review.py`, `tests/test_evaluation_reports.py`, `evals/README.md`, `AGENTS.md`, `README.md`.

**Interfaces:** `build_report(experiment: Path) -> ComparisonReport`; `prepare_human_review(experiment: Path) -> Path`; `compare_human_labels(experiment: Path, labels: Path, reviewer: str) -> HumanComparison`; offline `report`, `review-sheet`, and `compare-human` CLI operations.

- [ ] Write failing tests for separate deterministic/judge/combined counts, undefined empty rates, failed executions, blind mappings, missing/duplicate/out-of-range human labels, mismatched comparison identities, and false pass/false fail examples.
- [ ] Run report tests and observe missing behavior.
- [ ] Implement reports and a standalone matplotlib comparison chart, plus a blinded output-scoring sheet and a separate input-realism/expected-result sheet. Do not expose judge decisions on the human sheet. Reject invalid joins and preserve incomplete review as pending.
- [ ] Update instructions to describe only this authorized extraction slice and exact commands, leaving other evaluation families draft. Verify focused tests, Ruff/mypy and commit reporting/docs.

### Task 5: Verify, run the approved comparison, and deliver evidence

**Files:** `docs/EVALUATIONS.md`, generated synthetic comparison chart, retained private run artifacts.

- [ ] Review all 15 expected results against the original proposal and date policy; run offline dataset validation and record the checks plus realism limits.
- [ ] Run Ruff, mypy and the complete guarded pytest suite. Request one fresh whole-branch review; resolve material findings and verify affected behavior before live execution.
- [ ] Pin the app/evaluation commit and both frozen prompts/settings. Verify redacted Logfire ingestion with a synthetic preflight span and no generation. Execute the approved baseline and variant once, under the shared 60-call budget, and retain all outcomes.
- [ ] Verify run artifacts and trace ingestion without rerunning generation. Produce the report/chart and human review sheet. Ask for actual human output judgments; do not substitute the implementation agent or Steve's input review.
- [ ] Populate `docs/EVALUATIONS.md` with actual settings, hashes, both runs, counts/failures, trace links, lessons, Steve's reported feedback, and explicit human-review status. Include actual human agreement only after supplied labels.
- [ ] Open a separate PR with proposal/database-isolation references and one code-verified diagram. Push, watch all CI checks, and report the concrete remaining human-review step. Never merge.
