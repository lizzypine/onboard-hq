# Requirement Comments Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Save optional comments with requirement edits and decisions, and standalone comments without changing checklist values.

**Architecture:** Keep attached text on immutable edit/decision events and standalone text in an independent immutable relation. A dedicated comment controller owns standalone persistence and recovery; existing checklist/history/review modules retain their responsibilities.

**Tech Stack:** FastAPI, Pydantic, psycopg/PostgreSQL 18, dbmate, native JavaScript, pytest/Playwright.

**Spec:** `docs/superpowers/specs/2026-11-30-requirement-comments-design.md`

## Global Constraints

- Synthetic administrative data only; leave `docs/proposal.md` unchanged.
- Optional attached text and nonblank standalone text, trimmed, at most 2,000 characters.
- Either simulated role can comment; only Manager changes values or reviews suggestions.
- Standalone comments do not increment requirement versions or affect monitoring.
- Archived records remain readable; no new writes. Immutable history and stable retry identities.
- No real model requests, no automated tests or migrations against Neon.
- Keep comment text outside Ask AI evidence and licensing sources.

## Review Focus

- A lost save response followed by reload recovers exactly one comment, with its original role.
- Closing/filtering history or changing provider with a draft cannot silently lose or misattribute text.
- Nested review serialization cannot expose unreviewed comments to Ask AI.
- An archive racing a new comment must produce one serialized, valid outcome.
- An old frozen edit request without a comment must remain recoverable.

---

### Task 1: Comment persistence and attached text

**Files:** Create `app/comment_models.py`, `app/comments.py`, `app/repository/comments.py`, `app/comment_routes.py`, `db/migrations/20261130000100_requirement_comments.sql`, `tests/test_comments.py`. Modify `app/checklist_models.py`, `app/models.py`, `app/repository/checklist.py`, `app/repository/reviews.py`, `app/rules/checklist.py`, `app/main.py`, `app/repository/qa_progress.py`, `db/schema.sql`, `tests/test_qa_progress.py`.

**Interfaces:** `CommentRequest(operation_id: UUID, comment: str)`; `RequirementComment(id, operation_id, provider_id, requirement_id, requirement_name, comment, author_role, created_at)`; `CommentRepository.list_for_provider(provider_id)`, `.get(provider_id, operation_id)`, `.add(provider_id, requirement_id, request, role)`; shared `OptionalComment` Pydantic type. Routes GET `/providers/{id}/comments`, GET `/providers/{id}/comments/{operation_id}`, POST `/providers/{id}/requirements/{id}/comments`. Attached request/history contracts gain `comment: OptionalComment = None`.

- [ ] Write failing API tests: both roles persist standalone comments; same retry once; differing text/role/ownership conflicts; archived writes denied; values and versions unchanged; validation; attachments retained atomically; direct-edit retries compare comments; AI capture excludes every comment.
- [ ] Run `bash scripts/test.sh uv run pytest tests/test_comments.py -q`; expect missing routes/fields failures.
- [ ] Implement migration/contracts/repositories/routes and exclusion from AI serialization, preserving existing value-change checks. Use provider/retry locks and immutable rows with composite ownership.
- [ ] Replace the baseline progress test's fixed future timestamp with a test-relative event time while preserving its actual-event-order assertions; reproduce the original failure first.
- [ ] Run Ruff, mypy, and the full disposable PostgreSQL suite; expect all passing. Regenerate schema locally and commit the tested backend.

### Task 2: Standalone comment UI and history

**Files:** Create `app/static/comments.js`, `app/static/comment-recovery.js`, `tests/e2e/test_comments.py`. Modify `app/static/onboarding.js`, `app/static/checklist.js`, `app/static/requirement-history.js`, `app/static/history-events.js`, `app/static/history-render.js`, `app/static/history.css`, `app/page.py`.

**Interfaces:** `setupComments({api, getProvider, getRole, setBusy, onSaved, onChange})` returns context/draft/composer methods plus `save(requirementId, comment)`, `reconcile(comments)`, `hasDraft()`. `historyEvents(providerId, updates, edits, requirementId = null, comments = [])` appends standalone cards. History receives comment-view callbacks and captured comments, without HTTP/storage.

- [ ] Write failing browser tests for Add comment in either role; exact history filtering; reload; unchanged checklist/version/monitoring; textarea focus; safe text; cancel; context blocking; archived visibility.
- [ ] Run `bash scripts/test.sh uv run pytest tests/e2e/test_comments.py -q`; expect missing controls.
- [ ] Implement composer and frozen role/endpoint/UUID recovery, explicit retries and read-only reconciliation, and coherent provider snapshot loading. Preserve drafts through closing same-context history and reject context switches until saved/canceled.
- [ ] Verify browser tests and full required checks; expect passing. Commit tested standalone UI.

### Task 3: Comments alongside saves and reviews

**Files:** Modify `app/static/checklist.js`, `app/static/review.js`, `app/static/onboarding.js`, `app/static/comment-recovery.js`, `tests/e2e/test_comments.py`, `tests/e2e/test_checklist_edits.py` as necessary.

**Interfaces:** Checklist receives `onCommentSave(requirementId, comment)`; its draft includes optional comment and chooses standalone save for unchanged values. Review callbacks include optional normalized comment. Existing saved-review orchestration reconciles frozen uncertain decisions by reading saved update history.

- [ ] Add failing browser tests for Manager comment-only saves inside shared editor, attached comments on manual edits and all three decisions, lost-response/reload recovery, conflicting retries, and older edit drafts.
- [ ] Run focused browser tests; expect missing comment inputs or persistence failures.
- [ ] Add labeled comment fields, route unchanged-value saves, freeze attached review attempts, compare saved terminal decisions on recovery, and render attached text on event cards.
- [ ] Run required checks and relevant browser suites; expect passing. Commit tested integration.

### Task 4: Documentation, review, and PR

**Files:** Modify `AGENTS.md`, `docs/database-design.md`, `README.md` if usage guidance needs it. Preserve proposal.

**Interfaces:** Document implemented modules and the **Requirement activity comments** database section; retain explicit separate Neon migration authorization.

- [ ] Document the actual implementation and recovery boundaries, including AI exclusion and simulated roles.
- [ ] Run Ruff, mypy, and all tests with disposable PostgreSQL; expect no failures and no skipped tests. Verify proposal unchanged and schema generated from migrations.
- [ ] Dispatch one fresh whole-branch reviewer with the approved spec, plan, diff and verification evidence; fix important findings with failing regression tests first.
- [ ] Commit, push the feature branch, open a PR with Summary citing proposal/database section and checked Test plan. Apply pr-diagram only when supported by changed code; watch CI and report results. Never merge.
