# Dedicated PostgreSQL application role

## Purpose and current state

Separate the running application's database access from database administration
to meet the final project's dedicated, least-privilege application-role
requirement. A read-only inspection of the Neon database selected by local
`DATABASE_URL` found only the default owner and Neon-managed login roles. The
configured login, `neondb_owner`, owns the public tables and has administrative
membership. Cloud Run's actual database username has not been inspected.

## Approach

Use one SQL-created login, `onboard_hq_app`, with an explicit, version-controlled
permission list for existing runtime operations. A blanket grant on all current and future tables is
simpler but includes migration metadata and legacy question-storage tables that
the running app does not need. Continuing with the owner login does not provide
the required separation.

This is a small operational change. It does not change provider data, application
behavior, workspace authorization, or the application schema.

## Permission boundaries

- Allow connection to `neondb` and usage of the `public` schema.
- Give the role no object ownership, administrative memberships, superuser,
  database/role creation, replication, or row-security bypass privileges.
- Enumerate the table operations required by sign-in/session handling, demo
  admission/cleanup, provider creation and lifecycle, checklist edits, submitted
  updates and reviews, comments, custom statuses, and licensing-source management
  and retrieval. Restrict append-only tables to the operations their callers
  require. Foreign-key cascades and trigger behavior must be verified locally.
- Keep shared type/template catalogs read-only except for the minimum protected
  column privileges needed by existing row-locking queries. Do not remove those
  locks or grant identity changes. Ingestion/reindex remains an administrative
  CLI operation with a separately selected owner connection.
- Grant sequence usage only where generated IDs are needed. Do not grant sequence
  reset, table truncation, trigger creation, schema creation, or grant options.
- Give no access to migration metadata or the legacy question-owned storage
  tables that the current temporary Ask AI endpoint no longer uses.
- Do not automatically grant access to future objects. Future migrations must
  explicitly update the permission list when runtime needs change.
- Check effective access, including inherited memberships, `PUBLIC` grants,
  column privileges, callable functions, and ownership. If existing shared
  defaults permit unwanted access, stop for review before changing privileges
  that affect other users. Do not adopt or alter an existing privileged login.

## Implementation and verification

Prepare reviewed setup SQL, read-only verification queries, and a rollout/runback
guide. Keep environment-specific passwords out of SQL files, command arguments,
logs, screenshots, and git; use hidden terminal password entry. Keep runtime
grants separate from application schema migrations and do not provision accounts
at application startup.

Test the grants on disposable local PostgreSQL using synthetic fixtures and
`TestModel`, with real model/network requests disabled. Verify representative
runtime reads/writes and locking paths under the restricted login, including
demo lifecycle and licensing review/retrieval. Verify that administrative DDL,
truncation, catalog changes, migration metadata, and legacy question storage are
denied. Run Ruff, mypy, and the required automated checks. Record the database
access decision in `docs/database-design.md`.

## Production rollout and evidence

After local verification, present the exact Neon statements, target branch and
database, Secret Manager changes, Cloud Run service/revision changes, cleanup-job
impact, smoke checks, and rollback for separate concrete approval. No live role,
grant, secret, IAM, or revision change is authorized by this design alone.

Provision the login and verify its effective privileges before switching callers.
Use a distinct Secret Manager secret containing the app-role connection string
and a pinned numeric secret version. Point Cloud Run's `DATABASE_URL` at it and
check whether the cleanup job also needs the app credential. Remove any owner
connection-string binding from the running app; retain administration credentials
for explicitly invoked migration/provisioning commands. Review runtime access to
the owner secret as part of the concrete rollout.

Confirm successful sign-in, a synthetic saved update and approval, persistence
after reload, demo logout/cleanup, and read-only Ask AI behavior. Retain the prior
revision and secret-version references for rollback; do not delete or reset the
owner role. Capture credential-free role and effective-permission results in
`docs/postgres-role.png` and link them from the README. Distinguish verified Neon
permissions from verified deployment use of the role.
