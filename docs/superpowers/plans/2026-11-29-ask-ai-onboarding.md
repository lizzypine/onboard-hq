# Unified Ask AI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One bottom-right Ask AI launcher answers licensing and selected-provider onboarding questions with retained evidence.

**Architecture:** Keep existing licensing requests compatible and add an explicit `mode="unified"` request value sent by the updated UI. Unified requests capture progress with their existing QA UUID receipt, plan their evidence scope, then make one bounded answer call. Existing claim rows gain separately validated progress citations; immutable normalized snapshots live outside the knowledge corpus.

**Tech Stack:** FastAPI, Pydantic AI, PostgreSQL/dbmate, vanilla JavaScript, pytest/Playwright.

**Spec:** `docs/superpowers/specs/2026-11-29-ask-ai-onboarding-design.md`

## Global Constraints

- Synthetic records only; no accounts, sign-in, assignments, or inferred blame.
- Preserve `docs/proposal.md`; record database changes in **Unified Ask AI evidence target**.
- At most two generation calls for unified requests, no automatic retries or tools, no database connection during outbound work.
- Capture the full checklist and at most 50 history events / 24,000 history characters; label truncation and old snapshots.
- Pure onboarding questions do not require embeddings or published documentation.
- Never apply migrations to Neon without separate authorization. Tests use disposable PostgreSQL and blocked real model requests.

## Review Focus

- A submitter or document contact must not become the person blamed for a delay.
- Pending/rejected/multi-provider notes cannot overwrite or misrepresent saved progress.
- A retry after changed progress reads its original snapshot and does not replay generation.
- Source withdrawal, date rollover, and checklist changes must flag the appropriate evidence separately.
- The launcher/help must work on keyboard and phone layouts without disturbing checklist drafts.

### Task 1: Shared contracts and safe progress answers

**Files:** `app/qa_models.py`, new `app/assistant_models.py`, new `app/rules/assistant.py`, `app/rules/qa.py`, new `tests/test_assistant_contracts.py`.

**Interfaces:**
- `AskRequest.mode`: `Literal["licensing", "unified"]`, default `licensing` for existing API callers.
- `ProgressCitationRef(evidence_id, quote, start, end)` and `SavedProgressCitation` with retained source metadata; `ClaimDraft`/`SavedClaim` gain `progress_citations`.
- `QuestionPlan(scope, reason=None, responsibility_requested=False)` scopes: onboarding/licensing/mixed/clarification/unsupported.
- `ProgressEvidence(id, kind, text, label, requirement_id=None, update_id=None, suggestion_id=None, review_id=None, edit_id=None, created_at=None, review_state=None)`; kinds provider/requirement/update/review/edit.
- `ProgressCapture(provider: StoredProvider, captured_at, as_of, evidence, history_truncated, fingerprint, outdated=False)`.
- `HandoffDraft(evidence_id, requirement_id, actor, role, quote, start, end)` and `ProgressAnswerDraft(requirement_ids=[], handoffs=[], licensing=None)`.
- `build_progress_claims(capture, plan, draft) -> list[ClaimDraft]` constructs numeric/date/status statements from authoritative Python facts, validates exact handoff references, and never accepts generated numerical prose.

- [ ] Write tests for unified requests, evidence ownership/spans, computed monitoring summaries, invalid invented people, completed requirements, unreviewed/rejected notes and ambiguous cross-provider handoffs; observe failure first.
- [ ] Implement models and pure validation/formatting. Existing licensing validation must reject progress citations supplied to its legacy path.
- [ ] Run unit tests, Ruff and mypy; expect pass.

### Task 2: Durable progress evidence and migration

**Files:** new `db/migrations/20261129000100_qa_progress.sql`, new `app/repository/qa_progress.py`, `app/repository/qa.py`, `tests/conftest.py`, new `tests/test_qa_progress.py`.

**Interfaces:** Repository helpers consume a caller-owned PostgreSQL connection and Task 1 models: `capture_progress(conn, run_id, provider, as_of)`, `load_progress(conn, run_id, as_of)`, `save_plan(conn, run_id, plan, model)`, `load_plan(conn, run_id)`, `save_progress_citations(conn, run_id, claims)`, `load_progress_citations(conn, run_id)`.

