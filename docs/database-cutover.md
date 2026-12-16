# Normalized database cutover

This runbook releases the twelve-table integer-ID schema and its matching app
as one unit. It is an operator procedure, not an automatic startup task. A merged
PR does not apply it to Neon. Obtain explicit authorization for the intended live
database before the maintenance window.

Manager Archive/Restore controls are available after the matching application
release and need no new migration. Permanent Delete controls and managed sign-in
remain follow-ups. Archived state is view-only. Use synthetic records only.

## Before the window

1. Review `20261115000100_normalize_checklists.sql` line by line against all eleven
   checks in `docs/database-design.md`. Require green Ruff, mypy, unit, PostgreSQL,
   and browser checks and the whole-branch review. Do not edit the three applied
   migrations.
2. Pin both application revisions. The tested UUID baseline is
   `3f498780ab4703ec04363a6c0eafaac2db4c8430`; pin the reviewed implementation
   release when it is merged. Keep the old app available for recovery.
3. Rehearse the exact release against an isolated copy and a separate empty
   recovery database. The automated rehearsal in
   `tests/e2e/test_database_upgrade.py` uses disposable loopback PostgreSQL 18,
   the pinned old app, TestModel, and an actual lost browser-save response. It
   never uses the configured Neon database.
4. Choose private durable storage for the final backup, outside Git. Verify
   PostgreSQL 18 `pg_dump` and `pg_restore` are on PATH. Keep credentials in `.env`;
   never pass a connection URI as a tool argument or print the environment.
5. Verify the intended Neon project, direct endpoint, and database in its console.
   `.env` must point `DATABASE_URL_UNPOOLED` to that direct connection and
   `DATABASE_URL` to its matching app connection. Keep
   `DBMATE_NO_DUMP_SCHEMA=true`. Do not display either URL in logs or screenshots.

## Freeze writes, then take the final backup

Stop user traffic and every old app worker. Drain/resolve in-flight requests and
confirm no old process can finish another write. Keep writes stopped until the
new app passes read-only validation. An earlier rehearsal backup does not include
writes made since it was taken and is insufficient for rollback.

Record expected provider/checklist/history counts and selected retry keys,
statuses, dates, deadlines, counters, and captured context using read-only checks.
Preserve browser tabs/session storage, including unconfirmed saves; do not clear
browser storage as part of the upgrade.

Set `CUTOVER_BACKUP` to a new protected durable filename and `CUTOVER_ACTION` to
`backup`. The following block passes connection settings only in the child
environment, writes no credential file, and refuses to overwrite a backup.
`CUTOVER_*` variables are operator inputs, not application settings.

```sh
umask 077
CUTOVER_ACTION=backup CUTOVER_BACKUP=/your/private/durable/final.dump \
uv run --env-file .env python - <<'PY'
import os
import subprocess
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict

try:
    action = os.environ['CUTOVER_ACTION']
    archive = Path(os.environ['CUTOVER_BACKUP'])
    uri = os.environ['DATABASE_URL_UNPOOLED']
    options = conninfo_to_dict(uri)
    if action not in {'backup', 'restore'}:
        raise ValueError
    child = {'PATH': os.environ['PATH'], 'PGPASSFILE': '/dev/null',
             'PGSERVICEFILE': '/dev/null', 'PGCONNECT_TIMEOUT': '10'}
    for option, variable in [('host','PGHOST'), ('port','PGPORT'),
                             ('dbname','PGDATABASE'), ('user','PGUSER'),
                             ('password','PGPASSWORD'), ('sslmode','PGSSLMODE'),
                             ('channel_binding','PGCHANNELBINDING'),
                             ('sslrootcert','PGSSLROOTCERT')]:
        if option in options:
            child[variable] = options[option]
    if action == 'backup':
        if archive.exists():
            raise ValueError
        args = ['pg_dump','--format=custom','--no-owner','--no-acl',
                '--file',str(archive)]
    else:
        # Only a separately chosen EMPTY recovery database may receive a restore.
        with psycopg.connect(uri) as conn:
            if conn.execute("SELECT count(*) FROM pg_tables WHERE schemaname='public'").fetchone()[0]:
                raise ValueError
        args = ['pg_restore','--exit-on-error','--no-owner','--no-acl',
                '--dbname',options['dbname'],str(archive)]
    result = subprocess.run(args,env=child,capture_output=True,check=False)
    if result.returncode:
        raise ValueError
    print('Backup/restore command completed; verify the resulting records.')
except Exception:
    raise SystemExit('Backup/restore failed. Check the chosen target and tools without printing credentials.') from None
PY
```

