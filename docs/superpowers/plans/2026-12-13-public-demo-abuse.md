# Public Demo Abuse Protection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep the synthetic demo open to strangers while limiting automated login, shared AI consumption, retained data, and the lifetime of compromised demo sessions.

**Architecture:** Add PostgreSQL-owned demo control, aggregate counters, fixed AI lease slots, and accepted-challenge digests. Enforce admission in short scoped transactions, keep external verification/generation outside database leases, and preserve existing receipt reconciliation and temporary question delivery. Activate production demo access only after the complete slice and its operational configuration are verified.

**Tech Stack:** Existing FastAPI, Pydantic/Pydantic AI, httpx, psycopg/PostgreSQL 18, dbmate, native JavaScript, pytest and Playwright. Managed Cloudflare Turnstile; Cloud Run Job/Cloud Scheduler for cleanup. No new Python dependency or model gateway.

**Spec:** `docs/superpowers/specs/2026-12-13-public-demo-abuse-design.md`; database target: **Public demo abuse protection** in `docs/database-design.md`. The merged design is the implementation scope; its draft-status wording is not an instruction to repeat brainstorming.

## Global Constraints

- Keep `docs/proposal.md` unchanged. Use synthetic provider records and administrative updates only.
- Preserve owner credentials, opaque cookies, exact Origin/session-context checks, simulated roles, immutable history, assigned templates, and retry comparisons.
- Maximum 50 physically retained demo workspaces; absolute session lifetime 8 hours.
- Combined AI submissions: 20 per demo workspace; admission rate 5 per fixed UTC minute; concurrency 1 per workspace and 4 across demos.
- Maximum 10 providers per workspace, including the sample and archived providers; 50 assigned requirements per provider, including at most 10 provider-only additions.
- Maximum 20 saved updates (including processing/failed), 100 standalone comments, 100 direct checklist edits, and 30 custom choices per workspace.
- Demo names: 150 characters; free-text statuses: 100; update input: 4,000. Existing question/comment limits remain. Preserve the existing stricter 80-character `ChoiceLabel` validation rather than expanding it to 100.
- Demo JSON mutations: 64 KiB of actual received bytes before decoding; login retains its separate smaller bounded reader, extended for a 2,048-character Turnstile token.
- Admitted demo AI operation: 90 seconds total, including all stages and streaming transport; AI leases expire after 120 seconds. Release only a matching lease generation.
- After admission, failures consume allowance. Rejected admissions and matching saved-update retries consume none. Model/embedding calls never hold a database lease.
- No question text, answers, UUIDs, plans, captures, candidates, citations, or question associations in new database rows. No answer recovery/cache/history, browser question persistence, or automatic replay.
- Personal/operator access consumes no demo counters or slots. Demo limits do not replace capability/role/version checks.
- Cleanup: every five minutes; maximum 100 attempted workspaces and 60 seconds per scheduled invocation, using bounded batches and nonblocking locks.
- Tests use only disposable loopback PostgreSQL, mocked Siteverify, and TestModel with real model requests disabled. No live model/evaluation/source calls or Neon tests.
- Run Ruff, mypy, and pytest after changes. Do not weaken checks or skip tests. Keep implementation off main, open a PR, maintain its code-verified diagram, watch CI, and never merge.
- Preparing code/runbooks does not deploy cloud resources. Neon migration requires separate authorization. Keep the reported $5 external cap as an unverified operational assumption, not an infrastructure-spending guarantee.

## Review Focus

1. A matching saved mutation is retried after its last quota slot is consumed: return the saved receipt; reject changed input with the original conflict semantics (Task 2).
2. A demo is revoked while an RR snapshot, idle generation, or blocked streaming send is waiting: reject subsequent business work/publication and cancel generation without touching owner data (Tasks 1, 3).
3. A stale request finishes after its expired slot has been reused: its finally handler must not release the replacement's workspace/global lease (Task 3).
4. A response is lost after a write, then a later request hits a limit: preserve frozen recovery until a correlated receipt/definite denial resolves that exact attempt (Task 5).
5. Cleanup overlaps login/replacement and a locked oldest workspace: preserve capacity accounting and skip busy rows without starving later expired/revoked demos (Tasks 1, 6).

---

## File boundaries and concrete decisions

One coordinated implementation is appropriate: challenge admission, counters, session validity, and cleanup share the same transaction and rollout boundary. Intermediate foundations are testable, but do not deploy partially wired protections. Keep SQL/repository changes and their fixture adaptations in a green integration batch when necessary.