- [ ] Add PostgreSQL regression tests for snapshots, event bounds, exact citations, immutable terminal data, ownership, provider cascade, request mode identity and stale snapshots; observe missing migration/behavior first.
- [ ] Add normalized provider/checklist snapshots, supplied history evidence, a retained plan and progress citation relations; preserve terminal/quote/ownership guards. Add `qa_runs.mode` default licensing.
- [ ] Integrate capture into the existing UUID claim transaction only for unified requests; capture under a provider lock before outbound work. Include mode in retry comparison. Populate saved-answer progress metadata/citations without altering legacy history.
- [ ] Run integration tests and regenerate `db/schema.sql` from a disposable database only.

### Task 3: Unified planning and generation

**Files:** new `app/assistant_agent.py`, new `app/assistant.py`, `app/qa.py`, `app/qa_routes.py`, `tests/conftest.py`, `tests/e2e/server.py`, new `tests/test_assistant.py`.

**Interfaces:** `build_question_planner(model=None)` and `build_progress_agent(model=None)` return tool-free typed agents with zero retries; matching lazy factory dependencies are overridden in tests. `ask_unified(...) -> SavedAnswer` uses existing `QARepository` claims and existing licensing retrieval. Extract the existing licensing generation stage so a claimed unified request does not re-claim itself.

- [ ] Write service/HTTP tests for pure progress without embeddings, licensing/mixed scopes, unsupported/clarification requests, retained stage failure, source outage, two-call limit, released connections and unchanged retry identity; observe failure first.
- [ ] Implement the two-stage orchestration, retain the plan, validate both evidence types, and persist terminal answers using the existing QA read/recovery endpoints.
- [ ] Supply deterministic TestModel factories in every test layer and preserve legacy API coverage.
- [ ] Run service and integration tests; expect pass.

### Task 4: Launcher and evidence UI

**Files:** `app/page.py`, `app/static/ask-ai.js`, `app/static/ask-ai-answer.js`, `app/static/onboarding.js`, `app/static/knowledge.css`, optional new focused help module, `tests/e2e/test_ask_ai.py`, new `tests/e2e/test_ask_ai_progress.py`.

**Interfaces:** Browser POST adds `mode:"unified"`; response adds `evidence_scope`, `progress_captured_at`, `progress_outdated`, `history_truncated`, and `guidance_unavailable`. Each saved claim can contain `progress_citations` with exact text, evidence kind/label, requirement and source IDs, captured timestamp and review state. Existing licensing citation rendering remains compatible.

- [ ] Add browser coverage for fixed launcher and hover/focus/tap help, removal of all requirement actions and their fetch, general progress questions/citations, role/archive access, draft preservation, recovery, keyboard and mobile bounds. Observe missing behavior first.
- [ ] Move the launcher, implement accessible ? explanation, update examples/labels, remove row actions and binding orchestration, and render progress evidence plus separate historical/guidance warnings safely.
- [ ] Adapt obsolete per-requirement tests to assert the replacement behavior; retain all independent draft/recovery assertions.

### Task 5: Review, verify, and publish the PR

**Files:** `AGENTS.md`, `README.md`, `docs/database-design.md`, generated schema, all new/changed code and tests.

- [ ] Update module responsibilities and usage; distinguish implemented local migration from separately authorized Neon deployment.
- [ ] Run `uv run ruff check`, `uv run mypy`, and `bash scripts/test.sh uv run pytest`; expect all pass. Inspect mobile output.
- [ ] Obtain one fresh whole-branch review, fix material findings with regression tests, and verify again as needed.
- [ ] Commit on `feat/ask-ai-onboarding`, push, open a PR with Summary citing proposal and database-design section, a tested Mermaid diagram, and Test plan; run `gh pr checks --watch`. Never merge.
- [ ] Only after code/tests are concrete and reviewable, request separate authorization if applying the migration to the configured Neon database is needed for the running app.
