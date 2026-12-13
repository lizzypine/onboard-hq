# Demo and Permanent Owner Login Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provide one shared login form for private permanent-owner credentials and the existing demo credentials, preserving owner data while deleting isolated demo workspaces on logout/expiry.

**Architecture:** Use PostgreSQL-owned opaque cookie sessions and explicit request-scoped workspace access passed into every repository. Account provisioning/reset and demo cleanup are private operator commands; migrations preserve existing application records in the permanent workspace. Enable the browser login only after repository isolation, capability checks, and recovery/session boundaries are tested together.

**Tech Stack:** Existing FastAPI/Pydantic, psycopg/PostgreSQL 18, dbmate, native JavaScript, pytest/Playwright; add `pwdlib[argon2]` for password hashing. Preserve the existing generation/embedding gateways and TestModel guards.

**Spec:** `docs/superpowers/specs/2026-12-12-demo-session-workspaces-design.md`; database target: **Demo sessions and permanent owner account** in `docs/database-design.md`. PR #64 merged as `9780ce3`; that merge approves the written design despite its original draft-status paragraph. Do not rewrite the design as an approval log.

## Global Constraints

- Keep `docs/proposal.md` unchanged. Use synthetic provider records and administrative updates only.
- Keep username `demo` and the exact existing environment-provided `DEMO_PASSWORD`; do not impose the new owner's password policy on that value.
- Owner username: ASCII letters/digits/dot/underscore/hyphen, 3–64 characters; trim and lowercase, reserving `demo` case-insensitively. Owner passwords: 15–128 Unicode characters, exact comparison without trimming, normalization, or truncation.
- One permanent account, privately created/reset using hidden terminal input; no registration/invitation page, default password, external identity provider, or HTTP account-creation/reset endpoint.
- At least 256 bits of opaque session entropy; persist only its digest. Cookie: HttpOnly, host-only, SameSite=Lax, Path=/, Secure outside explicit loopback development. Both session types expire absolutely after eight hours.
- Every private data request carries its captured nonsecret expected session identity. The cookie authenticates; the identity rejects stale views and never selects a workspace.
- Exact banner: “You are in demo mode. Logging out will remove any changes made during this session.” Persistent, non-dismissible, responsive, independent of simulated role, absent for owner.
- Demo logout/expiry deletes that demo's complete owned data. Owner logout/expiry deletes sessions only; private password reset revokes all owner sessions and retains all permanent records.
- Both simulated roles remain available; fresh/reloaded views default to Manager, API fallback stays `proposer`. Corpus management requires owner capability plus simulated Manager.
- No database connection or transaction lock spans model, embedding, or password-hash work. Revalidate session/context before later reads/writes and model finalization.
- Preserve immutable evidence, retry identities, atomic reviewed writes, assigned templates, exact licensing/progress evidence, and temporary question delivery without new question-owned writes.
- Cleanup at startup and every five minutes, bounded and safe across instances; expired demo data may await a running instance or explicit cleanup CLI, but expiry denies access immediately.
- Automated tests use only isolated loopback test PostgreSQL and TestModel with real requests disabled. Never read credentials into test logs or point tests at Neon.
- Run Ruff, mypy, and pytest after changes; never weaken checks, skip assertions, or loosen complexity/type rules. Run the complete local suite and CI before implementation handoff.
- Work off main, commit reviewable tasks, maintain one implementation PR and its code-backed diagram, watch checks after pushing, and never merge. Live Neon migrations, owner creation, cleanup, configuration changes, and deployment need separate authorization.

## Review Focus

1. An old tab submits Add provider/global choice/source changes after demo-to-owner switching or same-owner re-login: reject its stale session marker before any private read/write (Tasks 4, 7, 8).
2. Owner data already includes provider-only definitions and retained QA vocabulary references: migrate/delete demos without exposing private names or breaking permanent historical FKs (Tasks 1, 5, 9).
3. A login/password-reset/logout races model completion or a blocked stream: preserve committed owner data and prevent any revoked-session result from saving or appearing (Tasks 3, 4, 7, 9).
4. Browser storage, cross-tab notification, or back/forward-cache behavior differs: clear stale sensitive views and never replay frozen drafts or silently adopt a new session (Tasks 8, 10).
5. Unknown usernames, malformed credential JSON, excessive login attempts, or noninteractive CLI input: bounded work and generic credential-free errors without echoing secrets (Tasks 2, 3, 4).

---

## File boundaries and integration decisions

Keep this as one coordinated implementation: repository scoping, account login, and retention are not independently deployable subsystems. Intermediate commits may introduce unused foundations, but do not deploy a partly scoped app. Tasks 1 and 5–7 form the schema/repository compatibility boundary: keep them together in one working integration batch if changing the schema makes an old repository fail. Do not mark that batch green, hand it off, or move to browser activation while an existing regression fails. No temporary production scope fallback/default is allowed to make an intermediate test pass.