| Files | Responsibility |
| --- | --- |
| New `app/demo_models.py`, `app/rules/demo_limits.py` | Frozen policy/lease/error contracts and pure demo-only input/output/capacity rules. |
| New `app/demo_config.py`, `app/turnstile.py` | Demo-specific environment validation and bounded external Siteverify adapter. |
| New `app/repository/demo_control.py`, `demo_usage.py`, `demo_admission.py` | Shared control/validity, transactional storage counters, AI slots and challenge/capacity admission. |
| New `app/demo_ai.py`, `app/demo_ai_stream.py`, `app/generation_limits.py` | AI deadlines/release, ASGI streaming lifetime, and request-local model settings. |
| New `app/demo_http.py` | Bounded authenticated demo-body buffering and allowlisted HTTP error mapping. |
| Existing auth/session/workspace and business repositories | Wire existing scope/role/retry transactions to the shared demo helpers. |
| Existing login/AI/save controllers; new `app/static/demo-limits.js` | Challenge presentation and exact limit feedback/recovery classification. |
| New `app/demo_control.py`; existing `app/session_cleanup.py` | Private revocation/enable/status CLI and bounded cleanup service/CLI. |
| New `deploy/demo-cleanup-job.yaml`, `docs/public-demo-operations.md` | Secret-free job template and reviewed operational setup/cutover/rollback instructions. |

### Schema

Use `db/migrations/20261213000100_public_demo_limits.sql`; generate `db/schema.sql` only from disposable PostgreSQL. Do not rewrite old migrations.

- `auth_demo_control`: singleton boolean primary key constrained true; `enabled boolean NOT NULL DEFAULT false`; `generation bigint NOT NULL DEFAULT 1 CHECK(generation>0)`.
- `demo_usage`: `workspace_id` primary key, constant `workspace_kind='demo'`, cascading composite FK to `workspaces(id,kind)`; nonnegative integer `providers_count`, `updates_count`, `comments_count`, `edits_count`, `choices_count`, `ai_submissions`, `ai_minute_count`; nullable `ai_minute_start timestamptz`. Unset minute implies zero minute count. Initialize sample providers_count to 1 inside atomic login.
- `demo_ai_slots`: exactly four seeded rows with primary key `slot_id CHECK(slot_id BETWEEN 1 AND 4)`, nullable `workspace_id REFERENCES demo_usage(workspace_id) ON DELETE SET NULL`, monotonically increasing nonnegative `lease_generation bigint`, nullable `leased_until timestamptz`. Unique partial index on non-null workspace_id enforces one slot per workspace. A non-null workspace requires a deadline; null workspace means free even if its old deadline remains after FK deletion. No runtime slot insertion/deletion.
- `demo_challenge_claims`: `token_digest bytea PRIMARY KEY CHECK(octet_length(token_digest)=32)`, `expires_at timestamptz NOT NULL`, expiry index. No raw token, username, IP, or workspace/question foreign key. Prune inside admission; cap retained digests at 180 (six intersecting fixed-minute buckets at the existing 30/minute demo rate).
- Add nullable `auth_sessions.demo_generation bigint`; demo sessions require non-null generation >=0, permanent sessions require null. Backfill existing demos with 0; control starts disabled at generation 1, making those sessions invalid in the new app without inventing usage. Extend `preserve_auth_identity` to preserve this field. New demo sessions capture only the enabled current positive generation.
- Name checks/FKs/indexes explicitly with the table prefix. Upgrade tests verify owner data/session preservation, old-demo rejection/deletion, usage cascade and slot-FK nulling. A down migration is an operator-reviewed schema rollback, never an automatic app fallback or data resurrection.

### Lock order and time

Reserve namespaces without colliding with existing `(11003,1)` owner provisioning:

1. Demo control shared `(11004,0)` for operations involving a demo; exclusive for disable/generation change. Read the control row `FOR SHARE` after taking the lock. Under REPEATABLE READ, an intervening row change must raise/translate serialization failure rather than accept an old snapshot.
2. Existing owner-account locks `(11001,account_id)` in ascending order when a transition involves the owner.
3. Login-only capacity gate `(11005,0)` when creating/replacing a demo.
4. Existing workspace locks `(11002,workspace_id)` in ascending order.
5. Demo usage row `FOR UPDATE` for mutations/admission, before retry/provider locks. Extend `scoped_connection(..., demo_write: bool=False)`; reads retain the current lightweight path. A missing usage row for a valid new demo is an error, never a fallback.
6. Existing retry, provider and child locks; existing status-choice catalog lock retains its position.
7. AI-slot gate `(11006,0)` and slot rows in slot_id order. Slot reclamation/release never acquires another workspace/usage lock. Release can run after revocation/deletion and compares slot/workspace/generation exactly.

