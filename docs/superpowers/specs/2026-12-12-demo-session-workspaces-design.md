# Temporary demo workspaces and one permanent account

## Intent and status

Proposed target design, awaiting document approval. No application code, migration,
live database change, or deployment is authorized by this document alone.

Keep the existing `demo` username and exact environment-provided `DEMO_PASSWORD`.
Give each successful demo login a private workspace populated with known synthetic
sample data. Visitors can add providers and use the onboarding workflow. Logout
deletes that workspace and its changes; another login starts from the same sample
baseline. Concurrent sessions cannot read, change, or delete one another's data.

The user selected temporary workspaces in the existing PostgreSQL database and
one privately provisioned permanent username/password account for their own use.
Both account types use the same login form. The permanent account owns the existing
saved application data; logging out never deletes its workspace or saved records.
No public registration or invitation page is included. Additional permanent users,
self-service account administration, external sign-in providers, and actual staff
roles need subsequent designs.

`docs/proposal.md` remains unchanged. The **Demo sessions and permanent owner
account** section in `docs/database-design.md` mirrors this proposed target.
After approval, synchronize only the relevant deferred-login and shared-Basic-auth
guidance in AGENTS.md. The generated `db/schema.sql` continues to describe
implemented migrations only.

## Current behavior

`app/demo_auth.py` currently checks shared HTTP Basic credentials on every request,
including assets and API routes. It has no application login, session, or logout.
`app/dependencies.py` supplies one shared database pool, and repositories address
records using integer IDs and UUID retry keys without a workspace boundary.

`db/seed.py` explicitly creates the fictional Dr. Kekoa Ejemplo with a five-item
Dentist checklist and sample statuses. Repeating that seed preserves saved changes.
That development seed is not a logout reset and must not be run against existing
records to reconstruct a demo baseline.

The simulated Manager/Non-manager switch is independent of login. Fresh dashboard
loads default to Manager; APIs retain their `proposer` fallback. Audit history and
comments remain immutable during the lifetime of their owning provider. Existing
provider deletion cascades demonstrate the distinction between deleting an owner
and altering individual retained history entries.

## Goals and boundaries

- Preserve the current demo credentials without copying them into database rows,
  JavaScript, logs, build arguments, URLs, or this document.
- Start each login with the same known synthetic provider/checklist fixture.
- Clearly identify demo mode and its logout deletion behavior throughout the session.
- Privately provision one permanent account, attach the existing saved application
  records to its persistent workspace, and retain its data after logout or expiry.
- Preserve changes across refreshes, navigation, and application restarts while
  that session remains valid.
- Support provider creation, archive/restore, update analysis and independent
  review, direct checklist edits, requirement comments, custom status choices,
  and temporary Ask AI answers inside the session's workspace.
- Delete sample copies, added providers, associated evidence/history, and other
  workspace-owned additions on logout. Editing a sample provider is temporary too.
- Prevent access through guessed IDs, retained retry keys, stale tabs, or late
  model responses after logout.
- Preserve existing application records and the shared approved licensing corpus.

Continue using synthetic provider records and administrative updates only. Do not
add real employee records, uploads, email ingestion, reminders, assignment tracking,
saved questions, model routing, permanent-delete UI, or account-administration UI.
Only private owner-account creation and password-reset commands are included.

Demo visitors must not edit or publish shared licensing sources. Approved licensing
material stays available to Ask AI and its exact citation/source viewers. Do not
expose unpublished drafts or source-management mutation controls to demo sessions.
The permanent owner retains the existing Manager source-management workflow;
corpus mutations require both owner capability and simulated Manager role. Merely
switching a demo session to Manager never grants source-management capability.
Production ingestion/publication still requires its existing explicit authorization.

## Approaches

1. **Session workspaces in the existing database — selected.** Store explicit
   ownership and enforce it on all repository reads and writes. This uses the
   existing pool, migration tooling, and PostgreSQL transactions and can later
   support the permanent owner's durable workspace. It requires
   a complete audit of ID lookups, retry lookups, and shared mutable catalogs.
2. **A separate database for every session.** This isolates whole datasets but adds
   provisioning, migrations, connection pools, licensing-corpus distribution, and
   cleanup infrastructure per visitor. The operational cost is disproportionate
   for this prototype.