Verify the **final** backup by restoring it to the separate empty recovery database
and comparing the recorded evidence, including the last committed write. For the
restore, first select that recovery database in `.env`, then use the same block
with `CUTOVER_ACTION=restore` and the existing archive path. Run the pinned old app
against the recovery database and verify its original UUID-linked records through
read-only requests. Stop that app after verification. Re-select and independently
verify the live target in `.env` before migrating; keep live writes stopped.

## Apply and validate

Only after the final backup is recoverable, apply the reviewed migration explicitly:

```sh
npx dbmate --no-dump-schema -e DATABASE_URL_UNPOOLED migrate
npx dbmate --no-dump-schema -e DATABASE_URL_UNPOOLED status --exit-code
```

Require four applied migrations and `Pending: 0`. A preflight failure leaves the
old schema and migration state unchanged: resolve the reported data conflict and
rehearse again; do not remove checks or discard history to force conversion.

Start only the matching new app revision, still behind the write freeze. Compare
all recorded counts and values. Verify twelve application tables, ten integer
identity primary keys, two composite junction keys, fourteen explicit foreign
keys, preserved creation/analysis/manual retry UUIDs, and the new snapshot/warning
rows. Check the full selected checklist and original evidence through read-only
HTTP requests. Do not seed an existing database to repair mismatches.

Reload browser assets onto the new release. Legacy save recovery makes only GET
requests: a matching committed operation opens its current saved view; an
unresolved or conflicting draft stays visible until explicit dismissal. Confirm
archived providers remain view-only. Reopen user writes only after validation.

For a deliberately empty development database, the explicit seed is
`uv run --env-file .env python -m db.seed`; it loads five synthetic checklist rows.
It never runs at startup. Generate `db/schema.sql` only from passwordless disposable
local PostgreSQL, not from the credentialed application connection.

## Recovery

The new SQL `down` intentionally refuses the UUID-to-integer conversion and leaves
target data intact. The target does not retain every former UUID; a fabricated
SQL downgrade would break record identity/history.

If validation fails **before new writes are admitted**, keep traffic stopped,
restore the verified final backup into a separate empty recovery database, and
run the pinned old app against that verified database. Switch connections only
after its read-only UUID/history checks pass. Never restore over populated target
tables or mix old and new workers.

After new writes begin, an older backup cannot preserve those later changes.
Stop traffic, preserve the new state, and use a reviewed forward fix or explicit
reconciliation. Do not automatically restore the older backup and lose new work.

## Demo and owner login cutover

Release `20261212000100_auth_workspaces.sql` with the fully scoped cookie-login
application as one unit. An old Basic-auth worker must never run against the new
schema, and a partly scoped application is not a supported intermediate release.
The procedure above still governs the write freeze, private final backup, verified
restore to a separate empty database, explicit Neon authorization and recovery.

Before the window, rehearse the auth-specific sequence on disposable PostgreSQL:

```sh
bash scripts/test.sh uv run pytest tests/test_auth_upgrade.py tests/test_owner_cli.py tests/e2e/test_owner_account.py tests/e2e/test_session_recovery.py
```

The upgrade rehearsal runs actual pinned pre-workspace code, backs up synthetic
existing records, restores into a separate empty database, migrates, compares every
pre-existing relation/value, privately provisions a synthetic owner through a real
hidden terminal, deletes a demo and checks `Pending: 0`. The down migration must
refuse once an owner or demo exists. The browser checks exercise the shared form,
owner retention, independent demos, stale writes and recovery boundaries. These
commands never use the configured Neon application database or real model calls.

