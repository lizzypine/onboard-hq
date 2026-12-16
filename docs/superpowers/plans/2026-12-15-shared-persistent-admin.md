# Shared Persistent Administrator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the fixed permanent administrator `demo-persistent-storage`, sharing the existing primary account's workspace and retaining saved data after logout or expiry.

**Architecture:** Keep the one permanent workspace and existing permanent-session authorization. Replace the singleton account bound with two unique immutable account kinds and add a private fixed-name provisioning operation. Reuse existing per-account credential versions and session revocation; introduce no public account administration.

**Tech Stack:** Python, FastAPI, Pydantic, PostgreSQL 18, dbmate, Argon2id, pytest, Playwright, TestModel.

**Spec:** `docs/superpowers/specs/2026-12-15-shared-persistent-admin-design.md`

## Global Constraints

- Fixed new username: `demo-persistent-storage`; account kinds: `primary` and `persistent_demo_admin`.
- At most one account of each kind, sharing the existing single permanent workspace. Preserve existing IDs, passwords, credential versions, sessions and saved histories.
- Both accounts retain the existing owner capability plus simulated Manager/Non-manager rules. No changes to the API fallback role or publication/version checks.
- Logout/expiry preserves permanent data; password reset revokes only the chosen account's sessions. Public `demo` remains temporary and isolated.
- Private provisioning requires an existing primary account and real hidden terminal input. No passwords in arguments, logs, chat, source files or startup defaults.
- Keep `docs/proposal.md` unchanged. Record the implemented schema separately from proposed targets in `docs/database-design.md`.
- Automated tests use disposable loopback PostgreSQL, TestModel, disabled real-model requests and an in-memory telemetry sink. Never use Neon for tests or schema dumps.
- Neon migration, production deployment and actual credential provisioning remain separate concrete rollout decisions.

## Review Focus

- Switching between permanent accounts sharing one workspace must still reject the previous browser context and frozen submission; Task 4 covers it.
- Resetting one account during idle/blocked Ask AI streaming must revoke only that account's work; Task 4 covers both streams.
- Two simultaneous provisioning attempts must never reset an account or create an arbitrary third account; Task 2 covers it.
- An upgrade with existing credentials, sessions and immutable saved history must preserve every original identity/value; Task 1 covers it.
- The demo-prefixed permanent username must never enter public-demo verification, quotas or cleanup; Tasks 3 and 4 cover it.

---

### Task 1: Bounded account migration and upgrade preservation

**Files:**
- Create: `db/migrations/20261215000100_shared_persistent_admin.sql`
- Create: `tests/test_persistent_admin_schema.py`
- Modify: `tests/test_auth_upgrade.py`, preserving its explicit historical demo-protection rollback check.
- Regenerate: `db/schema.sql`, from a disposable passwordless local database only.
- References: `tests/test_auth_schema.py`, `tests/test_auth_upgrade.py`, `tests/fixtures/legacy_database.py`, `tests/test_provider_additions_upgrade.py`.

**Interfaces:**
- `owner_accounts.account_kind`: non-null text, default `primary`, unique, allowed values `primary`/`persistent_demo_admin`.
- Enforce `(account_kind='persistent_demo_admin') = (username='demo-persistent-storage')`.
- `owner_accounts.singleton` is removed; all existing account/session/workspace foreign keys remain.
- Account kind cannot change after insertion; password hash and credential version may change normally.

- [x] **Step 1: Write database regression tests before the migration.**
  - `test_two_named_slots_share_one_permanent_workspace`: insert a primary and the exact named administrator; assert two account rows and one permanent workspace; a second row of either kind raises `UniqueViolation`.
  - `test_account_kind_and_reserved_name_must_match`: wrong kind, unknown kind, wrong fixed username and reserved name in primary slot raise integrity errors.
  - `test_account_kind_is_immutable_but_password_reset_is_allowed`: changing kind fails; changing hash/version retains the original account/workspace IDs.
  - `test_upgrade_preserves_existing_account_session_and_saved_history`: migrate using a temporary directory containing migrations before `20261215000100`, seed the legacy graph with `seed_legacy_graph` and migrate it forward, insert the existing primary account/session with SQL, snapshot with `stored_rows`, then apply the new migration and compare account/session values and saved history exactly. Only the new `primary` kind is added.
  - `test_downgrade_refuses_when_persistent_administrator_exists`: use guarded `dbmate(url, 'down')`; assert nonzero return and unchanged accounts/history. With only the primary account, down/up restores the bounded schema without changing existing data.
  - Update the existing backup/restore upgrade test to remove only the new account migration successfully, compare preserved history, and then assert rollback of `20261213000100` still fails when an owner exists. Do not replace the older rollback guard with a failure from a different migration.
- [x] **Step 2: Run the new file and verify the expected failures for the absent column/constraints.**
  Run: `uv run pytest tests/test_persistent_admin_schema.py -q`.