| Files | Responsibility |
| --- | --- |
| `app/auth_models.py`, `app/rules/auth.py` | Immutable access/session/account contracts and pure credential/context/capability rules. |
| `app/auth_config.py`, `app/passwords.py` | Environment/origin/cookie policy; bounded library hashing and verification. |
| `app/repository/auth_accounts.py`, `app/accounts.py` | Singleton account storage and private create/reset CLI. |
| `app/repository/auth_sessions.py`, `app/auth.py` | Cookie-session resolution, atomic login/replacement/logout and session-info. |
| `app/repository/auth_throttle.py` | Database-backed bounded login-window counters, independent of credential payloads. |
| `app/repository/workspaces.py` | Transaction entry/locks, permanent workspace lookup, and complete owned demo deletion. |
| `app/demo_baseline.py`, `app/repository/demo_baseline.py` | Pure reviewed sample values; transaction-local initialization against an explicitly provisioned catalog. |
| `app/session_cleanup.py` | Bounded expiry service, lifecycle loop, and explicit operator CLI. |
| `app/auth_routes.py`, `app/auth_middleware.py` | HTTP wiring/gating and response policy; no credential/business rules. |
| `app/login_page.py`, `app/static/login.js`, `app/static/auth.css` | Shared native login form and accessible presentation. |
| `app/static/session.js`, `app/static/session-storage.js` | Captured-session fetch boundaries, aborts/logout/cross-tab handling; allowlisted recovery envelopes/cleanup. |
| Existing routes/repositories/controllers | Explicit access propagation and existing feature behavior, without responsibility drift. |

Decisions for implementers:

