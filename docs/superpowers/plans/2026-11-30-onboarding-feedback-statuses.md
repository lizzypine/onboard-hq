# Onboarding Feedback and Status Choices Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver the six requested input, AI-feedback and status-choice improvements.

**Architecture:** Existing input/Ask AI controllers receive focused presentation
helpers. An independent immutable status catalog feeds scoped dropdown metadata
and validation, with custom status identity retained in captured QA requirements.

**Tech Stack:** FastAPI, Pydantic, psycopg/PostgreSQL, dbmate, native JavaScript,
pytest/Playwright.

**Spec:** `docs/superpowers/specs/2026-11-30-input-ai-feedback-design.md` and
`docs/superpowers/specs/2026-11-30-custom-status-choices-design.md`.

## Global Constraints

- Keep proposal unchanged; synthetic records only; preserve immutable reviews/history.
- Existing simulated Manager performs super-user administration; no new account role.
- New labels are single-line 1–80 characters; default scope is one requirement.
- New custom choices and Sent to candidate are in progress, never finished.
- Custom catalog creation never changes checklist values, versions or membership.
- No real model requests in tests; disposable local PostgreSQL only.
- Separate authorization is needed for the new Neon migration.

## Review Focus

- A new unsent original update must survive typing comments and an older save response.
- Waiting timers must not alter a closed/replaced/history answer view.
- Custom labels cannot make a known finished status incomplete or vice versa.
- Lost responses/reload must not duplicate choices or apply results to stale editors.
- Captured QA monitoring must retain the original custom-choice semantics.

---

### Task 1: Input clarity and AI feedback

**Files:** Modify `app/page.py`, `app/static/onboarding.js`,
`app/static/ask-ai.js`, `app/static/ask-ai-answer.js`, `app/static/knowledge.css`;
create `app/static/ask-waiting.js`, `tests/e2e/test_input_ai_feedback.py`.

**Interfaces:** `setupAskWaiting({region, status}) -> {start(context), stop()}`;
input clearing compares exact confirmed text with the current textarea.

- [ ] Write failing browser tests for saved/failed/changed-during-request original
  input, no deletion on comment typing, purpose copy, AI label on current/history,
  visible waiting and close/error cleanup; run focused tests and observe failures.
- [ ] Implement the wording, exact successful-input clearing and timer-scoped
  indeterminate waiting helper; retain UUID recovery and do not add network calls.
- [ ] Run focused browser tests, Ruff/mypy and full suite before a task commit.

### Task 2: Immutable status catalog and derived monitoring

**Files:** Create `app/status_choice_models.py`, `app/status_choices.py`,
`app/status_choice_routes.py`, `app/rules/status_choices.py`,
`app/repository/status_choices.py`, `db/migrations/20261130000200_status_choices.sql`,
`tests/test_status_choices.py`. Modify status/monitoring rules and models,
provider/catalog reads and creation validation, checklist validation/repository,
QA progress capture/reads, main wiring, schema and migration-era test expectations.

**Interfaces:** `StatusChoiceRequest(operation_id, label, scope, provider_id?, requirement_id?)`;
`StatusChoice` receipt; `StatusChoiceRepository.add(request, role)`, `.get(UUID)`.
Shared catalog helpers `applicable_choices(conn, provider_id, requirement_id)`,
`hydrate_status_choices(conn, provider)`. Optional stored requirement
`status_choice_id` selects custom in-progress semantics in pure rules.

- [ ] Add failing API/SQL tests for Manager-only scope, duplicate/retry/archive
  integrity, validation, unchanged saved values, custom save/monitoring,
  global wizard statuses and retained QA identity; run and observe failures.
- [ ] Implement migration and focused modules, built-in Sent to candidate,
  coherent dropdown/validation metadata and immutable QA references.
- [ ] Regenerate schema locally; run targeted checks and all required suites
  before a task commit. Adjust exact schema assertions without weakening checks.

### Task 3: Manager choice dialog, recovery and integration

**Files:** Create `app/static/status-choices.js`,
`app/static/status-choice-recovery.js`, `tests/e2e/test_status_choices.py`;
modify `statuses.js`, `checklist.js`, `review.js`, `onboarding.js`, page/CSS,
`AGENTS.md`, `README.md`, `docs/database-design.md`.

**Interfaces:** `setupStatusChoices({api,getProvider,getRole,onChoicesChanged})`
exposes `choose({select,requirementId})`, context sync, explicit retry and receipt
reconciliation. Status helpers accept optional create-choice callbacks.

- [ ] Write failing browser tests for scoped/global creation, selecting without
  saving progress, preserved editor/comments, review and wizard choices,
  uncertain recovery/context changes, keyboard/mobile, and role/archive guards.
- [ ] Implement the native dialog and frozen recovery; update live choices in
  place, preserving all draft controls. Add clear in-progress scope explanation.
- [ ] Run targeted and complete Ruff/mypy/pytest checks, review the whole branch
  with a fresh reviewer and fix important findings using failing tests first.
- [ ] Commit, push, open PR with proposal/database references and one verified
  Mermaid diagram, watch CI and report the result. Leave production migration
  awaiting separate authorization; never merge.