Do not substitute one global demo dataset with a reset operation: one visitor's
logout would erase another visitor's work.

For the permanent account, the user selected **private username/password
provisioning with the same login form as the demo**. Google sign-in was considered;
it delegates credentials but adds external provider configuration and a separate
sign-in interaction. The selected approach keeps the requested shared form and
requires secure password hashing and private account recovery. Public sign-up and
invitations are unnecessary for the single-owner scope.

## Permanent account provisioning and recovery

Provide an explicit private operator CLI to create the one permanent owner account.
It prompts for a username and reads the password twice with hidden terminal input.
Do not accept plaintext passwords through command-line arguments, shell history,
HTTP account-creation endpoints, committed configuration, or chat. Require a real
terminal for interactive provisioning so hidden-input fallback cannot echo secrets.
The operator runs it deliberately with the configured application database; neither
application startup nor migrations create credentials or a default password.
Actual account creation in Neon is a separately authorized rollout action.

The username is an ASCII identifier of 3–64 characters from letters, digits, dot,
underscore, and hyphen. Store and compare its lowercase form; surrounding whitespace
is trimmed. Reserve `demo` case-insensitively so an owner account cannot collide
with the existing exact demo username. Owner passwords are matched exactly without
trimming, normalization, or truncation. Proposed owner-password bounds are 15–128
Unicode characters, allowing spaces and paste/password-manager use. These bounds
do not change or restrict the existing exact `DEMO_PASSWORD` value.

Use `pwdlib` with its maintained Argon2id implementation for owner password hashing
and verification, following the [FastAPI password-hashing guidance](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/).
Store only the salted encoded hash in PostgreSQL; never store or display a plaintext
owner password. Do hashing/verification outside database transactions and off the
async event loop. Bound request input and concurrent hashing work. Unknown owner
usernames still perform a dummy verification, and unknown-account/wrong-password
responses have the same generic error. Revalidate the credential version before
issuing a session to prevent login racing a password reset. Do not copy the tutorial's
JWT transport: this design retains revocable opaque server-owned cookie sessions.

Account creation locks a singleton provisioning identity, binds the new account to
the preserved permanent workspace, and commits atomically. Enforce the one-owner
limit and unique normalized username in PostgreSQL; repeated creation must fail
without changing credentials, records, or ownership. Do not automatically claim
existing data based on the first web visitor or create any additional permanent
accounts through this CLI. No owner rename, invitation, or deletion command is
included in this slice.

Provide a separate private owner-password-reset command with the same hidden-input
and password-validation rules. It atomically changes the hash/credential version
and revokes all owner sessions without deleting saved data. It does not reveal the
old password or send email. Existing frozen browser drafts cannot replay under a
new session without the usual explicit retry and session-bound context validation.
Document these commands and their live-database authorization boundary in README.
Do not ask the user to send their chosen password in chat.

## Login and session behavior

Replace browser HTTP Basic challenges with an application login page containing
username, password, and Log in. Submit credentials over HTTPS to a same-origin POST
endpoint using Pydantic validation. The server distinguishes the exact shared demo
credentials from the privately provisioned owner's normalized username and password;
there is no user-selectable account-type or workspace field. Preserve constant-time
comparisons for the demo credentials and use the password library for the owner.
Use generic failures. Add bounded login throttling that
works across instances without storing attempted passwords; choose its implementation
and limits during planning. Successful demo login creates its session and initialized
workspace atomically before issuing a cookie. Successful owner login creates a new
session for the owner's existing permanent workspace, without seeding or resetting
records. Failed login/initialization issues no usable session and leaves no partial
workspace. The owner may have independent sessions on multiple browsers/devices;
logging out of one does not log out the others.

Use a cryptographically random opaque session token with at least 256 bits of
entropy. Store only its digest in PostgreSQL, not a recoverable bearer token. The
cookie is HttpOnly, Secure in deployed environments, SameSite=Lax, and Path=/, with
no Domain. Use a host-only cookie name appropriate for production HTTPS. Explicit
development on loopback may use an insecure development cookie; other environments
cannot opt into that behavior. Do not store credentials or session tokens in browser
storage. Return `Cache-Control: no-store` on login, session, dashboard, and private
API responses; static public assets contain no private data.