Cleanup follows control/account/workspace order using try-locks; deleting a workspace may null its global-slot FK but never waits to acquire the AI-slot advisory gate. A separate release transaction takes only the slot gate/rows. Disable holds only control locks/row; it does not delete workspaces or wait for model work. Use the PostgreSQL clock for quota/lease/expiry decisions and monotonic deadlines for bounded local operations. Never substitute today's date for proposal date-resolution rules.

### Shared interfaces

`Conn` remains the alias in `app/repository/workspaces.py`; access is the existing `WorkspaceAccess`. Contracts/errors and `is_demo` live in `app/demo_models.py`; control, usage and admission functions live in their named repository modules; runtime/scope and settings helpers live in `app/demo_ai.py` and `app/generation_limits.py`; transport helpers live in `app/demo_http.py`; drain contracts live in `app/session_cleanup.py`. Define these signatures before their consumers:

- `DemoLimits(FrozenAuth)`: the constants above, plus `max_output_tokens=8192`; `is_demo(access: WorkspaceAccess) -> bool`.
- `DemoLimitExceeded`: allowlisted `code`, safe message, optional integer `retry_after`; `DemoCapacityUnavailable` for 503; `DemoOutputInvalid` for extraction failure classification.
- `DemoAiLease(FrozenAuth)`: `workspace_id: int`, `slot_id: int`, `generation: int`, `operation_deadline: datetime`; no client request/question identity.
- `VerifiedChallenge(FrozenAuth)`: server-owned `token_digest: bytes`; creation possible only after validated Siteverify output in the login service, never from request fields.
- `async check_demo_control(conn: Conn, access: WorkspaceAccess) -> None`; `async set_demo_enabled(pool: DatabasePool, *, enabled: bool) -> int` returns current generation, incrementing it on disable.
- `async charge_demo_write(conn: Conn, access: WorkspaceAccess, resource: Literal['providers','updates','comments','edits','choices']) -> None`: caller holds usage lock, reconciles receipts and validates input first; increments only if permitted, in the same transaction as the new record.
- `async reserve_demo_ai(conn: Conn, access: WorkspaceAccess) -> DemoAiLease | None`; `async release_demo_ai(pool: DatabasePool, lease: DemoAiLease) -> bool`. Permanent/operator returns None and never touches slots.
- `demo_ai_scope(pool: DatabasePool, lease: DemoAiLease | None) -> AsyncContextManager[None]`: deadline, ContextVar settings, and shielded bounded release in finally; no DB lease spans yield.
- `apply_demo_generation_limits(settings: OpenAIChatModelSettings | None) -> OpenAIChatModelSettings | None`: pure merge with request-local max_tokens; always called by all four agent builders, including TestModel injection. Outside the scope preserve settings exactly.
- `async verify_turnstile(token: SecretStr, settings: DemoSettings, client: httpx.AsyncClient) -> VerifiedChallenge`.
- `async buffer_demo_body(scope: Scope, receive: Receive) -> Receive`: bound 65,536 actual bytes, return a replaying receive callable that forwards later disconnect messages. Call only after authenticating a demo mutation. Login uses its own reader.
- `async drain_cleanup(pool: DatabasePool, *, max_workspaces: int=100, deadline_seconds: float=60) -> CleanupDrainResult`; result contains attempted/deleted/skipped/backlog counts only.

## Task 1: Shared schema, session generation, and workspace admission

**Files:** Create the migration, `app/demo_models.py`, `app/repository/demo_control.py`, `app/repository/demo_admission.py`, `tests/test_demo_limits_schema.py`, `tests/test_demo_admission.py`, `tests/test_demo_revocation.py`, `tests/demo_fixtures.py`. Modify `app/auth_models.py`, `app/repository/auth_sessions.py`, `app/repository/workspaces.py`, `app/repository/demo_baseline.py`, `tests/conftest.py`, affected auth/session fixtures, and generated `db/schema.sql`.

**Interfaces:** Consume existing lock/access/session contracts. Produce the schema, `is_demo`, control checks/setter, and `scoped_connection(..., demo_write=False)` contract above; extend `SessionAccess` with immutable `demo_generation: int | None`. `SessionRepository.replace(..., *, challenge: VerifiedChallenge | None=None)` accepts only a server-verified digest when required by Task 4; Task 1 establishes generation/capacity/usage initialization. Add explicit synthetic demo helpers in `tests/demo_fixtures.py`; do not make repository constructors infer permanent access.

