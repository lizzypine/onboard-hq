# Ask AI Logfire Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Inspect complete Ask AI requests and model activity in the US Logfire project `elizabethpine4/onboard-hq` while excluding credentials.

**Architecture:** Configure one opt-in Logfire exporter at application startup. Instrument only Ask AI agents and connect them to focused request, retrieval, validation and answer spans; preserve streaming lifetimes and all existing application rules. Keep ordinary logs content-free and retain question content only in the explicitly enabled external telemetry path.

**Tech Stack:** Python 3.13+, FastAPI, Pydantic AI, Logfire, uv, pytest, TestModel, disposable PostgreSQL, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-14-ask-ai-logfire-design.md`

## Global Constraints

- Exact target: `elizabethpine4/onboard-hq`, US origin `https://logfire-us.pydantic.dev`; service name `onboard-hq`.
- Full content capture includes both public demo and permanent-owner Ask AI requests when telemetry is enabled.
- Never collect application secrets, password values, authentication cookies, authorization headers, connection strings or login requests.
- Keep SDK scrubbing enabled; no broad HTTP, database, browser, authentication or extraction instrumentation.
- No new question-owned database writes, browser storage, history, replay, source publication or schema changes.
- Preserve model routing, retries, token limits, demo accounting, session authority, exact citation checks and public failure responses.
- Tests never call a real model or live exporter and never use the Neon application database.
- Additional paid model reproduction and production secret/IAM/revision changes are not authorized by this plan.
- Preserve native execution in this session, followed by an independent whole-branch review; never merge the PR.

## Review Focus

- Concurrent requests: question, evidence, model and final-answer spans must belong to the correct request trace.
- Streaming disconnect/revocation: traces must terminate without publishing a successful completion for cancelled work.
- Unexpected upstream exceptions: credentials must remain excluded even when a transport or validation exception echoes data.
- Missing credentials/exporter failure: Ask AI must retain its existing behavior and tests must remain offline.
- Non-model outcomes: clarification, unsupported requests and absent guidance must still have an intelligible request trace without invented model activity.

## Files and responsibilities

- `app/telemetry.py`: opt-in SDK configuration, credential scrubbing, flush/shutdown and Ask AI instrumentation settings.
- `app/qa_telemetry.py`: request/stage span lifetimes, approved request/answer content and bounded failure details; no model or database calls.
- `app/main.py`: configure and close telemetry through application lifespan only.
- `app/qa_routes.py`: wrap actual answer production for both JSON and NDJSON.
- `app/qa.py`, `app/assistant.py`, `app/qa_generation.py`: attach stage spans to existing work without changing its order or business rules.
- `app/qa_agent.py`, `app/assistant_agent.py`: stable names and opt-in instrumentation for the three question agents.
- `app/qa_diagnostics.py`: forward safe failure information to the active request trace while preserving ordinary diagnostic logs.
- `app/page.py`: correct the temporary-state wording and disclose Logfire content retention.
- `tests/test_telemetry.py`, `tests/test_qa_telemetry.py`: offline SDK and actual request-path tests.
- `tests/conftest.py`, `tests/e2e/conftest.py`: explicitly prevent live telemetry in automated processes.
- `tests/e2e/test_ask_ai.py`: browser verification of the retention notice and existing dialog clearing.
- `pyproject.toml`, `uv.lock`, `.env.example`, `README.md`, `AGENTS.md`, `docs/database-design.md`: dependencies, configuration, operational instructions and the narrowly superseding retention policy.

### Task 1: Opt-in telemetry lifecycle and credential protection

**Interfaces:**
- Produce `configure_telemetry() -> bool`, `shutdown_telemetry() -> None` and `ask_ai_instrumentation() -> InstrumentationSettings | Literal[False]` in `app/telemetry.py`.
- `LOGFIRE_ENABLED=true` explicitly opts in; absent/false disables instrumentation and export. `LOGFIRE_TOKEN` is the production send-only credential. Local setup may reuse the existing ignored wizard credential.
- Settings enable content and disable binary content; configuration supplies service identity, the confirmed US origin, no console payload output and credential scrubbing.

- [x] Add `logfire` through `uv add logfire`; retain existing dependency constraints and inspect the resolved compatible SDK API. Reuse the wizard's ignored credential without printing it.
- [x] Add offline lifecycle tests and explicit suite/browser-server exporter guards. Assert disabled/missing-credential startup remains usable, no accidental live exporter exists, shutdown is bounded, and configuration failure does not break startup.
- [x] Add credential sentinel tests using Logfire's in-memory `TestExporter`: environment secrets and connection-string credentials must be absent from attributes, events, status descriptions and formatted messages, including a synthetic exception and generated response that echo them.
- [x] Run `uv run pytest tests/test_telemetry.py -q`; confirm the new behavior tests fail before implementation.
- [x] Implement the lifecycle and settings interface, keep SDK scrubbing on, and add targeted redaction of configured secret values where SDK defaults are insufficient. Do not instrument logging, HTTP or database clients globally.
- [x] Wire configuration/flush into FastAPI lifespan without changing pool/cleanup order. Document placeholder-only `LOGFIRE_ENABLED` and `LOGFIRE_TOKEN` in `.env.example`.
- [x] Run the focused tests, `uv run ruff check`, `uv run mypy` and `bash scripts/test.sh uv run pytest`; require every check to pass before committing this task with its dependencies and configuration.

