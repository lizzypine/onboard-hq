# Dashboard Simplification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Simplify dashboard controls and make new Ask AI answers temporary.

**Architecture:** Keep existing shared checklist editors and native dialogs. Replace question persistence with coherent, request-local evidence capture and response assembly. Native disclosures control initially hidden detail; a role attribute controls the Manager tint and badge.

**Tech Stack:** FastAPI, Pydantic, psycopg/PostgreSQL, vanilla JavaScript, Playwright, pytest.

**Spec:** `docs/superpowers/specs/2026-12-01-dashboard-simplification-design.md`

## Global Constraints

- Keep `docs/proposal.md` unchanged.
- No Neon migration, production cleanup, real model calls, or automatic question retries.
- Stop all new question-owned database writes in both licensing and unified modes.
- Preserve provider scope, validated citations, comments exclusion, call limits, and short transactions outside model calls.
- Preserve all onboarding persistence and frozen manual/comment recovery.
- Use exact placeholder **Enter an onboarding update**, initially closed disclosures, and an amber Manager background with a **Manager mode** badge.
- Work on the existing feature branch, open a PR, watch CI, and never merge.

## Review Focus

- A late answer must not populate another provider or reopened dialog (Task 2).
- A source or checklist change during generation must leave exact captured citations and a freshness warning (Task 1).
- Failure, abstention, repeated UUIDs, and interrupted responses must leave no question rows (Tasks 1–2).
- Rejected simulated-role changes must retain the accepted role's visual treatment (Task 3).
- Removing row Edit must preserve modal draft/retry behavior and column spans on narrow screens (Task 3).

### Task 1: Read-only question capture and temporary answers

**Files:** `app/qa_models.py`, `app/qa.py`, `app/assistant.py`, `app/qa_routes.py`, `app/repository/qa.py`, `app/repository/qa_progress.py`, new `app/qa_answers.py` and `app/qa_context.py`; `tests/test_qa.py`, `tests/test_assistant.py`, new `tests/test_question_retention.py`.

**Interfaces:** `QARepository.capture(request: AskRequest, as_of: date) -> QuestionCapture` holds provider identity, immutable corpus eligibility IDs/space/revision, and optional progress in request memory. `QARepository.finalize(...) -> QuestionAnswer` rechecks freshness and calls pure response assembly. `QuestionAnswer` has no database answer ID or processing state. Existing retrieval and generation validation stay in use.

- [x] Add a parameterized integration test that asks in licensing/unified modes and proves every question-owned table stays empty, with request UUID echoed and no database answer ID. Run it and observe retention failure.
- [x] Extract `read_progress(conn, provider, as_of)` and `progress_changed(conn, capture, as_of)` from existing capture/fingerprint logic, reusing bounded evidence and status hydration.
- [x] Replace `QARepository` writes and history reads with request-local capture, lazy licensing-content reads, read-only retrieval, and freshness checks. Add pure claim/citation assembly in `app/qa_answers.py` using captured source/evidence spans.
- [x] Update orchestration to use the context directly, without recording plans/retrieval or durable claims. Replace saved-answer contracts and remove all three history/recovery GET routes.
- [x] Adapt retention/replay tests to request-only behavior while preserving evidence/security/date/concurrency coverage. Keep legacy schema-integrity tests for existing stored rows.
- [x] Verify `uv run ruff check`, `uv run mypy`, and `bash scripts/test.sh uv run pytest tests/test_qa.py tests/test_assistant.py tests/test_question_retention.py tests/test_qa_progress.py tests/test_retrieval.py`.

### Task 2: Temporary Ask AI browser lifecycle

**Files:** `app/static/ask-ai.js`, `app/static/ask-ai-answer.js`, `app/page.py`; `tests/e2e/test_ask_ai.py`, `tests/e2e/test_ask_ai_progress.py`, `tests/e2e/test_input_ai_feedback.py`.

**Interfaces:** `setupAskAI` retains its controller interface. It displays only the active request's response and keeps no question storage or history/recovery requests. The current answer clears on close/provider changes.

- [x] Replace historical/recovery browser expectations with absent history/storage/GET requests and close/reopen late-response isolation. Run the new cases and observe failures.
- [x] Remove history markup, storage, and recovery controls. Clear the obsolete question-identity key at initialization. Keep waiting feedback, explicit new submissions, and provider/view response guards.
- [x] Replace “saved question” language with temporary-answer language. Preserve current licensing/progress citations and retained-source viewing.
- [x] Run the three affected browser test modules with disposable PostgreSQL and fix regressions.

### Task 3: Simplified editing and Manager presentation

**Files:** `app/page.py`, `app/static/checklist.js`, `app/static/requirement-history.js`, `app/static/history.css`, `app/static/onboarding.js`, `app/static/knowledge-manager.js`, `app/static/knowledge.css`; affected browser modules and new `tests/e2e/test_dashboard_simplification.py`.

**Interfaces:** Existing editor/composer/history callbacks remain. The row entry opens the modal; history and licensing catalog use native details/summary. Accepted role state updates `body.dataset.demoRole` and the badge.

- [x] Add browser checks for no Edit/Action row controls, immediate modal editor, collapsed history/catalog, global-history access, placeholder, and role tint/badge including blocked role changes. Run and observe failures.
- [x] Remove row action cells/header and adjust table column spans. Preserve editor routing, retained drafts, focus return, and recovery feedback.
- [x] Add native disclosures with reset behavior from the spec. Keep the global-history view directly visible.
- [x] Set role treatment from the accepted role; use pale amber around white cards and a visible badge. Update the placeholder and static cache versions.
- [x] Adapt existing browser tests to enter the editor through requirement names and expand disclosures only when testing their contents. Run affected modules.

### Task 4: Guidance, full validation, review, and PR

**Files:** `AGENTS.md`, relevant question/citation sections of `docs/database-design.md`, `README.md`, plan/spec; PR body.

**Interfaces:** Runtime behavior is distinguished from unchanged legacy SQL schema. No original proposal edits or migration.

- [x] Update module responsibilities and question-retention documentation, preserving descriptions of existing legacy data and tables.
- [x] Run Ruff, mypy, and `bash scripts/test.sh uv run pytest`; inspect every result.
- [x] Obtain a fresh whole-branch review, fix important findings with a failing regression test, and rerun affected/full checks as warranted.
- [ ] Commit, push, create a PR with Summary citing the proposal and database-design section, checked Test plan, and a code-verified Mermaid diagram using the PR-diagram skill.
- [ ] Run `gh pr checks --watch`, report results, and leave merging to the user.