- [ ] **Step 1: Write failing tests.** `test_schema_rejects_owner_usage_and_duplicate_demo_slots`, `test_upgrade_preserves_owner_and_rejects_generation_zero`, `test_fiftieth_workspace_admitted_fifty_first_rejected`, `test_replacement_reuses_only_its_own_committed_slot`, `test_failed_baseline_rolls_back_all_admission`, and `test_revocation_wins_after_rr_snapshot_wait` assert the schema and exact boundaries. Assert fresh baseline count=1, changed identity rejected, owner remains valid across disable/enable, old demo never revives, and two independent pools cannot exceed 50.

  Pin initial state with `test_initial_demo_control_fails_closed(db_url)`:
  ```python
  with psycopg.connect(db_url) as conn:
      assert conn.execute("SELECT enabled,generation FROM auth_demo_control").fetchone() == (False, 1)
  ```
- [ ] **Step 2: Run red.** `bash scripts/test.sh uv run pytest tests/test_demo_limits_schema.py tests/test_demo_admission.py tests/test_demo_revocation.py -x` — new contract assertions fail before implementation.
- [ ] **Step 3: Implement the declared schema/locks/contracts.** Gate capacity count and atomic replacement; count expired/revoked rows until deletion. Check generation in both session resolution and every scoped transaction, using the RR row-lock safeguard. Return 503 with Retry-After 60 for capacity, without clearing cookies/old work on failure. Adapt migration-sensitive fixtures (including control/slot reseeding after truncation) in the same integration batch. Demo control remains disabled until explicitly enabled; test helpers enable it synthetically.
- [ ] **Step 4: Run green.** Run the new files plus existing auth schema/session/race/upgrade, workspace access/stream tests. New tests pass; owner and immutable session regressions remain intact. Run `uv run ruff check`, `uv run mypy`, and the full `bash scripts/test.sh uv run pytest` before declaring the integration batch green.
- [ ] **Step 5: Commit.** Stage this task's explicit files; `git commit -m "feat: add shared demo admission and revocable generations"`.

## Task 2: Transactional retained-data and input limits

**Files:** Create `app/rules/demo_limits.py`, `app/repository/demo_usage.py`, `app/demo_http.py`, `tests/test_demo_storage_limits.py`, `tests/test_demo_body_limits.py`, `tests/test_demo_limit_retries.py`. Modify provider/update/comment/checklist/status-choice repositories, `app/auth_middleware.py`, `app/main.py` error wiring, and affected fixtures/tests. Retain existing global Pydantic contracts for permanent users.

**Interfaces:** Consume Task 1's usage lock and `DemoLimitExceeded`; implement `charge_demo_write` and `buffer_demo_body`. Pure `require_demo_input(access: WorkspaceAccess, request: BaseModel) -> None` checks only known fields in the supported mutation models; `require_demo_checklist(template: ProviderTypeTemplate, additions: Sequence[AdditionalRequirementInput]) -> None` enforces 50/10 without mutating membership. `demo_http_error(error: DemoLimitExceeded | DemoCapacityUnavailable) -> JSONResponse` emits only allowlisted codes/messages.

- [ ] **Step 1: Write failing tests.** Parameterize exact allowed/rejected boundaries: providers 10/11 (including archived), additions 10/11, assigned rows 50/51, updates 20/21, comments and edits 100/101, choices 30/31; assert no partial provider/definition/comment/audit write on rejection. `test_matching_receipt_survives_full_quota_changed_receipt_conflicts` checks both branches for every retryable resource. Body tests stream 65,536/65,537 bytes without Content-Length and assert rejected bytes never reach JSON decoding/business work. Unicode text boundaries count characters; permanent requests retain prior validation.

  In `test_new_write_at_capacity_is_atomic`, capture counts before/after the rejected POST and assert:
  ```python
  assert response.status_code == 429
  assert response.json()["code"] == "demo_storage_limit"
  assert after_counts == before_counts
  assert "Retry-After" not in response.headers
  ```
- [ ] **Step 2: Run red.** `bash scripts/test.sh uv run pytest tests/test_demo_storage_limits.py tests/test_demo_body_limits.py tests/test_demo_limit_retries.py -x` — the missing limits fail.
- [ ] **Step 3: Implement limits at transaction boundaries.** Use `demo_write=True` before retry/provider locks; reconcile existing receipts before new input/counter charges. Charge counters only after role/scope/version/active-state validation, atomically with new records. Inline edit/review comments remain inside their records; reviews and comment-only checklist saves follow their existing owner path. Archive/restore creates no new quota slot; no-op edits remain rejected. Buffer demo mutation bodies before FastAPI decodes them; login keeps its separate bound. Return safe 422 for field-size violations, 413 for body size, 429 for storage limits without Retry-After.
- [ ] **Step 4: Run green.** New tests plus existing provider creation/additions/lifecycle, comments, checklist edits, reviews and choices pass. Concurrent writes through separate pools cannot overrun counters. Run Ruff, mypy and the full isolated suite.
- [ ] **Step 5: Commit.** `git commit -m "feat: bound demo records and mutation inputs"` after staging the explicit task files.