Protect every state-changing endpoint against cross-site requests, including login
and logout. Require an exact trusted same-origin Origin, an appropriate JSON content
type, and a custom request header; reject missing/untrusted origins in the browser
API contract. Derive the expected origin from explicit trusted deployment settings,
not untrusted forwarding headers. If another client contract is needed, design it
explicitly rather than retaining a Basic-auth bypass. Read-only routes do not create
sessions or mutate data.

The only public surfaces are login and its minimal assets, the login POST, and exact
GET/HEAD `/healthz`. Unknown paths and API/docs/static application routes remain
protected as appropriate; no source or provider content becomes public. Preserve
the development-only API-docs policy and the exact health exception. A missing or
blank demo password disables demo login with a generic unavailable response and
never bypasses authentication; a configured owner login remains available. An
unprovisioned owner account cannot log in. Preserve the
explicit development-only `DEMO_AUTH_DISABLED=true` escape hatch for existing local
tools and isolated tests; it selects an explicitly configured legacy development
workspace and is unavailable in production or unknown environments.

An authenticated session-info read provides a public workspace and session identity,
the account type, expiry, and permitted capabilities, never password hashes or token
digests. Session identity is a nonsecret UI/recovery marker distinct from the bearer
token. The workspace identity is a
browser-context marker, not authority supplied by clients in later API calls.
All authority comes from the server-validated cookie.

Treat the nonsecret session identity as a required stale-view check, never as
authentication. Each authenticated data API request includes the identity captured
when its originating view was loaded. Compare it against the session resolved from
the cookie on every transaction; missing or mismatched context must fail before
reading private records or writing, including provider creation, global choices,
source operations, Ask AI, recovery, and logout. A server-authored session-context
header name and consistent context-changed error are implementation choices.
Static assets, page navigation, and the session-info bootstrap have no private
record reads and do not require this API header.

The login form also captures its prior session context, or an explicit anonymous
marker when no active session exists. Login validates that expected prior context
against the cookie before replacing anything. A stale login/logout from another
tab must not replace or terminate a newly established session. Do not silently
fetch and adopt a new session identity immediately before submitting an old draft.
Session-info/focus notifications detecting a changed identity clear old views and
drafts before loading the new workspace. This also protects against two owner
sessions using the same workspace at different times: workspace identity alone
is insufficient. The cookie remains the sole authentication authority.

Tabs sharing the same browser cookie jar share a session. Independent browsers,
private windows with separate cookie jars, and separate devices get independent
workspaces. Reload does not reset a session. A new successful explicit login in an
already authenticated browser atomically replaces its prior session. If the old
session is a demo, delete its old workspace; if it is the owner, revoke only that
session and keep the permanent workspace/data. Failed login attempts leave the
existing session/workspace intact. Make replacement explicit in the login UI;
never infer which data to delete from the destination account type.

## Demo-mode banner

Display a persistent, non-dismissible banner near the top of the authenticated
demo dashboard, above the workflow controls, with this exact text:

> You are in demo mode. Logging out will remove any changes made during this session.

Keep the banner visible in both simulated Manager and Non-manager modes, including
when no provider is selected and after refresh. Demo mode describes the temporary
session; it is separate from the simulated role and its existing Manager badge.
Derive visibility from the authenticated session's demo capability, never from the
role selector or a browser-supplied mode value. The permanent owner account must not
display this banner. Use readable, accessible text and responsive styling that
wraps on phones without obscuring controls. Do not use a modal, transient toast,
or repeated alert announcements for this ongoing notice.

## Sample baseline

Extract or reuse a pure reviewed fixture definition for Dr. Kekoa Ejemplo, its
existing Dentist template, assigned five requirements, and established sample
statuses. Seed fresh provider/checklist rows from that definition during login.
Use its reviewed dates rather than inventing new date policies or mutating the
original development seed. The baseline initially includes one provider; adding
new provider types or additional fixtures requires their requirements to be settled.

Do not clone the mutable legacy provider or another session's data. Do not copy
legacy updates, comments, review decisions, custom choices, or retry receipts into
a fresh demo. Use workspace-scoped creation identities so repeated initialization
is atomic and cannot create duplicate sample providers. Shared reviewed type and
template data are provisioned explicitly; login verifies their identity and fails
cleanly if absent/incompatible, rather than silently upgrading an assigned template.
Never fetch or publish sources, generate embeddings, or call a model during login.