- `APP_ORIGIN` is the exact configured origin, without credentials/path/query/fragment. Production requires HTTPS; insecure HTTP cookies require normalized development and a loopback origin. Do not trust arbitrary forwarded headers. `.env.example` contains placeholders only.
- Production cookie name: `__Host-onboard_session`; loopback development: `onboard_session`. Tokens use `secrets.token_urlsafe(32)` and SHA-256 digests; separate random UUID `context_id` is the nonsecret view marker.
- `X-Session-Context` contains captured `context_id`, or literal `anonymous` on the login form when session bootstrap returns 401. `X-Onboard-Request: 1`, JSON content type, and exact Origin are required on mutations, including login/logout.
- Missing/expired authentication: 401 `code=authentication_required`; stale/missing expected context with a valid cookie: 409 `code=session_changed`; cross-site/capability denial: 403. JSON error bodies never echo credential input. Existing record/version conflict behavior remains separate.
- Bootstrap: `GET /auth/session` returns 200 `SessionInfo` for valid sessions and 401 for absent/expired sessions. `GET /login` and its named assets plus exact GET/HEAD `/healthz` are public. `POST /auth/login` accepts only username/password and the expected-prior-context header. `POST /auth/logout` has no workspace/account target field.
- Add `auth_login_windows`: fixed buckets `all`, `demo`, `owner`, one-minute database-clock windows, limits 100/30/10 attempts respectively. Non-exact-demo usernames all use the owner bucket; arbitrary usernames never create unbounded keys. Reserve/count attempts before hashing; return generic 429 with Retry-After. Cleanup windows older than two minutes. Do not store attempted passwords or raw usernames/IPs.
- Lock namespace uses two-key PostgreSQL advisory transaction locks: `(11001, account_id)`, `(11002, workspace_id)`; singleton provisioning `(11003, 1)`. Shared locks for active access; exclusive locks for account reset/workspace teardown. Acquire account before workspace; when transitions touch multiple workspaces, sort workspace IDs. Keep the existing retry/provider/child lock order after these locks.
- `WorkspaceAccess` is an immutable discriminated union of `SessionAccess` and `OperatorAccess`. `SessionAccess` carries DB session/account/workspace identifiers, expected context, and captured credential version. `OperatorAccess` requires an explicit permanent workspace ID and is constructible only by private tooling/explicit development wiring, never request payloads. No repository constructor has an implicit unscoped/permanent fallback.
- `Conn` means `AsyncConnection[dict[str, Any]]`; public context models use the producing task's frozen Pydantic types. `SessionView` in JavaScript is the validated public `SessionInfo` plus a view-local abort state; it never includes a bearer token or hash.
- Keep `connection(pool)` as low-level, credential-free infrastructure for authentication/bootstrap/operator code. Add `scoped_connection(pool, access, *, repeatable_read=False)` for business repositories. Set transaction characteristics first, acquire advisory locks, then validate account/session rows with `SELECT ... FOR SHARE`, checking workspace kind, credential version, context and `clock_timestamp()`. Use normal READ COMMITTED for ordinary operations and REPEATABLE READ for coherent evidence snapshots. Do not request SQL `READ ONLY`: these business-read paths take auth row locks but still perform no provider/question-owned writes. PostgreSQL can freeze a repeatable-read snapshot before an advisory-lock wait; locking the auth rows detects intervening deletion/update with SQLSTATE 40001. Catch that only around validity validation, roll back, and fail closed with `SessionChanged` before business SQL; never use a stale snapshot or automatically replay work. This uses one checked-out connection and no session-level locks. See [PostgreSQL locking semantics](https://www.postgresql.org/docs/18/explicit-locking.html).
- Default login body bound: 4,096 bytes plus sufficient allowance for the configured exact demo credential's UTF-8 length. Owner password fields remain `SecretStr`; malformed/oversized/invalid login payloads use a generic auth-only validation handler without Pydantic's submitted-input echo. Hash/verify off-loop with at most two concurrent operations per process and a bounded wait; perform a dummy library verification for unknown owner usernames.
- Existing normalized-schema upgrade fixtures may need an explicitly named legacy test helper. Do not keep a production unscoped query branch, weaken upgrade coverage, or make request isolation depend on optional workspace arguments to preserve those fixtures.

### Task 1: Database ownership, session/account schema, and migration preservation

**Files:**
- Create: `db/migrations/20261212000100_auth_workspaces.sql`, `tests/test_auth_schema.py`, `tests/test_auth_upgrade.py`.
- Modify: `db/schema.sql`, `tests/conftest.py`, `tests/fixtures/current_database.py`, existing migration/deletion/upgrade tests as their schema assumptions require.

**Interfaces:**
- Consumes: the current thirty-five-table schema and immutable owner/evidence constraints.
- Produces: `workspaces`, singleton `owner_accounts`, `auth_sessions`, `auth_login_windows`; required workspace ownership on providers, updates, checklist edits, requirement comments and status choices; nullable ownership on requirement definitions (NULL means shared).
- Produces: relationally enforced workspace-qualified UUID uniqueness and ownership, with provider-owned composite FKs preventing mismatched child scopes. Session/account/workspace kinds and one-session-per-demo are constrained; one permanent workspace and one owner are enforced independently of usernames.

- [ ] **Step 1: Write failing migration/constraint tests.** Name assertions `test_upgrade_preserves_permanent_ids_and_history`, `test_scoped_receipts_allow_same_uuid_in_independent_workspaces`, `test_session_kind_and_owner_links_cannot_mismatch`, and `test_private_definitions_cannot_enter_shared_templates_or_licensing_links`. Existing progress, archives, UUIDs, audit timestamps, template fingerprints, and retained QA vocabulary references must be identical after backfill. A second permanent workspace/owner and owner reassignment must fail.
- [ ] **Step 2: Run the new tests red.** Run `uv run pytest tests/test_auth_schema.py tests/test_auth_upgrade.py -x`; expect failure because the new schema does not exist.
- [ ] **Step 3: Implement the forward migration and guarded rollback.** Backfill all existing records into the permanent workspace without credentials. Existing immutable audit/comment/choice triggers reject ordinary UPDATE, so backfill required owner columns using a transaction-local DDL constant default from the newly inserted permanent ID, then drop that default before migration commit; never disable the guards. Classify existing definitions referenced by shared templates/knowledge links as shared; assign remaining provider-only definitions to the permanent workspace without renaming IDs. Replace global UUID/name/choice uniqueness with scope-qualified constraints/indexes. Preserve normalized matching and all current captured references. Require explicit workspace values on new writes; no surviving database default that silently assigns authenticated records to owner. Extend owner-immutability/deletion guards; FK ordering must allow whole-demo deletion, including global choices referenced by captured QA state. Abort rollback once temporary/private state cannot be safely represented by the old model.
- [ ] **Step 4: Run green and regenerate schema from the disposable database.** Run the new tests plus `tests/test_foreign_key_deletes.py`, `tests/test_database_upgrade.py`, `tests/test_normalized_constraints.py`, `tests/test_provider_addition_constraints.py`, `tests/test_status_choices.py`. Update fixture inserts to supply their permanent workspace explicitly; preserve prior assertions. Generate the schema with PostgreSQL 18 tools against the guarded test URL only, then Ruff/mypy/pytest.
- [ ] **Step 5: Commit.** `git add db tests` and `git commit -m "feat: add workspace and private session schema"`.

### Task 2: Validated auth contracts, configuration, password library, and bounded throttling

**Files:**
- Create: `app/auth_models.py`, `app/auth_config.py`, `app/passwords.py`, `app/rules/auth.py`, `app/repository/auth_throttle.py`, `tests/test_auth_rules.py`, `tests/test_passwords.py`, `tests/test_auth_throttle.py`.
- Modify: `pyproject.toml`, `uv.lock`, `.env.example`.

**Interfaces:**
- Produces: frozen `SessionAccess`, `OperatorAccess`, `WorkspaceAccess`, `SessionInfo`, `LoginRequest`, `StoredOwner`, `VerifiedLogin`, `IssuedSession`; password fields use `SecretStr` and internal digest/hash fields never appear in public session models. `VerifiedLogin` contains demo kind or owner ID/credential version after verification; `IssuedSession` is an internal non-public result containing its private bearer token and public `SessionInfo`.
- Produces: `load_auth_settings() -> AuthSettings`; `normalize_owner_username(value: str) -> str`; `validate_owner_password(value: str) -> str`; `require_owner(access: WorkspaceAccess) -> None`; auth exceptions `AuthenticationRequired`, `SessionChanged`, `AuthForbidden`, `LoginLimited`.
- Produces: `async hash_owner_password(password: SecretStr) -> str`, `async verify_owner_password(password: SecretStr, encoded_hash: str | None) -> bool`, `async reserve_login_attempt(pool: DatabasePool, *, exact_demo: bool) -> None`.

- [ ] **Step 1: Write failing tests with exact constraints.** Validate username lengths 2/3/64/65, reserved/case/whitespace names, owner password lengths 14/15/128/129 and preserved Unicode/spaces, non-echoing representations, malformed origin/env combinations, Secure policy, and dummy unknown-user verification. `test_attempt_buckets_are_bounded_and_shared_between_instances` checks fixed database-clock limits and Retry-After without username-key growth. Assert exact demo passwords remain outside owner validation.
- [ ] **Step 2: Run red.** `uv run pytest tests/test_auth_rules.py tests/test_passwords.py tests/test_auth_throttle.py -x`; expect missing auth modules.
- [ ] **Step 3: Implement the interfaces.** Add and lock `pwdlib[argon2]`; use Argon2id library verification rather than custom crypto. Offload bounded CPU work to threads; initialize the dummy hash without real credentials. Parse only explicit environment settings, enforce local-development exceptions, and implement atomic fixed-window throttle reservation in its own short transaction.
- [ ] **Step 4: Run green.** Run the three tests, verify two independently created password hashes verify correctly without equality, ensure no secret-bearing exceptions/logs, then required Ruff/mypy/pytest checks.
- [ ] **Step 5: Commit.** Stage exactly the task files and `git commit -m "feat: add validated authentication primitives"`.

### Task 3: Private owner provisioning and password recovery

**Files:**
- Create: `app/repository/auth_accounts.py`, `app/accounts.py`, `tests/test_owner_accounts.py`, `tests/test_owner_cli.py`.
- Modify: `README.md` only for the private commands and their authorization boundary.

**Interfaces:**
- Produces: `OwnerAccountRepository(pool)` with `async find(username: str) -> StoredOwner | None`, `async create(username: str, encoded_hash: str) -> StoredOwner`, and `async reset_password(username: str, encoded_hash: str) -> None`.
- Produces: `python -m app.accounts create-owner` and `python -m app.accounts reset-password`; username/password are interactive input, password twice via hidden terminal prompts, no password argv/environment option.
- Consumes: Task 2 validation/library and Task 1 permanent workspace/account/session schema. Account operations use the prescribed singleton/account/workspace locks.

- [ ] **Step 1: Write failing CLI/integration tests.** `test_private_create_binds_existing_data_and_rejects_second_owner`, `test_concurrent_private_create_commits_one_owner`, `test_reset_revokes_all_owner_sessions_without_deleting_data`, and `test_cli_refuses_non_tty_without_echoing_password`. Use synthetic credentials, subprocess/pseudo-terminal input and monkeypatched prompts; assert no secret in stdout/stderr/errors/argv and no public account endpoint exists. Race verification with credential reset and assert stale credential versions cannot later issue sessions.
- [ ] **Step 2: Run red.** `uv run pytest tests/test_owner_accounts.py tests/test_owner_cli.py -x`.
- [ ] **Step 3: Implement repository and CLI.** Hash before opening a transaction, lock singleton creation, insert one owner bound to the existing permanent workspace, and reject repeated create without modifying records. Reset obtains exclusive account lock and sorted workspace locks, increments credential version and revokes owner sessions atomically; no saved-data deletion. Convert prompt warnings/noninteractive execution into safe errors. Use existing `database_url()` configuration without printing it.
- [ ] **Step 4: Run green.** Run CLI/repository tests and confirm `--help` exposes no password argument and no connection values; required Ruff/mypy/pytest checks. Do not run either command against configured Neon.
- [ ] **Step 5: Commit.** `git commit -m "feat: add private owner account setup and reset"` with only task files staged.

### Task 4: Transaction-scoped access and atomic session lifecycle

**Files:**
- Create: `app/repository/workspaces.py`, `app/repository/auth_sessions.py`, `app/auth.py`, `tests/test_workspace_access.py`, `tests/test_auth_sessions.py`, `tests/test_auth_session_races.py`.
- Modify: `app/repository/__init__.py` only as needed for shared error mapping.

**Interfaces:**
- Produces: `async permanent_access(pool: DatabasePool) -> OperatorAccess`; `scoped_connection(pool: DatabasePool, access: WorkspaceAccess, *, repeatable_read: bool = False)` as an async context manager yielding the existing typed psycopg connection.
- Produces: `async delete_demo_workspace(conn: Conn, workspace_id: int) -> None`, valid only after exclusive workspace lock and positive demo-kind validation; never delete permanent rows through this function.
- Produces: `SessionRepository(pool)` with `resolve(token: str) -> SessionAccess`, `info(access: SessionAccess) -> SessionInfo`, `replace(candidate: VerifiedLogin, prior: SessionAccess | None, expected_prior: str) -> IssuedSession`, `logout(access: SessionAccess) -> None`. All are async. `VerifiedLogin` is a frozen internal result from credential verification, carrying owner ID/version or demo kind; `IssuedSession` has private bearer token plus public `SessionInfo` and never serializes as a public model.
- Produces: `async authenticate_login(pool: DatabasePool, request: LoginRequest, prior_cookie: str | None, expected_prior: str, settings: AuthSettings) -> IssuedSession`. Demo initialization is an injected transaction-local callable until Task 5 supplies it, not a partially committed login.

- [ ] **Step 1: Write failing transaction/session tests.** Test token digest-only storage, exact expiry boundaries using database clock, required session context, repeatable-read setup order, invalid session/account/workspace links, context reuse under a different cookie, owner multi-session retention, demo teardown, and login replacement across all four old/new account-kind combinations. Two concurrent replacements against one prior session must not delete/revoke the winner's replacement. `test_stale_add_provider_cannot_adopt_owner_cookie` asserts context rejection before its callback executes.
- [ ] **Step 2: Run red.** `uv run pytest tests/test_workspace_access.py tests/test_auth_sessions.py tests/test_auth_session_races.py -x`.
- [ ] **Step 3: Implement scoped transaction entry and session services.** Resolve candidate identity with a short read, reserve rate limits, release connection, verify/hash off-loop, then revalidate versions and prior context under ordered locks before creating a session. Use the specified auth-row locking checks and current-clock validation after waits; explicitly test snapshot-before-lock races and fail closed before business SQL. Login/demo initialization/replacement is one transaction. No stale/mismatch response clears or overwrites cookies. Logout revokes only its cookie-identified session and tears down a workspace only after checking its demo kind. Expired/missing session lookup is read-only; cleanup is separate.
- [ ] **Step 4: Run green.** Exercise concurrent instances and blocked validity locks, including repeatable-read snapshot acquisition before a committed logout/reset and a pool resized to one connection. Business callbacks must not execute on the stale snapshot. Cover commit/rollback around initialization failure, password reset against login, idempotent repeated logout, and owner data survival; run required checks.
- [ ] **Step 5: Commit.** `git commit -m "feat: add scoped sessions and safe logout lifecycle"`.

### Task 5: Workspace-owned provider initialization, definitions, and status catalogs

**Files:**
- Create: `app/demo_baseline.py`, `app/repository/demo_baseline.py`, `tests/test_demo_baseline.py`, `tests/test_workspace_catalogs.py`.
- Modify: `db/queries.py`, `db/seed.py`, `app/repository/providers.py`, `app/repository/provider_creation.py`, `app/repository/catalog.py`, `app/repository/status_choices.py`, `app/repository/provider_lifecycle.py`, query/catalog/provider/status/lifecycle tests and fixture helpers.

**Interfaces:**
- Produces: `async fetch_provider(conn: Conn, provider_id: int, *, workspace_id: int) -> StoredProvider`; no implicit unscoped runtime call.
- Produces: business repository constructors `ProviderRepository(pool: DatabasePool, access: WorkspaceAccess)`, `StatusChoiceRepository(pool, access)`, `ProviderLifecycleRepository(pool, access)`; existing public operation methods keep their payload/return contracts.
- Produces: transaction-local `async initialize_demo(conn: Conn, workspace_id: int) -> StoredProvider`, using pure baseline values and only compatible shared template membership. `resolve_definitions(conn, names, *, workspace_id: int | None)` explicitly distinguishes operator-created shared catalogs from workspace-only additions.
- Consumes: `scoped_connection`, explicit access, scoped UUID/schema constraints. Shared `CatalogRepository` remains an explicit operator configuration API, never exposed to demo requests.

- [ ] **Step 1: Write failing tests.** Create owner and two demos with the same sample creation UUID and assert five identical baseline values but disjoint provider/requirement IDs. Changing owner/demo A never alters demo B or a later fresh demo. Private additions/global custom choices are visible only to their workspace, shared definitions may be reused without mutation, and copied creation/choice UUIDs do not expose foreign receipts or conflict. Verify missing/incompatible baseline catalogs roll back login with no session/workspace leftovers.
- [ ] **Step 2: Run red.** `uv run pytest tests/test_demo_baseline.py tests/test_workspace_catalogs.py tests/test_queries.py -x`.
- [ ] **Step 3: Implement explicit provider/catalog scoping.** Add workspace predicates to root provider reads/lists/locks/lifecycle and creation receipts; insert owner scope explicitly. Scope all global choice reads and retries, membership fingerprints stay unchanged, and provider-only definition lookup checks own scope before inserting privately. Initialize the reviewed Dr. Kekoa Ejemplo baseline in the caller's login transaction, with no source binding mutation/model call. Adapt `db.seed` to explicit permanent operator scope and retain idempotent preservation of existing progress. Historical schema fixtures use named test-only legacy setup rather than a production bypass.
- [ ] **Step 4: Run green.** Run new tests and existing query/provider/catalog/status/lifecycle/upgrade suites, preserving archive and complete-checklist/version assertions, then required checks.
- [ ] **Step 5: Commit.** `git commit -m "feat: isolate provider and catalog data by workspace"`.

### Task 6: Scoped extraction, reviews, edits, comments, and history

**Files:**
- Modify: `app/repository/updates.py`, `app/repository/reviews.py`, `app/repository/checklist.py`, `app/repository/comments.py`, `app/repository/snapshots.py`, `app/reviews.py`, existing review/edit/comment/history tests.
- Create: `tests/test_workspace_workflows.py`, `tests/test_workspace_model_races.py`.

**Interfaces:**
- Produces: explicit `(pool: DatabasePool, access: WorkspaceAccess)` constructors for `UpdateRepository`, `ReviewRepository`, `ChecklistRepository`, `CommentRepository`; existing workflow APIs receive these scoped repositories.
- Produces: `fetch_update(conn: Conn, update_id: int, *, workspace_id: int) -> SavedUpdate` and scope-aware root locking/retry helpers. Snapshot helpers operate only on an owner already established in the caller's scoped transaction.

- [ ] **Step 1: Write failing tests.** Parameterize two-workspace attempts through update IDs, suggestion decisions, manual-edit/comment operation UUIDs, history lists, snapshots, and wrong-provider requirement IDs. Foreign IDs/keys return generic not-found; identical UUIDs in own workspaces can succeed independently. Verify Manager/Non-manager guards, atomic optional comments, immutable evidence, and stale requirement versions remain intact.
- [ ] **Step 2: Run red.** `uv run pytest tests/test_workspace_workflows.py tests/test_workspace_model_races.py -x`.
- [ ] **Step 3: Implement scoped workflow SQL and validity rechecks.** Scope before retry comparison, provider locks, evidence loading, or writes. `claim`, `complete`, `fail`, and terminal review/edit/comment reads each use `scoped_connection`; a revoked session cannot mark analysis failed/completed or save evidence after outbound work. Preserve the original proposal's date/scoping/acceptance rules and all immutable before/after audits. Do not catch auth expiration as a model/provider failure or add automatic extraction retries.
- [ ] **Step 4: Run green with explicit barriers.** Pause TestModel before result/failure finalization, log out/reset/expire, release it, and assert no post-revocation write. Owner committed evidence survives; demo child rows are gone. Verify no checked-out database connection exists during TestModel work; run existing workflow suites and required checks.
- [ ] **Step 5: Commit.** `git commit -m "feat: enforce workspace ownership across saved workflows"`.

### Task 7: Scoped Ask AI and owner-only shared source management

**Files:**
- Modify: `app/repository/qa.py`, `app/repository/qa_progress.py`, `app/repository/knowledge.py`, `app/repository/knowledge_reads.py`, `app/repository/knowledge_writes.py`, `app/knowledge.py`, `app/qa.py`, `app/assistant.py`, `app/qa_routes.py`, `app/knowledge_routes.py`.
- Create: `tests/test_workspace_qa.py`, `tests/test_workspace_knowledge.py`, `tests/test_workspace_streams.py`.

**Interfaces:**
- Produces: `QARepository(pool: DatabasePool, access: WorkspaceAccess)`, `KnowledgeRepository(pool, access)`; all capture/corpus/retrieve/finalize/source methods retain current return contracts but validate the access per transaction.
- Produces: plain `require_owner(access)` plus existing Manager checks at both source orchestration and persistence boundaries. Published citation/original reads apply retained-version visibility independently of simulated Manager role.

- [ ] **Step 1: Write failing access/evidence tests.** Demo Manager cannot view drafts, operation receipts or mutate/publish/withdraw/reindex shared sources. Demo Ask AI can read eligible published exact source evidence and its retained original. Owner Manager retains current source workflow, owner Non-manager retains its existing restrictions. A provider from another workspace cannot enter progress capture, retrieval hints, requirement bindings, or freshness reads.
- [ ] **Step 2: Run red.** `uv run pytest tests/test_workspace_qa.py tests/test_workspace_knowledge.py tests/test_workspace_streams.py -x`.
- [ ] **Step 3: Scope each outbound-call boundary.** Use scoped connections for capture, catalog materialization/retrieval, freshness and source mutations; replace their manual `SET ... REPEATABLE READ READ ONLY` with the helper's repeatable-read mode and auth-row validation. Keep business reads free of record mutations and keep model/embedding work outside transactions. Enforce a valid captured session before delivering later checked sections and terminal frames without adding question persistence or changing existing citation validation/generation policy. Reuse stream cancellation/backpressure cleanup; auth revocation cannot produce a successful final answer under a stale context. Source original readers must distinguish owner-only draft download from published retained evidence; no direct frontend fetch bypass.
- [ ] **Step 4: Run green.** Test logout/reset during blocked generation and blocked stream sends using deterministic events; assert cancellation/task cleanup and no success terminal after detected revocation. Existing temporary-question, citation, diagnostics, retrieval and exact-evidence tests continue to pass; run required checks.
- [ ] **Step 5: Commit.** `git commit -m "feat: scope Ask AI and restrict shared corpus management"`.

### Task 8: HTTP login/session boundary and shared frontend session handling

**Files:**
- Create: `app/auth_routes.py`, `app/auth_middleware.py`, `app/login_page.py`, `app/static/login.js`, `app/static/auth.css`, `app/static/session.js`, `app/static/session-storage.js`, `tests/test_login_http.py`, `tests/e2e/test_login_sessions.py`.
- Modify: `app/main.py`, `app/dependencies.py`, `app/page.py`, `app/comment_routes.py`, `app/status_choice_routes.py`, `app/qa_routes.py`, `app/knowledge_routes.py`, `app/static/onboarding.js`, `app/static/ask-stream.js`, `app/static/knowledge-editor.js`, `app/static/knowledge-ui.js`, `app/static/knowledge-manager.js`, `app/static/ask-ai-answer.js`, all retained draft/recovery owners and their tests. Retire `app/demo_auth.py` after replacing its tests.

**Interfaces:**
- Produces: `get_access(request: Request) -> WorkspaceAccess` alongside existing `get_pool`; every route instantiates explicit scoped repositories. Middleware gates before protected routing/body processing and preserves ASGI streaming.
- Produces: JavaScript `bootstrapSession() -> Promise<SessionView>`, `createSessionClient(view, {onInvalid})` exposing `request(path, options)`, `json(path, options)`, `logout()`, `dispose()`, and read-only `context`; `request` returns Response for streams/downloads. Each client captures one immutable identity and abort registry; never dynamically adopts the newest global identity for an old operation.
- Produces: session storage envelopes `{workspaceId, contextId, payload}` for the explicitly inventoried app recovery keys. Import/bootstrap ordering validates session and clears incompatible envelopes before any controller reads storage or loads providers.

- [ ] **Step 1: Write failing HTTP/browser tests.** One native username/password form accepts either credential type without a registration link/account selector; error/422 pages never echo secrets. Check exact Origin/header/content type and body bounds; Basic headers alone do not authenticate. Check cookie/no-store settings, protected unknown/static/docs routes, exact health boundaries, loopback-only development exception, independent owner availability when demo is unconfigured, and default proposer API role.
- [ ] **Step 2: Run red.** `uv run pytest tests/test_login_http.py tests/e2e/test_login_sessions.py -x`.
- [ ] **Step 3: Implement server wiring, then browser clients.** Add routes and exception mapping without moving business rules into `main.py`. All data APIs require matching context, including logout and source downloads; navigation/static/bootstrap exceptions remain narrowly defined. Use the captured request client in onboarding, Ask stream, source draft/original downloads, and evidence viewers; never put session IDs into URLs to work around download headers. Attach cleanup/expiry/cross-tab notifications without saving bearer tokens or questions.
- [ ] **Step 4: Implement shared login/logout and banner presentation.** Show the exact banner above controls only for authenticated demos in either role. Preserve labels, keyboard access, phone wrapping and Manager default/tint. Login captures prior identity once and verifies it on submission; stale forms don't refresh identity silently. Logout clears visible private state immediately, confirms commit before claiming deletion, supports read-only reconciliation and explicit retry, and isn't blocked by frozen drafts. Page restore/focus/BroadcastChannel invalidate old views and abort/ignore late responses before mounting a new session.
- [ ] **Step 5: Verify storage invariants green.** Inventory and migrate `provider-creation:v1`, `pending-checklist-edit:v2`, older checklist key exported from `checklist-recovery.js`, `pending-comment:v1`, `pending-review:v1`, `pending-status-choice:v1`, `pending-source-operation:v1`, and legacy `pending-questions:v1`, all under the `onboard-hq:` prefix. Remove only those old/unbound app values, never unrelated storage. Test denied storage/BroadcastChannel, two tabs, page-cache restore, frozen draft retry under replacement cookies, and uncertain logout; run existing recovery suites and required checks.
- [ ] **Step 6: Commit.** `git commit -m "feat: add shared login form and session-aware demo dashboard"`.

### Task 9: Bounded expiry cleanup and lifecycle cancellation

**Files:**
- Create: `app/session_cleanup.py`, `tests/test_session_cleanup.py`, `tests/test_session_cleanup_races.py`.
- Modify: `app/main.py` lifespan wiring, `app/repository/workspaces.py` deletion ordering as needed.

**Interfaces:**
- Produces: immutable `CleanupResult` with integer `demo_workspaces`, `owner_sessions`, and `login_windows` counts; `async cleanup_expired(pool: DatabasePool, *, batch_size: int = 25) -> CleanupResult`, without identifiers/credentials/evidence in logs.
- Produces: `async run_cleanup_loop(pool: DatabasePool, *, interval_seconds: float = 300) -> None`; `python -m app.session_cleanup` runs one bounded cleanup batch and reports only counts.

- [ ] **Step 1: Write failing expiry/deletion tests.** Fill a demo with provider additions, scoped/global vocabulary, immutable history/comments, and legacy QA references; expire it and assert all owned rows/private definitions disappear with no orphans. Owner sessions expire without touching permanent/shared rows. Use two cleanup instances plus simultaneous save/logout/reset; no deadlock, duplicate retention change, or permanent deletion.
- [ ] **Step 2: Run red.** `uv run pytest tests/test_session_cleanup.py tests/test_session_cleanup_races.py -x`.
- [ ] **Step 3: Implement bounded cleanup.** Select expired candidates without taking locks out of the established order, use nonblocking/skip-locked work where compatible with the shared namespace, recheck expiry under the exclusive workspace/account lock, and commit each bounded unit. Delete child data before private definitions as required by immutable/FK guards. Failed batches roll back and are retryable; no trigger disabling. Run once after pool startup, then every 300 seconds with proper shutdown cancellation before pool closure; no model calls or source ingestion.
- [ ] **Step 4: Run green.** Assert exact batch boundary, restart after injected failure, multi-instance contention, cleanup of old login buckets, access denial before physical cleanup, and bounded lifecycle shutdown. Existing blocked-send and migration/deletion tests remain green; required checks.
- [ ] **Step 5: Commit.** `git commit -m "feat: clean up expired demo sessions safely"`.

### Task 10: Real-browser isolation, rollout documentation, whole-branch verification and PR

**Files:**
- Create: `tests/e2e/test_demo_workspace_isolation.py`, `tests/e2e/test_owner_account.py`, `tests/e2e/test_session_recovery.py`.
- Modify: `tests/e2e/conftest.py`, `tests/e2e/server.py`, existing demo auth/browser tests, `README.md`, `.env.example`, `AGENTS.md`, `docs/database-design.md`, `docs/database-cutover.md`.

**Interfaces:**
- Consumes: all completed tasks and the same shared form/private CLI commands intended for users; no live auth/model/Neon fixtures.
- Produces: a reviewable implementation PR and exact private setup/rollout commands. No live account is created by this task.

- [ ] **Step 1: Write browser tests red before filling integration gaps.** Use independent contexts logging in with the same synthetic demo credentials and a synthetic privately provisioned owner. Cover sample equality/disjoint IDs, create/edit/review/comment/choice/archive, reload/restart, banner in both roles/mobile, owner current-data preservation and multiple sessions, and demo logout/re-login restoring baseline. Exercise foreign IDs/UUIDs through real HTTP, stale Add provider after account switching, two-tab logout and back/forward cache, storage-disabled behavior, and explicit frozen retries. Keep TestModel and external-request guards in subprocesses.
- [ ] **Step 2: Adapt the protected E2E harness without weakening production checks.** Existing bypass fixtures use explicit permanent operator access; protected loopback browser servers set normalized development plus auth enabled and configured `APP_ORIGIN`. Production cookie/opt-out/origin behavior is tested with HTTPS TestClient URLs; add a real HTTPS browser scenario if needed to prove Secure-cookie integration. Replace obsolete Basic prompt assertions with login-form assertions and explicit Basic-bypass denial; preserve credential-free response/log checks and exact health coverage.
- [ ] **Step 3: Run green and document actual commands.** Explain `python -m app.accounts create-owner`, `python -m app.accounts reset-password`, `python -m app.session_cleanup`, required origin/cookie settings, eight-hour expiry, independent demo browsers/shared tabs, preserved existing data, and absence of sign-up. Mark database schema decisions implemented only once migration/tests/schema snapshot agree. Update AGENTS.md responsibilities and superseded deferred-login guidance, without altering the proposal or broadening staff-role/real-data scope.
- [ ] **Step 4: Rehearse on isolated PostgreSQL.** Backup/restore an existing synthetic fixture, migrate, provision a synthetic owner privately, confirm every permanent record survives, demonstrate demo deletion and rollback guard, and verify dbmate reports no pending migrations. Record reproducible steps in the existing cutover document, not a dated progress log. Do not run a command against application Neon or deploy.
- [ ] **Step 5: Run required final checks.** `uv run ruff check`; `uv run mypy`; `bash scripts/test.sh uv run pytest`; inspect complete outputs for no failures/skips. Run the existing container smoke with synthetic credentials and correct origin/production mode. Obtain a whole-branch review for ownership gaps, stale-session races, no secret echo, source visibility and retained evidence; fix findings and rerun the checks relevant to actual changes.
- [ ] **Step 6: Finish the same feature PR.** Commit, push, update Summary/Test plan citing `docs/proposal.md` and database section **Demo sessions and permanent owner account**, invoke pr-diagram against the full actual code diff, and `gh pr checks --watch`. Report checks and the PR URL; do not merge. Give the user the private setup command and identify that live migration/deployment/account provisioning remain separate authorized rollout actions.

## Self-review checklist

- [x] Every approved spec section maps to a task: account setup/recovery (2–3), shared login/context (4, 8), baseline (5), ownership/retries (1, 4–7), immutable history/source capability (1, 6–7), banner/browser cleanup (8, 10), expiry/races (4, 6–7, 9), and release gates (10).
- [x] Review Focus items each have an explicit owning test step; no new question-owned storage, shared template mutation, hidden production bypass, or implicit permanent-workspace fallback exists.
- [x] Signatures/types/header/error names are consistent between tasks; named helper types are defined by the producing task. Historical fixtures have a test-only path without weakening current production ownership.
- [x] All migration, private-command, schema-dump and test commands use the intended database and never disclose credentials. No live Neon action is implied by this plan.
- [x] Keep feature activation coordinated: deploying migrations alone or enabling cookie login before all repository endpoints are scoped is not a supported intermediate release.