### Task 2: Complete Ask AI trace and model linkage

**Interfaces:**
- Consume Task 1's `ask_ai_instrumentation()` in the existing three question-agent builders.
- Produce `question_trace(request: AskRequest) -> AbstractContextManager[QuestionTrace]`, `trace_stage(stage: TraceStage) -> AbstractContextManager[None]` and `record_failure(stage: Stage, error: BaseException) -> None` in `app/qa_telemetry.py`.
- `QuestionTrace.complete(answer: QuestionAnswer) -> None` records the checked response. `TraceStage` is a fixed vocabulary for capture, planning, retrieval, embedding, generation, validation and finalization.
- Use fixed span names: `Ask AI request` and `Ask AI <stage>`. Question text belongs in structured attributes, never span names. Stable agent names are `ask_ai_planner`, `ask_ai_licensing`, and `ask_ai_progress`.
- Preserve existing allowlisted failure categories/codes. For Pydantic validation failures inspect the bounded cause chain and record field locations and error types without raw transport messages or exception tracebacks.

- [ ] Add parameterized actual HTTP request tests with the in-memory exporter for JSON/NDJSON and unified/licensing/progress paths. Assert captured question, actual instructions/prompt evidence, model response, reported token usage and final checked answer; assert model/embedding/request spans share the correct trace and ordinary logs remain content-free.
- [ ] Add rejected structured-output and invalid-citation cases. Assert model output is inspectable, the responsible stage and validation details are present, the public unavailable answer is unchanged and question-owned database tables remain empty.
- [ ] Add concurrency, cancellation/revocation, absent-guidance/clarification and exporter-failure cases. Assert trace separation, terminated spans, no successful completion for cancelled work, no extra model calls and unchanged application responses.
- [ ] Run `uv run pytest tests/test_qa_telemetry.py -q`; confirm failure before implementation.
- [ ] Implement request/stage helpers with explicit exception recording rules; unexpected application and transport errors receive safe metadata rather than arbitrary messages. Ensure exporter/serialization errors cannot mask application exceptions.
- [ ] Wrap the `answer` producer closure in `app/qa_routes.py`; complete the root span only with the actual checked answer. Place spans around the existing operations in `app/qa.py`, `app/assistant.py` and `app/qa_generation.py`. Forward diagnostics without changing the ordinary warning format.
- [ ] Add names and per-agent settings to `build_qa_agent`, `build_question_planner` and `build_progress_agent`. Do not enable instrumentation globally for other agents.
- [ ] Run focused QA/stream/authority tests, `uv run ruff check`, `uv run mypy` and `bash scripts/test.sh uv run pytest`; commit only after every check passes.

### Task 3: Retention disclosure, real ingestion and reviewable rollout

**Interfaces:**
- Consume Task 2's completed request trace; no new public API or database schema.
- Dialog copy: `Questions and answers clear from this window when it closes. When debugging telemetry is enabled, questions, evidence and responses are retained in Logfire. Use synthetic information only.`
- Document the existing project's retention/access controls without changing them or promising that workspace cleanup deletes Logfire content.

- [ ] Add a browser assertion that the Ask AI dialog displays the retention notice and still clears question/answer content on close/reopen without storage or replay. Run it and confirm failure before changing markup.
- [ ] Update `app/page.py`, `README.md`, agent guidance, and **Temporary questions and legacy citation relations** in `docs/database-design.md`. Link the superseding design; retain `docs/proposal.md` and historical specs unchanged.
- [ ] Document production secret delivery, exact enabled configuration, default disabled behavior, rollback by disabling telemetry, ordinary log boundaries, and local use of the ignored wizard credential. Keep the pending demo Scheduler/IAM work outside this rollout.
- [ ] Run the real local app against disposable synthetic PostgreSQL with TestModel and real model requests disabled, export one representative Ask AI operation to the confirmed Logfire project, and flush. This is a controlled setup verification, separate from offline automated tests, with no paid model calls.
- [ ] Query fresh telemetry through the authenticated release-matched Logfire CLI in `elizabethpine4/onboard-hq`. Verify service, timestamps, question/answer/model content, parent-child linkage, scrubbing and completed span lifetimes; return the verified trace link. Do not claim ingestion success from a flush alone.
- [ ] Run `uv run ruff check`, `uv run mypy` and `bash scripts/test.sh uv run pytest`. Perform the independent whole-branch review and resolve findings with focused regressions and the required checks.
- [ ] Commit the verified change; use the PR diagram skill to open a PR with Summary citing `docs/proposal.md` and the named database-design section, Test plan checklist and one code-verified Mermaid diagram. Push and run `gh pr checks --watch`; report all results and never merge.
- [ ] Present exact proposed Secret Manager/IAM/Cloud Run revision changes for approval after code and rollout instructions are concrete. Production app ingestion remains pending until deployment is authorized and verified.