## Ownership and target database changes

Introduce `workspaces`, `owner_accounts`, and `auth_sessions` with database-generated
integer IDs. Workspace kind is explicitly `demo` or `permanent`; cleanup must never
derive retention from a username. Migrations create/backfill the one permanent
workspace for existing records, without creating credentials. `owner_accounts`
holds the one normalized username, encoded password hash, credential version,
creation time, and an immutable reference to that permanent workspace.

Each session holds a unique token digest, nonsecret browser-context identity,
creation time, expiry, and exactly one workspace reference. Demo sessions have no
owner-account reference and exactly one session owns each demo workspace. Owner
sessions reference the owner account and its same permanent workspace, with
multiple simultaneous sessions allowed. Enforce these ownership/kind relationships
in PostgreSQL. No staff membership, account-defined Manager/Non-manager mapping, or
general multi-account administration is introduced. The simulated role switch
continues to govern prototype workflow behavior within authenticated capabilities.

Add required workspace ownership to `providers`. Existing providers are backfilled
to the preserved permanent workspace, never reassigned to a new demo session. Provider
children continue to inherit ownership through their existing provider/requirement
foreign keys. Make root retry uniqueness workspace-scoped wherever the operation
belongs to a workspace, including provider creation, updates, checklist edits,
comments, and custom status choices. A copied UUID from another workspace cannot
retrieve its receipt or cause a distinguishable cross-workspace conflict. Review
decisions are scoped through their suggestion/update/provider chain.

Add explicit workspace ownership to `status_choices`, including `scope='global'`
choices: in a demo, “all lists” means all lists in that workspace. Require matching
workspace ownership for requirement-scoped choices and their provider; scope global
label uniqueness by workspace. Existing choices belong to the permanent workspace and
do not appear in new demos. Preserve captured vocabulary identities and current
completion classifications.

Keep reviewed provider types, checklist templates, and standard requirement
definitions shared and read-only to demo requests. Provider-only requirement names
created during Add provider must belong to the creating workspace, including their
definition rows. Permit reuse of a matching shared reviewed definition without
changing it; do not reuse another workspace's private definition. Scope private
normalized-name uniqueness to its workspace and preserve shared-name uniqueness.
Enforce that assigned requirements reference either shared reviewed definitions or
definitions belonging to their provider's workspace. No private definition may
enter shared template membership or licensing bindings. Workspace deletion removes
private definitions only after their owned checklist/evidence dependents are gone;
shared definitions remain.

Use relational constraints for ownership consistency, including composite keys or
constraint triggers when optional shared ownership needs them. Immutable owner
fields cannot be reassigned by an update. Preserve immutable history behavior;
permit deletion only through deletion of its workspace/provider owner. Adapt the
global status-choice immutability guard for workspace-owner deletion without
allowing ordinary choice updates/deletes. Never disable triggers for cleanup.

All changes use forward dbmate SQL migrations. Backfill/constraints/index changes
must be tested on existing synthetic data as well as an empty migrated database.
Do not alter legacy QA retention or remove legacy rows during this feature.

## Server enforcement and concurrent work

Resolve the validated session to an immutable request-scoped workspace context.
Pass that context explicitly into repository operations and the shared provider
query; do not store a current workspace on a global pool or use an unscoped fallback
for authenticated requests. Keep the current separation between routes, Pydantic
contracts, plain Python workflow rules, and repositories. Database transaction
setup must occur before business SQL without breaking repeatable-read snapshots.

Every root read, write, lock, list, history lookup, operation receipt, update ID,
suggestion decision, dashboard capture, Ask AI progress capture, and freshness
check must include ownership. Child operations establish ownership through their
parent in the same transaction. Foreign-workspace IDs and receipt keys return the
same generic not-found result as missing resources. Listing never exposes foreign
providers, custom vocabulary, private definitions, unpublished sources, or history.
The simulated role header still controls prototype workflow permissions within
the authenticated workspace; it never grants cross-workspace or corpus authority.
Source-management endpoints require authenticated owner capability in addition to
their existing Manager checks. Published source/citation reads remain available to
demo Ask AI; owner-only draft catalogs and receipts cannot leak through those reads.