- [x] **Step 3: Add the forward migration and guarded down migration.** Add kind/constraints before removing the singleton column inside the migration transaction. Preserve the existing identity guards and add an account-kind immutability guard. Refuse conflicting reserved identities rather than rewriting them. Update the table comment. Down must not delete an account to recover the singleton schema.
- [x] **Step 4: Run the new schema file and existing auth schema/upgrade tests.**
  Run: `uv run pytest tests/test_persistent_admin_schema.py tests/test_auth_schema.py tests/test_auth_upgrade.py -q`.
- [x] **Step 5: Regenerate `db/schema.sql` with PostgreSQL 18/dbmate from `tests.database.disposable_database()`.** Validate the disposable URL before passing it as `DATABASE_URL`; never load `.env` or pass an application URL to dump. Re-run schema tests and inspect the generated diff for only this migration's changes.
- [x] **Step 6: Run required checks, then commit the migration, schema and its tests.**

### Task 2: Private bounded repository provisioning

**Files:**
- Modify: `app/repository/auth_accounts.py`
- Modify: `app/rules/auth.py`
- Create: `tests/test_persistent_admin_accounts.py`
- References: `tests/test_owner_accounts.py`.

**Interfaces:**
- `PERSISTENT_ADMIN_USERNAME = 'demo-persistent-storage'` in `app/rules/auth.py`.
- `normalize_primary_username(value: str) -> str`: existing normalization plus rejection of the reserved second-account name. Keep `normalize_owner_username` valid for login/reset of either account.
- `OwnerAccountRepository.create(username: str, encoded_hash: str) -> StoredOwner`: still provisions only the unique primary account.
- `OwnerAccountRepository.create_persistent_admin(encoded_hash: str) -> StoredOwner`: fixed name/kind; requires the primary and uses its existing workspace.
- Existing `StoredOwner`, `OWNER_COLUMNS` and session/access contracts need no new public fields; kind is a repository/schema provisioning boundary.

- [x] **Step 1: Write provisioning tests using real isolated PostgreSQL.**
  - `test_persistent_administrator_requires_primary`: creation raises `ValueError` with no inserted account when primary is absent.
  - `test_fixed_administrator_shares_primary_workspace_without_resetting_data`: create the primary, retain provider/checklist values, provision the second account, and assert distinct account IDs/hashes but equal workspace IDs and unchanged saved state.
  - `test_primary_creation_cannot_claim_reserved_admin_name`: reject the reserved username through `create`; generic login/reset normalization still accepts it.
  - `test_duplicate_and_concurrent_admin_creation_preserve_existing_credentials`: serial and concurrent retries return errors rather than replacing a hash/version; exactly one second account exists.
  - `test_second_arbitrary_primary_is_still_rejected`: preserve the current primary-account bound after the named second account exists.
- [x] **Step 2: Run this file to observe failures for the absent method/rule.**
  Run: `uv run pytest tests/test_persistent_admin_accounts.py -q`.
- [x] **Step 3: Implement the pure reserved-name creation rule and repository operation.** Both creation methods acquire the existing advisory transaction lock `(11003,1)`. Query the primary by kind, bind the new account to its immutable workspace, and reject duplicates. Keep reset keyed by normalized username and session deletion keyed by account ID.
- [x] **Step 4: Run new provisioning tests and existing owner-account tests.**
  Run: `uv run pytest tests/test_persistent_admin_accounts.py tests/test_owner_accounts.py -q`.
- [x] **Step 5: Run required checks, then commit provisioning and its tests.**

### Task 3: Fixed-name hidden-terminal CLI

**Files:**
- Modify: `app/accounts.py`
- Modify: `tests/auth_fixtures.py`
- Modify: `tests/test_owner_cli.py`

**Interfaces:**
- Add operation `python -m app.accounts create-persistent-admin`; it accepts no username/password arguments and prompts only for the hidden password and its confirmation.
- `read_credentials(*, fixed_username: str | None = None) -> tuple[str, SecretStr]`: preserve both TTY checks; skip the username prompt only when a fixed trusted username is supplied.
- Existing `create-owner` and `reset-password` retain their current username prompts and behavior.
- Test-only `run_private_cli(url, operation, username, password)` accepts `username=None` for the fixed-name operation and drives only the two hidden prompts in that case.

- [x] **Step 1: Add CLI regressions.**
  - `test_fixed_admin_cli_creates_only_named_account_in_hidden_terminal`: provision the primary, use the real PTY helper with `username=None`, verify the new hash matches its synthetic password and both accounts share the same workspace.
  - `test_fixed_admin_cli_requires_primary_and_rejects_duplicate`: failure leaves all credentials and saved data unchanged; do not add a default password.
  - Parameterize existing non-TTY and password-argument tests over the new operation; assert supplied secrets never appear in output.
  - Reset `demo-persistent-storage` through the existing username-based command and verify only its credential version changes.