For the separately authorized live release:

1. Stop all workers and traffic, retain a final verified private backup and record
   provider/checklist/history IDs, retry keys and values. Do not seed or clear
   existing data. Preserve `.env` secrets privately.
2. Explicitly migrate using the reviewed direct target and existing dbmate commands
   above. Expect eleven applied migrations and `Pending: 0`. Existing rows belong
   to the one permanent workspace; no login account is created automatically.
3. In a private interactive terminal targeting that verified database, run
   `uv run --env-file .env python -m app.accounts create-owner`. Enter the new
   personal username and a 15–128 character password through the hidden prompts.
   Do not pass a password in argv, shell history, chat, build settings or seed data.
4. Start only the matching application with `APP_ENV=production`, `APP_ORIGIN` set
   to its exact HTTPS origin and the existing `DEMO_PASSWORD` supplied at runtime.
   Confirm 39 application tables, 21 integer identity columns and all 68 explicit
   foreign keys, plus unchanged permanent records and shared source originals.
5. Privately verify the personal account sees existing data, logout retains it and
   another owner browser session remains valid. Verify demo baseline/banner and
   demo creation/edit/logout/re-login returning to a fresh baseline. Demo source
   management must be unavailable. Keep writes frozen until checks pass.
6. Reload existing tabs onto the new login page. Old unbound application recovery
   entries are discarded at authenticated bootstrap; they cannot be replayed under
   the permanent account. Unrelated browser storage is preserved. Reopen traffic
   after the coordinated checks pass.

Sessions expire after eight hours. Expiry denies access immediately; cleanup runs
at startup and every five minutes in bounded batches. `python -m
app.session_cleanup` performs one explicit batch. Personal password recovery is
`uv run --env-file .env python -m app.accounts reset-password` in a private
terminal; it revokes all sessions for the selected owner account and preserves records. There is no public
signup/reset page. Rollback after account creation uses the verified backup and
write-freeze procedure, never an unguarded schema downgrade.

## Shared persistent administrator cutover

The bounded account migration is `20261215000100_shared_persistent_admin.sql`.
Code/schema presence does not authorize applying it to Neon or provisioning a
production credential. Review the exact database and application revision first.
The account design is
[`2026-12-15-shared-persistent-admin-design.md`](superpowers/specs/2026-12-15-shared-persistent-admin-design.md).

1. Inspect current migration status and the existing primary account's nonsecret
   identity/workspace. The primary account must already exist. Confirm the
   requested second username is not occupied by a conflicting identity. Preserve
   the primary username, hash, credential version, sessions and saved data.
2. Verify a private backup and the restore procedure from the existing cutover
   runbook. Confirm the reviewed application image includes the fixed-name
   provisioning command and that the migration matches the reviewed source.
3. After concrete rollout authorization, use the existing direct-connection
   migration procedure with automatic schema dumping disabled. Apply the reviewed
   forward migration and verify no pending migrations. Confirm one primary
   account, one permanent workspace, and unchanged saved record IDs/history.
4. Deploy the reviewed compatible image using the existing runtime identity and
   Secret Manager database reference. Do not change unrelated settings,
   credentials, licensing publications, or the public-demo control generation.
5. In a trusted interactive terminal configured for the intended database, run
   `uv run --env-file .env python -m app.accounts create-persistent-admin`.
   It uses the fixed username `demo-persistent-storage` and reads its own password
   twice with hidden input. Do not send the password through chat, command-line
   arguments, logs or committed configuration. Repeat creation must fail without
   resetting either account; recovery uses the existing username-based
   `reset-password` command.
6. Verify separate browser sessions can sign in as both permanent accounts and
   see the same synthetic records and Manager controls. Save one reviewed change,
   log out and back in, and confirm the saved result/history remains. Check public
   demo data stays independent and still resets on logout. AI smoke calls require
   their own explicit authorization.

Password reset revokes only the selected account's sessions. Neither account's
logout, expiry or reset deletes permanent records. The down migration refuses
while the second account exists; do not delete it to force rollback. Account
removal, database restoration and broader rollback remain separate decisions.