Use a consistent transaction lock order: owner-account validity when applicable,
workspace/session validity, retry identity, provider, then child records. Owner
transactions take a shared account lock; password reset takes its exclusive lock
before revoking sessions. Ordinary database operations acquire a shared
transaction-scoped lock for the workspace and verify the session still exists and
is unexpired. Logout, replacement, and expiry cleanup acquire its exclusive lock
before deleting sessions or demo data. Owner logout revokes only that session;
workspace locking must not revoke or erase other owner sessions. Recheck validity
and the captured session context for each transaction, including model-result
finalization and saved-history reads. A request checked only at its start is unsafe.

Release all database connections and transaction locks before model/embedding calls.
After a model returns, reacquire the workspace lock and validate the live session
before any result write or freshness read. If logout won, discard the result and
return an expired-session response. Existing committed demo writes finish before
logout deletes them; no write may recreate deleted providers or session state
afterwards. Committed owner changes remain saved; logout/reset prevents late work
from a revoked owner session from writing further results.
An already running outbound model call may finish, but cannot repopulate the
workspace. The initiating browser aborts requests and ignores late UI responses.
Preserve the bounded, temporary Ask AI streaming contract and disconnect cancellation.

The builder must audit all route/repository entry points, not just `/providers`.
Do not depend on frontend filtering, unpredictable IDs, client-supplied workspace
headers, or connection-pool session state to enforce isolation.

## Logout, expiry, and browser cleanup

Provide a visible Log out action for both account types. The demo banner makes
temporary deletion explicit; owner logout has no demo-deletion warning. Do not
block logout on frozen retry drafts or pending model responses. Demo logout is an
explicit discard of its temporary workspace; owner logout ends that session and
clears local private state while preserving saved records. Stop new interactions,
abort browser requests, and POST logout with the required cross-site protection.

In one transaction, verify the session and account when applicable, then take its
exclusive workspace lock. For demo, delete its providers and all provider-owned
records, workspace choices, private definitions, session, and workspace. For owner,
delete only the current session. Respect FK/deletion ordering and immutable history
guards; never delete an owner account/workspace from logout or cleanup. Clear the
cookie and return success only after commit. Repeated
logout is safe and cannot recreate a session. On an uncertain network result,
clear visible private data immediately, reconcile read-only using session-info,
and allow an explicit logout retry. Do not report deletion confirmed when only the
local cookie/browser state was cleared. Database failure leaves the server session
available for a retry rather than falsely claiming successful cleanup.

Proposed implementation choice: both account types have an eight-hour absolute
session lifetime. Closing a tab/browser is not a reliable logout signal; explain
that demo data persists until explicit logout or expiry and owner saved data
persists across both. Enforce expiration on every request/transaction
using the database clock. A small application-lifecycle cleanup task runs at startup
and every five minutes, deletes expired demo workspaces and expired owner sessions
in bounded batches, and uses database locking so multiple instances are safe.
It makes no model calls.
An explicit operator cleanup CLI uses the same service for scaled-to-zero periods.
Expiry immediately denies access even when physical deletion awaits an instance
or cleanup invocation. Keep cleanup retryable after crashes and log counts/error
categories only. Never delete permanent providers, history, private definitions,
choices, or accounts through expiry cleanup.

Clear only this application's retained provider/checklist/comment/review/status-
choice/source recovery data and in-memory provider/question state on logout,
expiration, or workspace change. Inventory all existing storage keys rather than
calling blanket `localStorage.clear()`/`sessionStorage.clear()`. Bind retained
recovery drafts to the authenticated workspace and session; discard older unbound
formats at this authentication boundary so they cannot recover/replay across sessions. Existing
recovery remains read-only until the user explicitly retries a frozen submission.
Keep credentials, session tokens, and question content out of browser storage.

Use a same-origin cross-tab notification and recheck session on focus/resume so
other tabs clear stale content after logout/replacement. On reload, authentication
failure, and browser back/forward cache restoration, verify the current session
before displaying or enabling private state; never render a cached prior workspace
as the new session's data. Absent/expired API sessions return a consistent 401;
dashboard navigation goes to login. Demo re-login initializes a fresh workspace;
owner re-login returns to the same permanent saved records without automatic replay.