## Task 3: AI admission, bounded generation, and full transport lifetime

**Files:** Create `app/demo_ai.py`, `app/demo_ai_stream.py`, `app/generation_limits.py`, `tests/test_demo_ai_limits.py`, `tests/test_demo_ai_races.py`, `tests/test_demo_generation_limits.py`. Extend `app/repository/demo_admission.py`, `app/repository/updates.py`, `app/reviews.py`, `app/qa_routes.py`, `app/repository/qa.py`, `app/agent.py`, `app/qa_agent.py`, `app/assistant_agent.py`, `app/updates.py`, and `app/rules/demo_limits.py`.

**Interfaces:** Implement the shared `reserve_demo_ai`, `release_demo_ai`, `demo_ai_scope` and settings merge. Add `AdmittedUpdateClaim` (existing `UpdateClaim` plus request-local `lease: DemoAiLease | None`) returned by `UpdateRepository.claim`; update callers explicitly. Add `QARepository.preflight(request: AskRequest) -> None` for read-only provider/requirement ownership validation before admission/headers; normal capture/finalization still validate access and freshness. `DemoAiStreamingResponse(response: StreamingResponse, pool: DatabasePool, lease: DemoAiLease | None)` wraps the existing session-protected response's ASGI lifetime, not merely iterator creation.

- [ ] **Step 1: Write failing tests.** `test_twentieth_combined_submission_allowed_twenty_first_denied`, `test_sixth_minute_admission_denied_without_charge`, `test_one_workspace_and_four_global_leases`, and `test_failed_model_consumes_one_matching_update_retry_consumes_zero` assert counts and zero outbound calls on denial. `test_old_finally_cannot_release_reused_slot` reserves generation N, expires/reuses at N+1, then asserts `release_demo_ai(old) is False` and the new lease survives. Test 90-second cancellation, 120-second crash reclamation, invalid provider scope, tiny pool with no checked-out connection during outbound work, owner/demo context isolation, revocation during idle/blocked streaming, and zero new legacy question rows.

  After reusing the same slot in `test_old_finally_cannot_release_reused_slot`, assert:
  ```python
  assert new.slot_id == old.slot_id
  assert new.generation > old.generation
  assert await release_demo_ai(pool, old) is False
  assert await release_demo_ai(pool, new) is True
  ```
- [ ] **Step 2: Run red.** `bash scripts/test.sh uv run pytest tests/test_demo_ai_limits.py tests/test_demo_ai_races.py tests/test_demo_generation_limits.py -x` — absent admission/deadline/setting assertions fail.
- [ ] **Step 3: Implement admission and lifetime ownership.** Commit new update claim/snapshot/storage charge/AI admission together. Matching update retries return the old claim without reservation. Demo QA preflights then reserves with a fresh validated demo-write transaction before constructing a JSON or streaming response, so 429 is sent before NDJSON headers; normal capture rechecks scope. Permanent/operator QA follows its existing path without the extra preflight. Run JSON work inside `demo_ai_scope`; give streaming scope ownership to the outer ASGI wrapper, including blocked sends, disconnects and idle generation. Release on errors before response handoff too. Preserve existing session-stream validation and framing; do not persist the question request ID or attach it to a lease.
- [ ] **Step 4: Implement bounded output.** Apply request-local `max_tokens=8192` to all agent builders even with TestModel; do not mutate shared agents/settings or change routing/reasoning options. Within demo scope, raw extraction permits at most 50 suggestions/50 ambiguity strings (each ambiguity <=500 characters); requirement names <=150, status <=100, supporting/date text <=4,000. After ordinary scope/date processing, require at most one suggestion per assigned requirement, <=150 warnings of <=500 characters and a <=500-character message. Invalid/truncated output produces the existing visible failed-analysis/service-unavailable outcome, with no partial suggestions. Preserve unknown-requirement warnings and proposal acceptance/date tests. Cover output/usage exceptions in saved-analysis failure classification, without catching auth revocation as a model failure.
- [ ] **Step 5: Run green.** Run new tests, all question/stream/extraction regressions, Ruff, mypy and the full isolated suite; all must pass.
- [ ] **Step 6: Commit.** `git commit -m "feat: enforce shared demo AI allowances and leases"` after staging this task's explicit files.