- [x] **Step 2: Run the new CLI cases and verify failure for the unsupported operation.**
  Run: `uv run pytest tests/test_owner_cli.py -q`.
- [x] **Step 3: Add the parser choice, fixed-name hidden input and repository dispatch.** Preserve bounded hashing outside database leases, generic allowlisted errors, interruption handling and existing hidden-input safeguards. Print only nonsecret success/failure text.
- [x] **Step 4: Run all CLI/provisioning tests and verify password values remain absent from transcripts.**
  Run: `uv run pytest tests/test_owner_cli.py tests/test_persistent_admin_accounts.py -q`.
- [x] **Step 5: Run required checks, then commit the CLI and tests.**

### Task 4: Shared-account HTTP/browser verification and implemented documentation

**Files:**
- Create: `tests/persistent_admin_fixtures.py`
- Create: `tests/test_persistent_admin_sessions.py`
- Create: `tests/e2e/test_persistent_admin.py`
- Modify: `tests/test_workspace_streams.py` as needed for account-specific stream revocation cases.
- Modify: `tests/test_provider_additions_upgrade.py` to expect the thirteenth migration and its exact version while retaining all historical-data preservation assertions.
- Modify: `README.md`, `AGENTS.md`, `docs/database-design.md`, `docs/database-cutover.md`.
- Update status wording: `docs/superpowers/specs/2026-12-15-shared-persistent-admin-design.md` once implemented.

**Interfaces:**
- Test-only fixture helper `async def create_shared_admins(pool) -> tuple[StoredOwner, StoredOwner]`: create the two real accounts with distinct synthetic passwords, using the real password hasher/repository. Keep all fixture credentials outside production code.
- Reuse `tests/test_login_http.py` protected-client/login helpers, `SessionRepository`, and existing Playwright sign-in/edit helpers. No new public account API or frontend permission model.

- [x] **Step 1: Add integration and browser checks against the real consumers.**
  - `test_both_accounts_login_as_permanent_and_can_manage_sources`: real login without Turnstile input; `kind='permanent'`, same workspace, different contexts, `can_manage_sources=True`; each can read source-review options in Manager mode while Non-manager receives the existing denial.
  - `test_reset_revokes_only_selected_admin_and_preserves_shared_records`, parameterized by account: issue both sessions, reset one, verify its session is rejected while the other still reads the same saved provider values.
  - `test_expiry_removes_session_without_deleting_shared_progress`: expire one session and run bounded cleanup; preserve both accounts, the other session, and saved data.
  - `test_same_workspace_account_switch_rejects_stale_context`: switch accounts in one browser/client and attempt an old-context mutation; require the existing conflict response and unchanged saved values.
  - Stream case parameterized over selected account and idle/blocked send: reset that account during actual ASGI work; its producer cancels without publishing late data while the other account's stream remains valid and can complete. Keep pool-size-one coverage to catch held database leases.
  - Browser `test_shared_admin_edits_survive_logout_and_restart_for_both_accounts`: log in as the fixed administrator, save a synthetic checklist edit, log out, sign in as the primary and verify the same saved value/history; restart the app and verify it again as the fixed administrator.
  - In that protected browser workflow, confirm both accounts receive Manager controls/source-review access, while public demo starts independently, cannot see permanent providers, and its logout leaves permanent changes intact.
- [x] **Step 2: Run focused consumers and fix any implementation gaps through a failing regression first.** Do not weaken existing session, role or version checks to make tests pass.
  Run: `uv run pytest tests/test_persistent_admin_sessions.py tests/test_workspace_streams.py tests/e2e/test_persistent_admin.py -q`.
- [x] **Step 3: Update documentation and guidance to the implemented bounded exception.** Document all three login identities, fixed-name provisioning and username-based recovery, shared-record visibility, demo reset versus permanent persistence, account-specific revocation, and the separate rollout boundary. Replace only affected single-owner wording in AGENTS.md and the database design. Keep broader permanent-user administration deferred and the original proposal untouched.
- [ ] **Step 4: Run final local verification.**
  Run `uv run ruff check`, `uv run mypy`, and `uv run pytest` with the existing disposable-database and blocked-real-request guards. Inspect every failure, including unrelated ones, before reporting completion.
- [x] **Step 5: Obtain independent read-only review, address findings with meaningful tests, and commit the final changes.** Never merge as an agent.
- [ ] **Step 6: Push the feature branch and open the PR.** Cite `docs/proposal.md` and **Demo sessions and permanent owner account** in the Summary; record exact checks in Test plan. Apply the PR-diagram skill to the complete diff, then run `gh pr checks --watch` and report the result.
- [ ] **Step 7: Prepare the concrete production rollout for separate review.** Verify current schema/account/revision identities without printing credentials, specify the exact migration/image and backup checks, and provide the private terminal provisioning command. Do not apply Neon changes, create a production password, or deploy without that rollout authorization.
