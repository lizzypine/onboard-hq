# Shared persistent administrator for project demonstrations

## Intent and status

The bounded account schema and private provisioning are implemented in migration
`20261215000100` and the application. This document does not establish that Neon
has been migrated, credentials provisioned, or a revision deployed.

Add the fixed username `demo-persistent-storage` as a second permanent account
with the same application capabilities as the existing `lizzypine` account.
The user selected sharing the existing permanent workspace: providers, checklists,
updates, reviews, comments and status choices saved by either account are visible
to both. Do not copy, reset, reseed or move that workspace or its history.

## Approaches

- **Shared permanent workspace — selected by the user.** Separate credentials and
  sessions access the same saved records. This matches the requested shared data
  and retains the existing one-permanent-workspace boundary.
- **Separate permanent workspace — not selected.** It would isolate demonstration
  changes, but the user explicitly chose the existing `lizzypine` workspace.

This is a bounded exception for one named additional account, not general account
registration or arbitrary permanent-user provisioning. Keep the existing public
`demo` account and its temporary workspace behavior.

## Accounts and capabilities

Both permanent accounts use the existing username/password form, Argon2id password
verification, opaque eight-hour sessions, same-origin checks and captured browser
session context. Each has its own password hash, credential version and sessions.
The new username is a permanent login; it must not enter the exact-`demo` login,
Turnstile, demo admission, storage-quota or AI-quota paths.

Both accounts have owner capability. In simulated Manager mode, each can create
and archive/restore fictional providers, save checklist changes, review suggestions,
add status choices and manage shared licensing sources under the existing rules.
The simulated Non-manager mode and API role fallback continue to apply. No
unconditional bypass of review, version checks, source review or publication rules
is introduced. Existing history records retain their current simulated-role
attribution; this change does not add authenticated author tracking.

Logout or expiry removes only the affected session; the permanent workspace and
saved data remain. Password reset revokes only the selected account's sessions,
including in-flight work governed by existing revocation checks. It must not
revoke the other account's sessions or delete shared records. Signing out of a
temporary demo still deletes only that temporary demo's data.

## Proposed database and provisioning change

Use a forward dbmate migration. Replace the account table's singleton constraint
with an immutable `account_kind` having exactly two unique allowed values:
`primary` and `persistent_demo_admin`. Existing accounts retain their identity,
hash, credential version and workspace and receive `primary`. The named username
`demo-persistent-storage` is allowed only for `persistent_demo_admin`, and that
kind requires that exact username. Keep one permanent workspace and all existing
session/account/workspace foreign keys. Stop for reconciliation if existing data
conflicts with these identities; never silently rename or reset an account.

Keep `create-owner` limited to the primary account. Add one private
`create-persistent-admin` CLI operation with the fixed new username, requiring an
existing primary account and binding to its existing workspace. Serialize both
creation operations with the existing provisioning lock. Reject duplicate
creation without changing credentials or data. Continue using `reset-password`
with an explicit username for recovery of either permanent account.

Read the new password twice through the existing real-terminal hidden-input
boundary. Do not accept passwords in arguments, chat, logs or committed files.
Neither migrations nor startup create an account or password. Update account
descriptions and README access/persistence instructions when implementation lands.

The down migration must refuse while the second account exists, rather than
deleting it to restore the singleton constraint. Preserve immutable account-kind
and workspace identities while allowing normal password/version updates.

This proposed target is recorded in **Demo sessions and permanent owner account**
in `docs/database-design.md`. The generated `db/schema.sql` describes the bounded
two-account schema. Keep `docs/proposal.md` unchanged.

## Verification and rollout

Use TestModel with real requests disabled and disposable local PostgreSQL. Cover
the bounded schema, preservation of existing IDs/data, private-terminal creation,
duplicate/concurrent provisioning, both logins and Manager capabilities, public
demo isolation, shared edits across accounts and logout/relogin, account-specific
reset/revocation during AI work, stale browser submissions when switching between
accounts sharing one workspace, and guarded downgrade. Verify that shared
checklist edits still use the existing atomic history and version checks.

Run Ruff, mypy and the complete pytest suite, including browser tests, plus PR CI.
No automated test may use Neon or a real model. Update AGENTS.md to describe only
this bounded permanent-account exception when its implementation is added.

Applying the migration to Neon and provisioning the actual account require a
separate concrete rollout review: inspect the current account/schema and service
revision, verify a backup, apply the reviewed migration, deploy the reviewed image,
and provision privately. Verify both accounts preserve the same synthetic records
after logout/relogin and that public demo resets remain isolated. No existing
credential or source publication is changed by provisioning this account.