## Task 4: Server-verified Turnstile and accessible demo login

**Files:** Create `app/demo_config.py`, `app/turnstile.py`, `tests/test_turnstile.py`, `tests/test_demo_challenge_login.py`, `tests/e2e/test_demo_challenge.py`. Modify `app/auth.py`, `app/auth_models.py`, `app/auth_routes.py`, `app/login_page.py`, `app/static/login.js`, `app/static/auth.css`, `app/auth_errors.py`, admission replay handling, `.env.example`, and auth/e2e fixtures/server dependency overrides.

**Interfaces:** `DemoSettings(FrozenAuth)` owns public site key, `SecretStr` verification secret, expected hostname and development-only opt-out. `load_demo_settings() -> DemoSettings` is called for demo verification, independently of owner auth configuration. `LoginRequest` adds optional `turnstile_token: SecretStr | None`; `verify_turnstile` produces the server-only `VerifiedChallenge`. `render_login_page(site_key: str | None) -> str` HTML-escapes only public configuration. Session replacement inserts the digest claim inside its existing atomic admission transaction.

- [ ] **Step 1: Write failing tests.** Reject missing/oversize tokens, failed verification, wrong hostname/action, expired/replayed tokens, duplicate concurrent claims and malformed/oversize remote JSON; no workspace/session/usage row is created. Assert existing login throttling precedes verification/password work and owner login never calls Siteverify. Browser tests cover exact demo username, switching usernames, expiry/error resets, keyboard use, password toggle, explicit challenge retry, no storage, and direct HTTP omission rejection. Mock the widget and Siteverify with deterministic synthetic values; never load the real service in automated tests.

  In `test_direct_demo_login_requires_challenge`, submit valid synthetic demo credentials without a token and assert:
  ```python
  assert response.status_code == 400
  assert after_counts == before_counts
  assert "set-cookie" not in response.headers
  ```
- [ ] **Step 2: Run red.** `bash scripts/test.sh uv run pytest tests/test_turnstile.py tests/test_demo_challenge_login.py tests/e2e/test_demo_challenge.py -x` — unverified demo login or missing widget behavior fails.
- [ ] **Step 3: Implement configuration, adapter and login.** Environment keys: `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY`, `TURNSTILE_EXPECTED_HOSTNAME`, `TURNSTILE_DISABLED`. Disabled bypass requires normalized development plus explicit true; production demo fails closed on missing/invalid challenge configuration while owner login remains usable. Expected hostname must match APP_ORIGIN and production widget registration. POST Siteverify over HTTPS with total timeout 5 seconds, no automatic retry, <=8 KiB streamed response, bounded Pydantic output and action `demo_login`; omit remoteip. Verify before password comparison; after valid credentials insert SHA-256 digest once with five-minute retention and the 180-row bound, pruning expired claims under the capacity gate. Extend the existing login byte limit by 12,288 bytes for escaped token JSON; do not make it the general 64 KiB reader. Generic 400 for invalid challenge, 503 for outage/configuration; never echo remote payloads. Reset/reveal the managed widget as specified; no secret in markup/storage/logs.
- [ ] **Step 4: Run green.** New tests plus protected login/session/account and visual-refresh browser tests pass with explicit development bypass or mocked verification. Production bypass tests fail closed. Run Ruff, mypy and the full isolated suite. Do not enable production demo control yet.
- [ ] **Step 5: Commit.** `git commit -m "feat: verify public demo logins with Turnstile"` after staging explicit task files.

## Task 5: Limit feedback and safe browser recovery

**Files:** Create `app/static/demo-limits.js`, `tests/e2e/test_demo_limit_feedback.py`. Modify `app/static/onboarding.js`, `ask-stream.js`, `ask-ai.js`, `providers.js`, `provider-wizard.js`, `checklist.js`, `comments.js`, `status-choices.js`, and only the recovery modules whose existing frozen-envelope handling needs a new definite-denial branch.

**Interfaces:** `demoLimitMessage(error) -> string | null` and `isDefiniteDemoDenial(error) -> boolean` in the pure JS helper classify an allowlisted code plus a complete correlated response; no HTTP/storage/model calls. Keep existing API error `status` and `code`; expose Retry-After seconds for display without scheduling automatic retries. Existing controllers retain authority over drafts, identities, requests and reconciliation.

