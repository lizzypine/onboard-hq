# Ask AI validation diagnostics implementation plan

> **For agentic workers:** Use superpowers:executing-plans to implement this single diagnostic change with tests first.

**Goal:** Identify the existing answer validation check behind a generic Ask AI failure.

**Architecture:** Extend the exact-message reason allowlist in `app/qa_diagnostics.py`.
Keep validators and public response behavior unchanged.

**Tech Stack:** Python, pytest, Pydantic AI TestModel, PostgreSQL, FastAPI.

**Spec:** `docs/superpowers/specs/2026-12-06-answer-validation-diagnostics-design.md`.

## Global constraints

- No raw exceptions, question/evidence text, identifiers or credentials in logs.
- Unknown messages and non-string arguments remain `unspecified`.
- No database changes, real model requests, new retries or public response changes.
- Keep existing embedding reasons and bounded cause inspection.

## Review focus

- Unknown or unhashable exception arguments must not leak or break diagnostics.
- Identical message text from another exception type must not acquire an answer reason.
- A valid `cannot_answer` response must complete without a failure warning.
- Invalid citations must stay unavailable in both JSON and NDJSON delivery.
- Existing outcome and progress validation failures must have distinct fixed labels.

## Task 1: Extend bounded diagnostics and prove DEA outcome separation

**Files:** `app/qa_diagnostics.py`, `tests/test_qa_diagnostics.py`,
`tests/test_qa_validation_diagnostics.py`, `AGENTS.md`, `README.md`.

**Interface:** Preserve `log_failure(stage: Stage, error: BaseException) -> None`;
only the existing warning's `reason` value changes for known `InvalidAnswer` messages.

- [x] Add failing tests using real licensing/progress validation failures and
  unknown/non-string errors; assert fixed reasons and absence of payloads.
- [x] Add JSON/NDJSON DEA regression tests with a valid abstention, inconsistent
  outcome and absent citation quote. Assert terminal responses, diagnostic reasons,
  unchanged saved progress and no question-owned records.
- [x] Run the new tests and confirm reason assertions fail with `unspecified`.
- [x] Add the exact-message allowlist and safe reason lookup; update agent guidance
  and README with reason examples and the required post-deployment reproduction.
- [x] Run Ruff, mypy and the full disposable-PostgreSQL pytest suite.
- [ ] Review the diff, maintain the PR diagram, commit on the working branch,
  create the PR and watch CI. Do not merge or deploy.
