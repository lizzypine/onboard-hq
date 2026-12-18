# PostgreSQL application role

`onboard_hq_app` is the dedicated runtime login. Create it through SQL so that
Neon does not automatically give it `neon_superuser` membership. Keep the owner
login for migrations, seeds, catalog configuration, account provisioning/password
resets, source ingestion/reindex, and private demo enable/disable commands. Application workspace accounts
and the simulated Manager switch are separate from PostgreSQL roles.

## Apply reviewed grants

The role must exist with no administrator attributes or memberships, no owned
objects, and no database/schema creation privilege. The transactional
[grant file](../db/operations/grant_app_role.sql) checks these conditions and
refuses known broad inherited privileges before granting access. It does not
create or alter roles, set passwords, change schema, or modify application rows.

In Neon's SQL Editor, select the intended application branch, database `neondb`,
and owner role. Review and execute the complete grant file, including its BEGIN
and COMMIT. If execution fails, issue `ROLLBACK;` before retrying and inspect the
reported reason. Do not substitute `GRANT ALL`, grant admin membership, or remove
existing locks to bypass a failure. These grants are an operator step, separate
from dbmate schema migrations and app startup.

The file grants SELECT on the 32 current runtime tables and enumerates required
INSERT/DELETE privileges. UPDATE is limited to named mutable columns; a few
trigger-protected columns and `suggestions.provider_id` permit existing
row-locking queries. The latter is fixed by the suggestion's two parent foreign
keys; the role cannot change either parent's provider identity. Cleanup also
needs a row-lock privilege on challenge-claim expiry. These lock privileges
are included in the verification query's `updatable_columns` result even when
`can_update_all_columns` is false. Identity/integrity constraints continue to apply;
table grants do not replace the application's workspace or Manager checks.

It grants sequence USAGE for generated IDs, without sequence-reset permission.
There are no table grants on `schema_migrations` or legacy `qa_*` tables, no
TRUNCATE/REFERENCES/TRIGGER or grant options, and no default privileges for future
objects. Existing functions run with caller privileges; the preflight rejects
callable public SECURITY DEFINER functions for separate review. This is a bounded
runtime privilege set, not database isolation between application workspaces.

## Verify and capture evidence

Run the [read-only inspection queries](../db/operations/inspect_app_role.sql).
They explicitly inspect `onboard_hq_app`, regardless of the SQL Editor's selected
connection role. Check:

- Login is enabled; administrator flags and memberships are absent.
- Database CONNECT and public-schema USAGE are allowed; CREATE is denied.
- Tables remain owned by the migration owner. Required table/column access is
  present, while migration metadata and all legacy `qa_*` tables remain denied.
- TRUNCATE, TRIGGER and REFERENCES are denied on every table. Column SELECT,
  INSERT and REFERENCES lists also reveal access that table-level flags omit;
  grant-option lists must be empty.
- The enumerated sequences allow ID generation and none allow sequence reset.

Capture the role result and a readable table-permission result as
`docs/postgres-role.png`. Additional screenshots or an exported permission table
can cover rows that do not fit in one image. Include database/branch context and
exclude connection strings, passwords, secret values, and account hashes. Add the
original screenshot to the README after checking its contents. An owner-selected
SQL Editor screenshot proves grants on the named role; it does not prove which
login the deployed application is using.

## Switch runtime credentials

Applying grants alone does not switch any caller to this role. Before changing
production, review the exact Neon branch, Secret Manager version, Cloud Run
revision, and scheduled cleanup job configuration.

1. Obtain the pooled connection string for `onboard_hq_app` privately. Store it in
   a distinct Secret Manager secret, for example `DATABASE_URL_APP`, and record
   its numeric version. Preserve the previous secret and revision references.
2. Point the `onboard-hq` service's `DATABASE_URL` environment variable at that
   secret/version. Keep the application image and unrelated settings unchanged.
   Remove any owner connection-string environment binding from the service.
3. Check the cleanup job's database binding. It must also use a restricted
   runtime credential; its exact update needs the same rollout review. Review
   the runtime service account's access to owner secrets before removing any IAM
   grant, since IAM can affect other callers.
4. Deploy the reviewed revision. Verify sign-in, provider loading/creation, a
   synthetic submitted update and approved suggestion, retained progress after
   reload, comments/status choices, Ask AI citations, and demo logout/cleanup.
   Record the deployed revision and the verified database login separately from
   the grant screenshot. A health response alone does not check database access.
5. For local development, set local `DATABASE_URL` to the app credential while
   retaining the owner URL privately for explicitly invoked administrative
   commands. Administrative commands currently also read `DATABASE_URL`; run
   those with a separately selected owner environment. Do not point ordinary
   tests at either Neon credential.

Rollback by restoring the previous `DATABASE_URL` secret/version reference and
revision, plus the cleanup job's prior binding if changed. The grant step does
not change existing owner privileges, stored rows, or schema. Do not drop a role
while a deployed revision or cleanup job still uses it.

## Implementation and deployment status

The grant and inspection files are repository deliverables. Local verification
includes 49 restricted-role checks, 1,171 passing Python tests in total, and 396
passing browser tests across four groups; Ruff and mypy pass. These checks use
disposable PostgreSQL with TestModel and no real model calls. Repository
changes do not establish that grants were applied to Neon or that Cloud Run uses
the role; retain actual deployment verification before claiming either.

References: [Neon role management](https://neon.com/docs/manage/roles),
[PostgreSQL GRANT](https://www.postgresql.org/docs/18/sql-grant.html), and
[Cloud Run secret references](https://docs.cloud.google.com/run/docs/configuring/services/secrets).