- [ ] **Step 1: Write failing browser tests.** At allowance exhaustion, show “This demo session has used its 20 AI requests. You can still view and review saved work.” Assert no replay, clear waiting state, retain current question only while its view is open, and allow review of existing suggestions. For every save controller, inject a lost committed response then a limit response to a distinct attempt: the first remains frozen until its own receipt loads. A complete definite denial of a new unsaved request retains editable form values and creates no fake saved state. Test capacity login failure, minute/busy retry feedback, lifetime limits without reset promises, and owner unaffected.

  In `test_exhausted_question_keeps_current_view_input`, assert:
  ```python
  expect(page.locator("#ask-status")).to_have_text(
      "This demo session has used its 20 AI requests. You can still view and review saved work."
  )
  expect(page.locator("#ask-question")).to_have_value(question)
  ```
- [ ] **Step 2: Run red.** `bash scripts/test.sh uv run pytest tests/e2e/test_demo_limit_feedback.py -x` — incorrect messages, erased drafts or frozen-denial behavior fail.
- [ ] **Step 3: Implement presentation/recovery branches.** Distinguish codes `demo_ai_allowance`, `demo_ai_rate`, `demo_ai_busy`, `demo_storage_limit`, and `demo_capacity`; safe backend messages remain authoritative. Only a fully received denial for that exact unsaved attempt can thaw it. Keep unknown/transport responses frozen and use existing read-only reconciliation; no automatic write or AI retries. Provider creation must restore the complete five-step wizard draft on a definite quota denial rather than discard additions or force a saved-attempt screen. Preserve date help, focus, narrow-screen layout, role tint and comment/edit orchestration.
- [ ] **Step 4: Run green.** New browser tests and existing input/AI feedback, provider wizard, comments, checklist/review/status-choice recovery, temporary-question and mobile suites pass. Run Ruff, mypy and the full isolated suite.
- [ ] **Step 5: Commit.** `git commit -m "feat: explain demo limits without losing drafts"` after staging explicit task files.

## Task 6: Bounded cleanup, operator control, and deployment runbook

**Files:** Create `app/demo_control.py`, `docs/public-demo-operations.md`, `deploy/demo-cleanup-job.yaml`, `tests/test_demo_control_cli.py`, `tests/test_demo_cleanup_drain.py`. Modify `app/session_cleanup.py`, generation/cleanup helpers and relevant session cleanup tests, README, `.env.example`, AGENTS.md Layout and `docs/database-design.md` **Public demo abuse protection**.

**Interfaces:** Produce `drain_cleanup` and frozen `CleanupDrainResult` with integer `attempted`, `deleted`, `skipped`, `remaining_expired`, `remaining_revoked` counts. `python -m app.demo_control {disable,enable,status}` uses the shared control setter/checks without an HTTP endpoint or simulated role. `python -m app.session_cleanup --drain` invokes 100-attempt/60-second bounded mode; preserve existing one-batch invocation and lifecycle loop compatibility.

- [ ] **Step 1: Write failing tests.** Two invokers safely drain expired/revoked demos and replay digests, skip a locked earliest candidate and continue later candidates, obey both 100-attempt and 60-second limits, and leave owner sessions/data/shared sources intact except existing expired-owner-session cleanup. Disable rejects login/old session/stream publication atomically; enable admits only a new generation. CLI failure rolls back and prints only aggregate generic output. Assert no public cleanup/control endpoint exists.

  In `test_locked_first_workspace_does_not_starve_later_expiry`, hold the oldest workspace lock and assert the result of `drain_cleanup`:
  ```python
  assert result.skipped == 1
  assert result.deleted == 1
  assert result.attempted == 2
  assert owner_after == owner_before
  ```
- [ ] **Step 2: Run red.** `bash scripts/test.sh uv run pytest tests/test_demo_control_cli.py tests/test_demo_cleanup_drain.py tests/test_session_cleanup_races.py -x` — absent bounded drain/revocation behavior fails.
- [ ] **Step 3: Implement the CLI/drain.** Select bounded candidates using a cursor so skipped rows do not monopolize later batches; attempt each candidate at most once per invocation. Use nonblocking control/account/workspace locks in the documented order, per-transaction statement timeouts bounded by the remaining monotonic deadline, and recheck expiry/generation after locks. Cascade usage and safely null slots. Disable changes enabled/generation only, without synchronous deletion; cleanup removes those revoked workspaces. Application diagnostics use allowlisted reasons/aggregate counts, never visitor content, credentials, token/IP data or remote payloads.
- [ ] **Step 4: Write the operational artifacts.** Provide placeholder-only Cloud Run Job YAML (same reviewed image, cleanup CLI, timeout/resource limits, zero automated job retries); document authenticated Cloud Scheduler invocation every five minutes with a dedicated service account. Identify required Job invocation/secret/database privileges using the actual project during rollout, without granting Editor or embedding secrets in arguments/YAML. Document Turnstile hostname/action setup, environment configuration, initial disabled control, separate-authorized Neon migration, retiring old Cloud Run traffic/tags, revoked-generation cleanup, mocked smoke checks followed by production smoke within the authorized rollout, then explicit enable. Include rollback/disable and Cloud Run maximum-instance review; do not claim an instance setting is a dollar cap. Do not execute cloud/migration commands while preparing artifacts. Mark database documentation implemented only when schema/code exists; deployment status remains separately verified.
- [ ] **Step 5: Run green.** Run new/cleanup regression tests, Ruff, mypy and the full isolated suite. Inspect the job template for literal placeholders only, valid CLI arguments, and no credentials.
- [ ] **Step 6: Commit.** `git commit -m "feat: add bounded demo cleanup and operator controls"` after staging explicit task files.

