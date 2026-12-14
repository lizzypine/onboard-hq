# Public demo operations

Repository protections require a coordinated production rollout. These instructions
and the job template do not apply migrations, configure Cloudflare, or deploy
anything. Neon migration requires separate authorization under `AGENTS.md`.
Keep `docs/proposal.md` unchanged and use synthetic administrative data only.

## Configuration and verification

Create a managed Turnstile widget registered only for
`onboard-hq-338091546888.us-west1.run.app`. Use a separate test configuration.
Set `APP_ENV=production`, the exact HTTPS `APP_ORIGIN`, `TURNSTILE_SITE_KEY`,
`TURNSTILE_EXPECTED_HOSTNAME` matching that origin's hostname, and the private
`TURNSTILE_SECRET_KEY` through the existing environment/secret delivery mechanism.
Keep the demo password in `DEMO_PASSWORD`; the username remains exactly `demo`.
Do not use dummy/test keys, development opt-outs, credentials in command arguments,
or checked-in secret values in production.

The widget sends action `demo_login`. The server checks the action and hostname,
bounds token/response size, uses a five-second total timeout without retries,
and commits only an expiring SHA-256 accepted-token digest. Failed verification
cannot create a workspace. Personal login stays independent of Turnstile.
See [Cloudflare validation](https://developers.cloudflare.com/turnstile/get-started/server-side-validation/)
and [widget rendering](https://developers.cloudflare.com/turnstile/get-started/client-side-rendering/).

For local development only, explicitly set `TURNSTILE_DISABLED=true` with
normalized `APP_ENV=development`. This opt-out is rejected outside development.
Automated tests use MockTransport and a mocked widget, with real model calls blocked;
they never contact Cloudflare. No production key belongs in test configuration.

## Cutover

1. Review the implementation PR, image digest, migration, current Cloud Run traffic
   and tags, service accounts, database secret reference/version, network setup,
   and platform request-log retention/exclusions against the no-visitor-content/IP policy.
   Resolve actual project identifiers during the authorized rollout; the hostname
   alone is not the project ID. Take and verify a private backup using the existing
   migration procedure. Never print secrets or dump the live schema into the repo.
2. Obtain separate authorization for the Neon migration. Apply the reviewed dbmate
   migration with automatic schema dumping disabled, following README's direct
   `DATABASE_URL_UNPOOLED` procedure. Verify migration status. New demo control starts
   disabled; legacy demo sessions have generation zero. Preserve personal data/sessions.
3. Deploy the reviewed compatible image and production configuration together.
   Remove traffic and tags from every old unprotected revision and verify no alternate
   public route remains. A zero traffic split alone does not establish this.
4. Run private disable/status and bounded drain commands with the reviewed image.
   Drain revoked legacy demos to zero before admitting fresh ones. Confirm the personal
   account still loads its original records, and current demo control remains disabled.
5. Configure and execute the cleanup job once; verify aggregate results and scheduled
   execution. Complete mocked smoke checks without real model calls. Perform production
   sign-in and any explicitly approved synthetic AI smoke only within the authorized
   rollout. Check direct demo requests without verification fail and personal login works.
6. Explicitly enable fresh demo admission. Complete a fresh challenge and confirm a new
   isolated synthetic workspace. Verify old cookies remain invalid and the Scheduler/job
   remains healthy. Record actual deployment evidence separately; a generated schema is
   not evidence of a Neon migration or live protection.

## Private control and cleanup

Run commands in a trusted terminal with the intended database provided through the
approved environment mechanism. Locally, `uv run --env-file .env` loads it without
putting credentials in command history:

```sh
uv run --env-file .env python -m app.demo_control status
uv run --env-file .env python -m app.demo_control disable
uv run --env-file .env python -m app.session_cleanup --drain
uv run --env-file .env python -m app.demo_control enable
```

Disable atomically advances the generation across all instances. Existing demo
sessions cannot publish or commit further protected work; active answer streams
cancel through their existing checks. Enable accepts only fresh sessions and never
revives old cookies. Password rotation changes new authentication only; use disable
for full demo revocation. Personal data and shared licensing sources are preserved.
There is no cleanup/control HTTP route or simulated Manager control.

Drain attempts at most 100 demo workspaces under a 60-second deadline, skips
unavailable locks and continues with later candidates. Expired/revoked demos lose their complete
workspace; permanent saved data is never deleted, while existing expired personal
session cleanup remains supported. Aggregate usage cascades; deleted-workspace AI
slots stay occupied until exact release or lease expiry. Expired digest claims are
pruned. The five drain counts describe demo workspaces; expired and revoked backlog
counts may overlap and reflect the last bounded read. Expired personal sessions
are cleaned in a separate bounded batch sharing the same deadline. Remaining work
is retried on the next invocation. Multiple invokers are safe.
The one-batch `python -m app.session_cleanup` command and in-process cleanup remain
available; request-driven background CPU is not a scheduling guarantee.

## Scheduled job

Resolve every placeholder in `deploy/demo-cleanup-job.yaml` against the actual
project and reviewed image before applying it. The image contains Python at
`/app/.venv/bin/python`; the template invokes the cleanup CLI, not the web server.
Use one task, parallelism one, a 90-second task timeout, CPU/memory limits and zero
job retries. Inject only the database secret needed for cleanup; no model or Turnstile
secret is needed by this job. Follow the existing secret-delivery mechanism; do not
export service environment values into YAML or logs.

Use separate dedicated Scheduler-invoker and job-runtime service accounts. Grant
Scheduler `roles/run.invoker` on this job only. Grant the runtime account access to
the specific database secret/version and only the network/database privileges it
needs. The deployment operator needs reviewed job/Scheduler creation and service
account `actAs` permissions; do not grant Editor as a shortcut. Verify the actual
bindings during rollout.

Configure Cloud Scheduler every five minutes in UTC, authenticated with an OAuth
service-account token, posting `{}` to
`https://run.googleapis.com/v2/projects/PROJECT_ID/locations/us-west1/jobs/JOB_NAME:run`.
Do not create a public HTTP cleanup endpoint or give Scheduler override permissions.
See [scheduled execution](https://docs.cloud.google.com/run/docs/execute/jobs-on-schedule),
[job YAML](https://docs.cloud.google.com/run/docs/reference/yaml/v1#cloud_run_job_yaml),
and [job secrets](https://docs.cloud.google.com/run/docs/configuring/jobs/secrets).

## Monitoring and rollback

Watch aggregate challenge failures, allowlisted admission-denial codes, retained,
expired and revoked demo counts, busy lease slots, cleanup skips/failures, and job
execution success. Alert on failed executions or no successful cleanup for two
schedule intervals, and investigate sustained backlog/capacity. Scheduler's HTTP
success alone does not establish that a job execution succeeded. Never log questions,
updates, comments, usernames, passwords, raw tokens, visitor IPs or remote responses.

The production container disables Uvicorn access logs so application stdout does
not repeat client addresses or raw request paths/queries. Startup and allowlisted
application events remain available, including demo-capacity denials. This command
does not configure Cloud Run platform request logs; verify their retention and
exclusions separately during the authorized rollout before enabling public demos.

Retained demos are capped at 50 even if scheduling fails. Demo AI is limited per
workspace and globally; it does not establish a unique human or a dollar ceiling.
Keep the independently configured project-token cap. Review the current Cloud Run
service-level maximum-instance setting and database connection capacity. Maximum
instances can briefly be exceeded and is not a hard spend cap; application challenge
rejections still reach Cloud Run. See [maximum instances](https://docs.cloud.google.com/run/docs/configuring/max-instances).

For an incident, disable demo admission first and keep the reviewed protected image
available for personal use and cleanup. Do not restore public traffic to an older
unprotected image: old code ignores the new control generation. A schema/image
rollback needs separately reviewed access shutdown, cleanup/backup and restore steps.
The down migration is deliberately guarded; never force it or revive old demo rows.
Re-enable only after the configuration, protected revision paths and cleanup have
been checked with fresh synthetic sessions.
