# Ask AI Delivery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver checked answer content earlier, identify AI answers clearly, and allow guarded outside-click requirement dismissal.

**Architecture:** Preserve the JSON question endpoint and add opt-in NDJSON streaming. Existing orchestration publishes validated answer snapshots through an optional async callback; an HTTP adapter frames bounded request-local events and cancels disconnected work. A browser stream reader correlates every event and replaces temporary answer content safely.

**Tech Stack:** FastAPI, Pydantic AI, PostgreSQL, native JavaScript dialogs, pytest and Playwright.

**Spec:** `docs/superpowers/specs/2026-12-02-ask-ai-delivery-design.md`

## Global Constraints

- No new question-owned database writes, browser storage, recovery routes, automatic replay, or schema migration.
- Preserve exact citations, provider scoping, final freshness checks, current generation gateway and call limits.
- Use TestModel with real requests disabled; automated tests use disposable local PostgreSQL only.
- Preserve requirement/comment unsaved guards and frozen submissions on all dismissal paths.
- Leave `docs/proposal.md` unchanged. Run Ruff, mypy and the complete suite before committing the coherent change; open a PR and watch CI, without merging.

## Review Focus

- Incomplete UTF-8/JSON chunks must never render partial frames or mix requests.
- Valid early claims followed by failure must not remain presented as a complete answer.
- Licensing qualifications and conflicting positions must arrive together with the claims they qualify.
- Closing and immediately reopening a question must abort/ignore its old stream.
- Dragging from inside the requirement dialog onto its backdrop must preserve the editor.

### Task 1: Guarded requirement dismissal and answer copy

**Files:** `app/static/requirement-history.js`, `app/static/ask-ai-answer.js`, `tests/e2e/test_requirement_edit_dialog.py`, `tests/e2e/test_input_ai_feedback.py`.

**Interfaces:** Retain `requestClose()` and `renderAnswer(parent, answer, options)`. The latter accepts `options.pending` for checked content still being completed.

- [ ] Add browser tests for outside click closing and focus, inside clicks/drags, both unsaved confirmation outcomes, Non-manager comment and frozen-save protection; add timestamp/attribution regression cases.
- [ ] Run the new tests; expect failures for missing dismissal and obsolete timestamp wording.
- [ ] Track genuine backdrop pointerdown/up clicks and call the existing close guard. Make successful-result attribution independent of optional model metadata; use **Onboarding records as of** and **Answered** with the correct timestamps.
- [ ] Run focused tests; expect passing dismissal and rendering cases.

### Task 2: Checked streaming and safe diagnostics

**Files:** Create `app/qa_delivery.py` (validated publication contracts/helpers), `app/qa_stream.py` (HTTP stream lifecycle), `app/qa_generation.py` (complete policy generation/validation), `app/qa_diagnostics.py` (payload-free stage/error logging). Modify `app/qa.py`, `app/assistant.py`, `app/qa_routes.py`; add `tests/test_qa_stream.py`, `tests/test_qa_delivery.py`.

**Interfaces:** `AnswerSink = Callable[[QuestionAnswer], Awaitable[None]]`; optional `publish: AnswerSink | None = None` on question orchestration. `publish_answer(capture, draft, model, publish)` builds an in-memory pending snapshot. `stream_answer(operation, request)` returns `StreamingResponse` with correlated `section`, `complete`, or `error` NDJSON frames and `Cache-Control: no-store`.

- [ ] Add tests proving the saved-record overview is published before the selector runs, complete licensing sections publish before final freshness checks, invalid/unfinished citations are withheld, and all outcomes keep later exceptions and qualifications together, and final warnings survive. Assert no new question records and no held connection during model calls/publication.
- [ ] Add transport tests for bounded frames, request identity, terminal failure, disconnect cancellation and unexpected exceptions; diagnostics tests assert no payload/credentials are logged.
- [ ] Run new tests and observe the missing interfaces/behavior fail.
- [ ] Add publication helpers and safe diagnostics. Build the onboarding overview from existing pure checked facts after planning; keep handoff selection on the existing fully validated path.
- [ ] For opt-in licensing streams consume structured model streaming, validate the complete policy draft and publish it as one section before finalization. A supported outcome can still place exemptions in later claims, so withhold every policy prefix until complete validation. Keep ordinary JSON callers on their existing generation path.
- [ ] Wire opt-in `Accept: application/x-ndjson` through the route to a bounded cancellation-aware HTTP adapter. Final events carry existing freshness-checked answers; failures never expose exception messages.
- [ ] Run focused Python tests and checks; expect passing old JSON and new streaming contracts.

### Task 3: Browser streaming, documentation and verification

**Files:** Create `app/static/ask-stream.js`; modify `app/static/ask-ai.js`, `app/static/ask-waiting.js`, imports/cache versions in `app/static/onboarding.js` and `app/page.py`; update deterministic model stream support in `tests/e2e/server.py`. Add `tests/e2e/test_ask_ai_stream.py`; adjust existing question browser tests to recognize NDJSON while retaining their original assertions. Update `AGENTS.md`, `README.md`, and the question/citation/unified progress sections of `docs/database-design.md`.

**Interfaces:** `askStream(body, {signal, onSection}) -> Promise<QuestionAnswer>` validates provider/request identities, framing, and terminal completion; accepts the existing JSON response as a compatibility fallback. `setupAskWaiting` gains `showingAnswer()` without resetting the elapsed timer.

- [ ] Add browser tests for early checked content, final completion, fragmented Unicode frames, malformed/mismatched frames, failed or interrupted streams clearing content, explicit asking again, close/reopen/provider isolation and absent question storage/recovery calls.
- [ ] Run new browser tests and observe failure before client changes.
- [ ] Add the stream reader and scoped AbortController, preserve duplicate-submit and safe DOM rendering, update waiting state after the first section, and remove unfinished answers on error. Refresh cache versions.
- [ ] Adapt deterministic stream fixtures and existing interception helpers to the streamed dashboard transport without weakening original checks.
- [ ] Document runtime streaming and non-retention, module responsibilities and gateway reload steps; keep schema and proposal unchanged.
- [ ] Run Ruff, mypy and full pytest. Expect all checks passing with model requests disabled and disposable PostgreSQL.
- [ ] Obtain one fresh whole-branch code review, resolve material findings with regressions, and commit only after verification. Open a PR with Summary citing the proposal and affected database-design sections, Test plan and a code-verified Mermaid diagram. Push, run `gh pr checks --watch`, and report its result.