## Task 7: Whole-slice verification, review, and PR handoff

**Files:** Add `tests/test_demo_protection_integration.py`, `tests/e2e/test_public_demo_protection.py`; modify only integration defects and associated tests/docs discovered in this slice. Update implementation PR description with actual evidence.

**Interfaces:** Consume Tasks 1–6 without new public APIs or retained question data. Existing TestModel/network guards apply in every layer. Execution method determines fresh-reviewer scheduling; a whole-branch review is required before handoff.

- [ ] **Step 1: Add failing integration scenarios.** Two public-demo browser contexts pass mocked challenges, receive separate synthetic workspaces, hit shared/individual limits without affecting owner data, approve saved suggestions after AI exhaustion, recover exact committed retries at capacity, and lose access on operator disable. Stream close/provider change/reload still cancels/forgets temporary questions. Simultaneous login, replacement, cleanup, revocation and stale lease release preserve all caps. Assert new persistent tables contain only the documented aggregate/lease/digest fields and no new question-owned records.

  In `test_question_admission_does_not_persist_question_records`, compare row counts across every existing `qa_*` question-owned table before/after an admitted successful demo question:
  ```python
  assert response.status_code == 200
  assert legacy_question_counts_after == legacy_question_counts_before
  assert usage_after.ai_submissions == usage_before.ai_submissions + 1
  ```
- [ ] **Step 2: Run the new integration tests.** `bash scripts/test.sh uv run pytest tests/test_demo_protection_integration.py tests/e2e/test_public_demo_protection.py -x`; if wiring defects exist, capture the failing assertion before correcting only that cause. If scenarios already pass, retain them as integration proof rather than manufacture a failure.
- [ ] **Step 3: Verify the complete branch.** Run `uv run ruff check` (All checks passed), `uv run mypy` (no issues), and `bash scripts/test.sh uv run pytest` (all pass, zero skips introduced), then `git diff --check` and unchanged-proposal verification. Review migration upgrades, bounded cancellation, UI recovery, legacy schema fixtures and allowed diagnostics. Record actual results, not estimated counts. The pre-existing licensing-editor close/reopen CI race observed on the design PR is not fixed by this work; inspect any recurrence before rerunning and never weaken or silently skip it.
- [ ] **Step 4: Request and address whole-branch review.** Use `requesting-code-review`; verify feedback using `receiving-code-review`. Commit integration corrections with their failing/passing evidence. Update AGENTS.md for actual responsibility changes and keep schema/target documentation accurate.
- [ ] **Step 5: Open the implementation PR.** Use `pr-diagram` to add one code-verified Mermaid diagram, preserve Summary/Test plan, cite `docs/proposal.md` and **Public demo abuse protection**. Push, run `gh pr checks --watch`, report all results, and leave merging to the user. Handoff lists remaining Turnstile keys, authorized Neon migration, job/Scheduler setup, production configuration/deployment/smoke and demo enable as operational work; do not describe repository completion as deployed protection.

## Self-review

The schema/control/capacity, storage/input limits, AI/output/stream limits, challenge/replay guard, browser feedback, cleanup/operator/runbook and integration/rollout requirements map to Tasks 1–7 respectively. The five Review Focus cases have explicit tests in their owning tasks. Interfaces, lock namespaces, enum spellings, timing values and fixed limits are shared above rather than redefined by each task. Preserve stricter existing validation and keep all non-demo behavior outside quota enforcement.

## Execution handoff

Review this plan before implementation and choose an execution method. Recommended: **Native**, implementing these tightly coupled transaction/session tasks in this session with one fresh whole-branch reviewer at the end. **Subagent-driven** is also available with a fresh implementer/reviewer gate per task; it incurs additional contexts and needs careful coordination of the shared schema/repository integration batch. No execution method has been selected yet.