## Proposed builder choices for document review

These choices are proposals made during design, not additional user requirements:

- Use one existing reviewed synthetic Dentist fixture, not a clone of current data.
- Share a session between normal tabs in one browser.
- Restrict demos to reading published licensing sources and asking questions.
- Use an eight-hour absolute expiry and five-minute bounded cleanup while running.
- Backfill existing application data into the permanent owner's workspace, with
  no demo login path to those records.
- Use maintained Argon2id password hashing and private hidden-input provisioning/
  reset commands for the single owner; retain the existing exact demo credentials.
- Retain the current source-management workflow for the owner in simulated Manager
  mode and keep it read-only for demo sessions.
- Require a server-checked expected session identity on authenticated data requests
  and login/logout transitions so stale tabs cannot create permanent owner records
  after another tab replaces a demo session.

The implementation plan should choose small modules for session models, session
rules/service/repository, owner account provisioning/recovery, authentication
routes/middleware, cleanup, baseline
initialization, and frontend session handling; update the AGENTS.md layout for new
responsibilities. It must also specify the trusted-origin setting, login-throttle
mechanism/limits, exact cookie name, lock key namespace, and migration constraint
details. Those are builder decisions within the behavior above.

## Verification and release

Use TestModel with real requests disabled and the isolated disposable PostgreSQL
database in every automated layer. Required unit, integration, and real-browser
coverage includes:

- Existing credential/configuration failure cases; cookie/CSRF/origin boundaries;
  unauthenticated APIs/assets/docs, exact health exception, and production fail-closed
  behavior. No credentials or bearer tokens in output/logs/frontend/storage.
- Private owner provisioning is atomic and permits exactly one account; reserved
  usernames, password bounds, safe hidden input, hash-only storage, repeated create,
  and reset/session-revocation races are tested without real credentials. No public
  account-creation/reset endpoint exists.
- Owner login uses the same form, shows no demo banner, and loads the existing
  records. Owner logout, expiry, password reset, and demo/owner account switching
  preserve permanent data. Multiple owner browser sessions share saved records;
  ordinary logout affects only its initiating session.
- Two independent browser contexts using the same demo credentials get the same
  baseline but distinct records. Each can create/edit/review/comment/archive and
  create status choices independently; reload retains its own changes.
- The exact demo-mode banner remains visible across role changes, provider
  selection, empty-provider views, and reload, and wraps legibly on mobile. It is
  independent of the Manager badge and absent from non-demo views.
- Foreign IDs and copied retry keys cannot read/alter records through any route,
  including recovery, history, analysis, progress capture, freshness, and streaming.
  Scoped “all lists” choices and provider-only definitions do not leak.
- Logout removes all temporary rows, clears app-owned recovery data, and restores
  the baseline after re-login, without changing another session, shared catalogs,
  published sources, or legacy providers/history. Demo source writes are denied.
- Logout/re-login in one tab invalidates other tabs; stale responses, cached pages,
  and old frozen drafts do not restore data. Network loss around commit supports
  safe read-only reconciliation and explicit retries.
- Deliberately submit a stale Add provider/global-choice/source request after
  demo-to-owner switching and same-owner re-login: the server rejects its old
  session context even when the browser automatically sends the new valid cookie.
  Stale login/logout requests cannot replace or revoke the new session, and stale
  reads cannot display the new workspace under an old view.
- Logout/expiry races against provider creation, manual edits, comments, reviews,
  custom choices, model finalization, and blocked Ask AI streams leave no orphan or
  recreated state. No DB lock/connection is held during outbound model calls.
- Expiry, cleanup batching, concurrent instances, crash retries, application restart,
  login atomicity, existing-schema migration, and deletion guards.
- Existing proposal acceptance criteria, date policy, role guards, retained evidence,
  and all prior suites continue to pass.

Run Ruff, mypy, and the complete pytest suite; CI runs the same required layers.
Follow the repository PR requirements, including citing `docs/proposal.md`, naming
the database-design target section, and maintaining a code-verified change diagram.
Never merge automatically. Neon migrations, live data cleanup/backfill, credentials
or hosting configuration changes, and deployment require separate release
authorization; a local migration/test or an approved design does not apply them.
