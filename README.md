# Onboard HQ

A synthetic provider-onboarding prototype with saved checklists, model suggestions,
and manager review, built with FastAPI, Pydantic AI, and Neon PostgreSQL.

**Live app:** [Open Onboard HQ](https://onboard-hq-338091546888.us-west1.run.app/)

Public demo login
username: demo
password: Cobalt-Panda-Cactus-4578

Public demo changes are temporary and reset on logout or session expiry.

Message Lizzy for access to the shared persistent workspace, where saved changes remain between login sessions.

## Presentation

- [Presentation slides (PDF)](docs/presentation.pdf)
- [Demo recording](https://drive.google.com/file/d/1u0hHnltF8LNsiPtsUIHRMGoa4PZDADjH/view?usp=sharing)

## Architecture

```mermaid
flowchart LR
    browser["Browser<br/>HTML, CSS, JavaScript"]

    subgraph cloudrun["Google Cloud Run - Docker container"]
        api["FastAPI + Pydantic validation<br/>Sign-in, checklists, manager review"]
        agents["Pydantic AI agents<br/>Extract updates and answer questions"]
        retrieval["Ask AI retrieval<br/>Keyword and vector search"]
    end

    neon[("Neon PostgreSQL + pgvector<br/>Providers and checklists<br/>Updates, suggestions and reviews<br/>Reviewed sources and embeddings")]
    gateway["Model API gateway<br/>Chat generation and embeddings"]
    secrets["Google Secret Manager"]
    logfire["Logfire"]
    turnstile["Cloudflare Turnstile"]

    browser <-->|HTTPS requests and responses| api
    api <-->|Scoped reads and saved records| neon
    api <-->|Provider context and structured results| agents
    api -->|Licensing questions| retrieval
    retrieval <-->|Query embeddings| gateway
    retrieval <-->|Source passages and vector search| neon
    retrieval -->|Selected licensing evidence| agents
    agents <-->|Structured model requests and responses| gateway
    secrets -.->|Cloud Run injects configured secrets| api
    agents -.->|Ask AI traces when enabled| logfire
    browser -.->|Demo login challenge| turnstile
    api -.->|Verify demo challenge| turnstile

    classDef app fill:#e8f3eb,stroke:#2f6b4f,color:#153b28;
    classDef data fill:#fff4db,stroke:#9a7532,color:#4b3710;
    class api,agents,retrieval app;
    class neon data;
```

The boxes inside Cloud Run are components of the same backend application.
Cloud Run supplies configured Secret Manager values as environment variables.
Model generation and embedding requests use the same configured API gateway;
embedding calls are handled by a separate adapter from the Pydantic AI agents.
Python coordinates database access and writes; agents return structured proposals
or evidence selections.

- **Staff update:** FastAPI loads the selected provider's assigned checklist,
  then asks the extraction agent for structured suggestions. The original update
  and suggestions are saved for review. A Manager approves or corrects each
  suggestion before it changes checklist statuses or dates.
- **Ask AI:** The backend captures saved provider progress. Licensing questions
  also use query embeddings and keyword/vector retrieval over Manager-published
  sources in Neon. Agents select evidence; Python validates the result and builds
  exact citations before returning the answer. Questions and answers are temporary
  in the browser; enabled Logfire tracing retains its own copies.
- **Public demo login:** The browser completes a Turnstile challenge, and the
  backend verifies it before creating a temporary demo workspace.

## Production settings

The public app runs on Cloud Run service `onboard-hq` in `us-west1`.
Configuration screenshots supplied on **2026-12-16** show these limits and secret references:

| Setting                  | Configuration shown                                                                                                                        |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------ |
| Cloud Run scaling        | Automatic scaling; minimum **0**, maximum **3** instances.                                                                                 |
| Model-key spending limit | The `onboard-hq` key has a **$5.00 cap**, with **$0.0459 spent** at capture time.                                                          |
| Secret Manager bindings  | `DATABASE_URL` and `LLM_API_TOKEN` reference their matching Secret Manager secrets, both using version `latest`, as environment variables. |

![Cloud Run automatic scaling configuration showing a minimum of 0 and a maximum of 3 instances](docs/production-settings/cloudrun-instances.png)

![onboard-hq model-key dashboard showing a $5.00 spending cap and $0.0459 spent](docs/production-settings/app-llm-key-info.png)

![Cloud Run Secret Manager references showing DATABASE_URL and LLM_API_TOKEN exposed as environment variables using version latest, with no secret values visible](docs/production-settings/cloudrun-secret-manager.png)

The application's dedicated Neon PostgreSQL runtime role is **`onboard_hq_app`**.
Its permissions are defined by the [runtime grant SQL](db/operations/grant_app_role.sql),
covering the required tables, columns, and sequences without administrator
privileges. Owner credentials are reserved for migrations and administrative
commands. The production binding is `DATABASE_URL` → Secret Manager secret
`DATABASE_URL_APP`, containing the app role's pooled connection string.

The Secret Manager screenshot above captures the earlier configuration, before
the dedicated-role switch. See [the database-role runbook](docs/postgres-role.md)
for setup and verification; applying grants and confirming the deployed login
are separate checks.

The checked-in GitHub Actions workflow runs tests; a passing check alone does not establish automatic deployment. Credentials and connection strings are excluded from this documentand its screenshots.

References: [Cloud Run maximum instances](https://docs.cloud.google.com/run/docs/configuring/max-instances),
[Secret Manager bindings](https://docs.cloud.google.com/run/docs/configuring/services/secrets),
and [Cloud Build triggers](https://docs.cloud.google.com/build/docs/automating-builds/create-manage-triggers).

## Run locally

Install dependencies with `uv sync --locked --dev`. Set these environment variables
in a local, ignored `.env` file:

- `LLM_API_TOKEN`: the gateway token.
- `LLM_API_GATEWAY`: the OpenAI-compatible API base URL, including its API path.
- `LLM_MODEL`: a model identifier supported by your gateway.
- `DATABASE_URL`: the pooled Neon PostgreSQL connection for `onboard_hq_app`, used by the app.
- `DATABASE_URL_UNPOOLED`: the direct owner connection for dbmate migrations; keep it separate from the running app's credential.

For `LLM_MODEL=gpt-6-luna`, the app explicitly disables reasoning on Chat
Completions requests because this model rejects function tools with reasoning
enabled. Structured extraction still uses Pydantic validation. Other configured
models retain their default reasoning settings.

Do not commit credentials. Start the development server with:

```sh
uv run --env-file .env fastapi dev app/main.py
```

Changing `.env` does not change the environment of an existing Docker container.
Recreate the local container with `--env-file .env` after changing the gateway URL;
a restart alone retains the old URL. Keep credentials in `.env`.

The HTML shell requires the demo credentials or the explicit local authentication
opt-out described below. Provider data requires a migrated
database with configured type templates (the explicit development seed supplies
the synthetic Dentist templates); analysis also requires the model settings. Automated tests use
`TestModel` and block real model requests, including the browser test server:

```sh
uv run ruff check
uv run mypy
uv run pytest
```

## Demo and personal login

Use `/login` for the temporary `demo` account, the primary personal account
(such as `lizzypine`), and the separately provisioned `demo-persistent-storage`
administrator.
The sunrise/plumeria sign-in page includes a password visibility toggle and
a plumeria tab icon. All three accounts use the same username/password
form. The dashboard keeps the demo warning
above its header, with account identity and **Log out** at the top right.
Keep the existing `DEMO_PASSWORD`; passwords are compared exactly, including
significant surrounding whitespace. Each independent demo browser gets its own
fresh Dr. Kekoa Ejemplo checklist. Tabs in the same browser share the session.

**Demo work is temporary.** Changes are saved in PostgreSQL and survive page
reloads and application restarts while the eight-hour demo session remains valid.
Logging out deletes the demo workspace, including added providers, checklist
changes, updates, review history, comments and custom choices. Session expiry
ends access and schedules the workspace for deletion; bounded cleanup runs at
startup and every five minutes. Signing in again starts a fresh sample workspace
and does not recover the previous demo work. The dashboard banner explains this
temporary lifetime.

**Permanent work is shared and retained.** When provisioned,
`demo-persistent-storage` uses the same saved providers, checklists, updates,
review history, comments and status choices as the primary personal account.
Changes made by either account are visible to both. Page reloads, application
restarts, logout and session expiry do not delete those saved records. The two
accounts have separate passwords and sessions; this permanent administrator is
not a temporary demo session.

Set `APP_ORIGIN` to the exact public HTTPS origin and `APP_ENV=production`
(the Docker default). Cookies are Secure, HttpOnly and SameSite=Lax, with a fixed
eight-hour expiry. Local development permits loopback HTTP with its own cookie
name. Private requests also carry a captured session context, and writes require
the matching Origin and request header. Basic credentials no longer authenticate.
Logout revokes the server session; its invalid opaque cookie remains until the
next login or expiry so a delayed logout response cannot erase a newer sign-in.
Login assets and exact GET/HEAD `/healthz` are public; private responses are
`no-store`. Missing demo configuration disables demo login independently of the
personal account. Never put credentials in URLs, frontend code, build arguments,
or committed configuration.

After the coordinated migration and application rollout in
[the cutover runbook](docs/database-cutover.md#demo-and-owner-login-cutover), privately
create your personal account in a trusted interactive terminal:

```sh
uv run --env-file .env python -m app.accounts create-owner
```

Enter a username distinct from `demo` and `demo-persistent-storage` and a password
of 15–128 characters twice;
password input is hidden. This command has no password argument and refuses
noninteractive or echoed input. The permanent account owns existing application
data. Its saves survive logout, expiry and password recovery, and multiple
browser sessions can share it. There is no registration page.

After the separately reviewed shared-administrator migration and compatible
application rollout, privately provision the fixed second account:

```sh
uv run --env-file .env python -m app.accounts create-persistent-admin
```

The primary account must already exist. This operation creates only
`demo-persistent-storage`, prompts twice for its own password with hidden input,
and rejects duplicate creation without replacing credentials or saved data.
It does not create or seed another workspace. The schema permits one primary
account and this one named administrator; arbitrary additional accounts are not
supported. See the [rollout procedure](docs/database-cutover.md#shared-persistent-administrator-cutover).

To recover either permanent account, enter its username when prompted:

```sh
uv run --env-file .env python -m app.accounts reset-password
```

Enter the intended account's username and a new password. Reset revokes only that
account's sessions, including its in-flight AI work, without deleting shared
records or signing out the other account. To run one bounded cleanup batch explicitly:

```sh
uv run --env-file .env python -m app.session_cleanup
```

Public demo protection additionally requires Turnstile configuration, the reviewed
demo-limit migration, a scheduled bounded cleanup job, and explicit demo enable.
The migration starts disabled and revokes legacy demo sessions. Production
configuration and Neon migration require their separate rollout authorization;
repository code alone does not establish deployed protection. Follow
[Public demo operations](docs/public-demo-operations.md) and the placeholder-only
[cleanup job template](deploy/demo-cleanup-job.yaml). The private commands are:

```sh
uv run --env-file .env python -m app.demo_control status
uv run --env-file .env python -m app.demo_control disable
uv run --env-file .env python -m app.session_cleanup --drain
uv run --env-file .env python -m app.demo_control enable
```

Disable invalidates all demo generations across instances; re-enable accepts fresh
sessions only. Password rotation alone affects new logins. The drain processes at
most 100 demo workspaces under a 60-second deadline. Permanent data and shared
licensing sources are preserved. Personal-account use does not consume demo AI or
storage allowances.

All three accounts retain the simulated Manager/Non-manager switch. Both permanent
accounts in Manager mode can administer shared licensing sources; demo users can
read published licensing evidence. All onboarding data remains synthetic.

For local development only, explicitly set `DEMO_AUTH_DISABLED=true` with
`APP_ENV=development` in the ignored `.env` (or shell environment). An unset
`APP_ENV` also uses the local development default. Only the normalized value
`true` disables authentication, and this opt-out is ignored outside development.
Leave the example opt-out commented when configuring production.

TCP health probes continue to work. For an HTTP probe, use GET `/healthz` rather
than `/`: GET/HEAD `/healthz` is public and returns only `{"status":"ok"}`.
It checks process liveness, not database, model, or credential readiness. Other
paths and methods still require authentication. This follows Cloud Run's
[HTTP health check requirements](https://docs.cloud.google.com/run/docs/configuring/healthchecks).

Merging does not migrate Neon, deploy the application, or create the real account.
Those rollout actions require separate authorization. Restart/recreate the server
or container after changing runtime authentication settings.

## Licensing citations

Ask AI gives the model IDs for exact source excerpts. The model selects IDs;
Python supplies the original quotes and Unicode positions, then runs the existing
strict citation and outcome checks. Whole-passage and consecutive sentence/line
choices preserve the full selected source context, including later qualifications.
Repeated text has distinct choices for its different positions. The model cannot
supply licensing quote text, character positions or source metadata.

The catalog uses only the current request's selected passages and remains in
memory. Unknown/unselected IDs, duplicate spans, malformed selections and invalid
outcomes still fail. Retrieval eligibility, reviewed originals, the model gateway,
request limits and public citation responses stay unchanged. Progress and handoff
quotes keep their existing contracts. The direct/legacy exact-quote resolver still
rejects absent or ambiguous quotations; generation no longer relies on copying
those quotes. See the [excerpt-selection design](docs/superpowers/specs/2026-12-06-licensing-excerpt-selection-design.md).

## Diagnosing Ask AI failures

For answer-quality evaluation, see the separate [evaluation set](evals/README.md).
The extraction benchmark has completed baseline and prompt-variant runs over the
same 15 synthetic cases, with deterministic checks, an LLM judge, and human review
of all 30 outputs. See [evaluation results](docs/EVALUATIONS.md) for settings,
scores, comparisons, failures, and lessons learned. The licensing and unified
onboarding datasets remain draft and unrun. Live evaluation calls stay separate
from pytest and CI; future live experiments require explicit scope and call-budget
authorization. Passing pytest does not establish live model accuracy.

Server warnings retain the stage/category and add `error`, `cause`, `http_status`,
`sqlstate`, and an allowlisted `reason`. For retrieval, HTTP 401/403 points to
upstream authentication/permissions, 404 to the embeddings route, and 429 to a
rate/quota limit. `KnowledgeConflict` indicates the configured embedding identity
requires investigation; `DatabaseUnavailable` with a SQLSTATE identifies a
PostgreSQL failure. `gateway_configuration`, `embedding_configuration`, and
`embedding_disabled` distinguish configuration failures without disclosing values.

For `error=InvalidAnswer`, fixed reasons identify the rejected check:
`excerpt_context` means selected passage bounds/integrity failed;
`excerpt_selection` means a generated ID was not in the supplied excerpt catalog;
`excerpt_duplicate` means a selection list repeated an ID.
For direct/legacy quote validation,
`citation_selection` means the quote is blank or its passage was not selected;
`citation_quote` means the verbatim quote is absent or its position is ambiguous;
`citation_span` means an exact/distinct span check failed; `uncited_explanation`
means explanation text accompanied an outcome other than `cannot_answer`;
`abstention_with_claims` means a `cannot_answer` draft also contained affirmative
claims. Other fixed reasons distinguish outcome consistency and progress/handoff
evidence checks. Unknown messages remain `unspecified`. These are diagnostic
labels, not permission to relax validation or convert failures into abstentions.

When sources do not support an answer, a valid `cannot_answer` response displays
“Cannot answer from the available information.” A rejected generated answer still
displays Service unavailable. After deploying a change, explicitly reproduce a
failing question and inspect the warning's `reason`. A synthetic regression does
not establish the exact rejected production quote or verify a live model answer.

The diagnostic includes no question, evidence, credentials, URL, upstream message,
or traceback. The browser still receives the generic unavailable message. After
merging, rebuild/redeploy before reproducing a failure to get these fields.

## Ask AI inspection in Logfire

`LOGFIRE_ENABLED=true` enables full Ask AI content tracing to the US project
`elizabethpine4/onboard-hq`, with service name `onboard-hq`. This includes public
demo and permanent-owner requests: questions, model instructions and evidence,
model responses (including rejected outputs when available), validation details,
checked final answers, model identity, reported token usage and stage durations.
Open the project's Live view, filter to this service and **Ask AI request**, then
expand the request to inspect its planning, retrieval and answer-generation spans.
The three agent names are `ask_ai_planner`, `ask_ai_licensing` and `ask_ai_progress`.

This is an explicit external retention exception to the earlier content-free
diagnostic policy, described in
`docs/superpowers/specs/2026-12-14-ask-ai-logfire-design.md`. Logfire copies follow
the project's configured retention and access controls. Closing the dialog,
logging out or deleting an expired demo workspace does not delete those copies.
Use synthetic information only. Ordinary application logs remain content-free;
authentication, unrelated agents, browser activity, HTTP headers and database
queries are not instrumented. SDK scrubbing remains enabled, with additional
redaction of configured credential values; it cannot guarantee detection of every
sensitive value a visitor types.

For local use, reuse the wizard's ignored `.logfire/logfire_credentials.json` for
this exact project or supply `LOGFIRE_TOKEN` through the ignored local secret
mechanism. Never print or commit the credential. Set `LOGFIRE_ENABLED=true` only
for the process that should export. The default is disabled; missing credentials
or telemetry configuration failures also leave Ask AI usable without tracing.
Automated tests explicitly disable live export and use in-memory exporters.

Production requires a send-only credential for this exact project in Google
Secret Manager, exposed to Cloud Run as `LOGFIRE_TOKEN`, plus
`LOGFIRE_ENABLED=true`. Keep the normal write token on the backend. Production
secret/IAM/revision changes require approval of the concrete rollout; the demo
cleanup Scheduler setup is a separate operation. Roll back capture by setting
`LOGFIRE_ENABLED=false` on a new Cloud Run revision. This stops future collection,
while already ingested records retain the project's existing retention.

Verification requires a fresh **Ask AI request** trace in this exact project with
matching model child spans and the checked answer. A successful exporter flush
alone does not establish ingestion. Use an explicitly authorized synthetic local
operation with TestModel and real model requests disabled for setup verification;
do not run live paid model reproductions as part of automated tests.
See [Logfire operations](docs/logfire-operations.md) for the concrete proposed
production secret/permission/revision changes, verification and rollback.

## API documentation by environment

The Docker image defaults to `APP_ENV=production`, which disables `/docs`,
`/redoc`, `/openapi.json`, and the Swagger OAuth redirect helper. Only
`APP_ENV=development` enables API documentation; an unset value defaults to
`development` for local commands. Values are trimmed and case-insensitive.
Other values, including blank or unrecognized values, keep documentation off.

For production outside Docker, set `APP_ENV=production` before starting the app.
For a development container, explicitly override it with
`--env APP_ENV=development`. The example `.env` leaves this optional setting
commented so copying it does not override the Docker production default.
Rebuild and recreate an existing container to use the new image default.

## Database and test setup

Install Node.js 22 and run `npm ci` for the pinned `npx dbmate` command.
Copy `.env.example` to `.env` and fill in local settings. The example leaves
credentials blank and sets the non-secret default `DBMATE_NO_DUMP_SCHEMA=true`.
Install PostgreSQL 18 tools (on macOS: `brew install postgresql@18`), then run
`bash scripts/install-dbmate.sh` to install checksum-verified dbmate 2.38.1 in
the ignored `.superpowers/bin` directory. Set `DATABASE_URL` to the pooled
`onboard_hq_app` connection and `DATABASE_URL_UNPOOLED` to the direct owner
connection in `.env`. Seed, account-provisioning, source-ingestion/reindex, and
other administrative commands also read `DATABASE_URL`; run them with a
separately selected owner environment as described in
[the database-role runbook](docs/postgres-role.md).
For an existing UUID-era database, follow the [cutover runbook](docs/database-cutover.md)
before migrating. The final backup must follow the write freeze. Run schema
migrations explicitly, with PostgreSQL 18's tools on PATH:

```sh
npx dbmate --no-dump-schema -e DATABASE_URL_UNPOOLED migrate
```

For an already normalized database, the Add Provider walkthrough additionally
requires `20261122000100_add_provider_requirements.sql`. Merging the implementation
updates source code; it does not apply this migration. Stop the old app, keep a
verified backup, run the explicit migration with `DBMATE_NO_DUMP_SCHEMA=true`,
check `npx dbmate -e DATABASE_URL_UNPOOLED status` for `Pending: 0`, then restart
the matching updated app. Its empty down section leaves schema/data intact and
is not a downgrade procedure. Existing providers do not need reseeding for this
feature. Live Neon migration requires separate authorization.

Managers can now archive or restore a provider from **Select a provider**:
switch the simulated role to **Manager**, select the provider, and choose
**Archive provider**. Confirm the provider's name; saved checklist progress and
history are preserved, while unsaved edits are discarded. The app switches to
**Archived** and keeps that provider selected for viewing. Choose **Restore
provider** to return them to **Active** with the same checklist, statuses, dates,
deadlines, assigned template version, and history. Existing archived providers
can be selected through **Provider view → Archived** and restored the same way.
These controls need no additional migration. Permanent deletion remains deferred.
The role switch is simulated, not real sign-in or access control.

Use **Ask AI** at the bottom right to ask about the selected provider's onboarding
progress or licensing requirements. The adjacent **?** explains the feature on
hover, keyboard focus, or tap. Results are labeled **AI-generated answer**.
Checked sections appear as they become ready, with **Answer in progress** until
final validation and freshness checks finish. Licensing policy and its exceptions
arrive together after the complete policy draft is checked. During a request, animated waiting
feedback and elapsed seconds show that work is ongoing, without simulated percentages. The animation
respects reduced-motion preferences. Answers cite saved checklist/history evidence and
approved licensing sources. They do not save checklist changes. A person or team
is mentioned only with explicit saved handoff evidence; submitting an update does
not make its author responsible for a delay. Unreviewed reports and earlier
snapshots are labeled, and a new question is needed for current information.

Unified answers require `20261129000100_qa_progress.sql`. The committed migration
and schema snapshot are tested on disposable PostgreSQL; they do not apply the
migration to Neon. Obtain separate authorization, follow the existing backup and
migration procedure, and restart the matching app before using the new question
box against that database. Additional permanent accounts and assignments remain separate.

To change a requirement, switch to **Manager** and click the requirement item.
The **Edit requirement** dialog opens its shared status/date editor immediately,
with update history underneath. Modified fields show their previous saved values;
**Save changes** becomes available for valid changes. Closing, pressing Escape,
choosing modal **Cancel**, or switching requirements warns before discarding an
unsaved draft. Clicking outside the dialog uses the same close guard; dragging
from inside onto the backdrop keeps it open. Decline to keep editing. A successful save leaves fresh saved
values in the form, with the new activity in its history.
Archived providers remain viewable. If a save cannot be confirmed, use **Retry
checklist save** to recover the original attempt without duplicating history.

Disable dbmate's automatic schema dump for credentialed connections: its dump
command passes the connection URL to `pg_dump` as a process argument. The committed
`db/schema.sql` snapshot is generated from a passwordless disposable local database
using the same migrations and PostgreSQL 18 tools. Regenerate it there after schema
changes; keep Neon credentials in the environment only.

The onboarding slice has fourteen application tables, with integer resource IDs, whole-checklist
versions, normalized captured context/warnings, and immutable manual edit history.
The UUID-to-integer change requires a coordinated maintenance-window cutover for an
existing database; stop/drain the old application and verify a final backup before
migration. SQL rollback refuses this ID conversion; recovery needs that backup and
the matching old app. Do not run a mixture of old and new workers. Seed the existing synthetic provider
explicitly with `uv run --env-file .env python -m db.seed`. Seeding again preserves
existing checklist progress and does not add new template entries to an established
checklist. Migrations and seeds never run at application startup.

The migrations under `db/migrations/` create the tables. `db/queries.py` provides
`fetch_provider`, the application's parameterized query for one provider and their
linked checklist; `tests/test_queries.py` tests it against an isolated database.
Resource IDs are database-generated positive integers. Creation, analysis, and
manual-save retry identities remain UUIDs; they are separate from record IDs.
The old `python -m app.seed` entry point remains compatible. After migrating and
seeding the development database, verify its migration status:

```sh
npx dbmate status
```

It should report `Pending: 0`. Seeding prints `Synthetic provider seed complete.`
and supplies Dr. Kekoa Ejemplo with five checklist rows in an empty database.

Install the pinned Playwright browser once, then run all unit, PostgreSQL
integration, and real-browser end-to-end tests:

```sh
PLAYWRIGHT_BROWSERS_PATH="$PWD/.superpowers/browsers" uv run playwright install chromium
uv run pytest
```

Bare pytest lazily starts a temporary loopback PostgreSQL 18 cluster when a
database test needs it and removes it at session teardown, including test failures.
Pure tests do not start a server. The existing `bash scripts/test.sh uv run pytest`
wrapper is also supported. Set
`PG18_BIN` if its binaries are elsewhere. CI supplies a separate PostgreSQL
service through `TEST_DATABASE_URL`. Tests refuse remote targets and databases
without the `onboard_hq_test_` prefix. Never use the Neon application URL for tests.
Browser contexts and server processes are isolated per test; a failed browser test
keeps its trace in ignored `test-results/`. CI installs Chromium and its system
dependencies and retains failure traces as an artifact. Focused pure rule tests can
still run without a database, for example `uv run pytest tests/test_dates.py`.

CI runs browser tests in four parallel jobs, each with its own PostgreSQL service.
The shard runner distributes sorted browser test files across the jobs and includes
new files automatically. Tests within each job run sequentially because their
fixtures reset the same database. The overall `Browser tests` check requires all
four jobs to pass; failure traces have a separate artifact for each shard.
To run one group locally with its own temporary database:

```sh
env -u TEST_DATABASE_URL bash scripts/test.sh uv run python scripts/browser_test_shard.py 1 4 --durations=30
```

Use shard numbers 1 through 4 in separate terminals to run all four groups in
parallel. Keep `TEST_DATABASE_URL` unset for these commands so each group owns its
database. CI timings include repeated setup; use the per-shard duration reports
to assess the elapsed-time improvement.

For the separate, explicitly invoked extraction-quality evaluation, see
[`evals/README.md`](evals/README.md). It freezes 15 synthetic cases and compares
one prompt change with deterministic and LLM-judge checks, retained private
artifacts, Logfire traces and separate human scoring. Evaluation calls never run
through pytest or CI and never use the Neon application database. Actual results
and remaining review are documented in [`docs/EVALUATIONS.md`](docs/EVALUATIONS.md).

## Licensing knowledge sources

The source foundation adds ten application tables. Disposable PostgreSQL 18 needs pgvector 0.8.7. Install the pinned release with `PG_CONFIG=/opt/homebrew/opt/postgresql@18/bin/pg_config bash scripts/install-pgvector.sh` on Apple Silicon. On other systems point `PG_CONFIG` to the PostgreSQL 18 executable. The installer verifies the source archive checksum before building. CI runs its service on the matching pgvector image.

Licensing uses migrations `20261122000200_knowledge_sources.sql` and
`20261122000300_knowledge_answers.sql`. Apply them to the intended development
database using the dbmate setup above. Confirm that pgvector is available and
dbmate reports `Pending: 0`. Applying either migration to Neon and ingesting or
publishing sources there require separate authorization.

List source identifiers and import an individual draft after configuring the Dentist
catalog in the development database.

```sh
uv run python -m app.knowledge_sources list
uv run --env-file .env python -m app.knowledge_sources ingest dentist-application
uv run --env-file .env python -m app.knowledge_sources ingest internal-guide
```

A fresh database starts with an empty published corpus. Each official source must
be reachable at its configured direct URL, return the expected PDF or HTML content
type, and pass extraction. The CLI rejects unlisted URLs and redirects. A failed
fetch leaves the existing published version available. If an official source moves
and the old source key already has a database record, register a distinct
controlled source key for the new URL. Preserve the old URL and originals for
citations. Withdraw the old publication explicitly when the replacement is ready
and appropriate. New versions under an unchanged source identity supersede the
previous publication under that same identity when published.

In your personal account's **Manager** mode, open **Manage licensing guidance**, then **Review draft**.
Check the original, extracted text, passage locations, applicability, and any
review issues. Official extracted text is read-only. Edit internal instructions in
the draft and check the preview. Unknown dates can remain unset. Resolve and save
any issues, choose supported topics, confirm review, then select **Publish
reviewed version**. The internal guide is imported as a draft with unresolved
items. Publish it only after resolving those items. To remove published guidance
from new questions, open its version and confirm **Withdraw version**.
Current answer citations can still open the retained source version. If an operation response is
interrupted, **Check source operation** looks up its saved receipt.

The embedding adapter shares the configured gateway/token. Its default model is `text-embedding-3-small`, version `1`, with 1536 dimensions. After changing `EMBEDDING_MODEL`, `EMBEDDING_VERSION` or `EMBEDDING_DIMENSIONS`, explicitly run `uv run --env-file .env python -m app.knowledge_sources activate-space` against the intended development database. It embeds published passages outside transactions and activates the new space after all vectors are ready. A concurrent publication requires restarting the reindex.

## Temporary Ask AI answers

Both simulated roles can open the bottom-right **Ask AI** launcher for an active
or archived provider. Questions can use approved licensing guidance, saved
onboarding progress, and explicitly reported handoffs. Answers are read-only and
include exact citations. Part 4, the initially collapsed **Manage licensing guidance**
section, remains visible in both simulated roles and both account kinds. Demo
sessions and personal Non-manager views can read published guidance and download
retained originals. Only the personal account in Manager mode can access drafts
and source management controls. Manager keeps a warm cream background;
Non-manager uses a cool neutral background.

The dashboard opts into checked NDJSON sections with `Accept: application/x-ndjson`;
callers using JSON retain the existing response. Closing aborts the browser
request. Failed or disconnected streams remove unfinished content and require an
explicit new question. No stream events are retained. **Onboarding records as of**
describes evidence time, and **Answered** describes the completed response time.

`POST /qa/ask` accepts a UUID `request_id`, the selected integer `provider_id`, an
optional provider-owned `requirement_id`, and the question. Existing callers
default to licensing; the dashboard sends `mode: "unified"`. The server derives
the provider type and Hawaii date, and both retrieval paths enforce reviewed
provider type, jurisdiction, topic, and effective-period scope.

New questions, plans, captured evidence, retrieved candidates, answers, and their
citations are not stored in the application database. Each request captures its
evidence in memory and returns a temporary answer. Source originals, published
versions, onboarding records, and their audit history remain stored. Existing
legacy question tables and records remain in the schema; there is no cleanup or
migration in this change and no public question-history or recovery GET route.

Closing Ask AI, changing provider, or reloading clears the current question and
answer. If a response is interrupted, explicitly ask again. There are no automatic
retries or saved-question recovery. A request UUID correlates the response and does
not deduplicate future submissions. Changes to saved evidence during generation
produce a freshness warning; ask again for current facts. Configured model gateway
retention is separate from this application's database behavior.
Explicitly enabled Logfire tracing also retains copies outside the application
database, as described under **Ask AI inspection in Logfire** above.

The licensing question fixtures exercise exact hybrid retrieval and citation
plumbing using source-bound excerpts, deterministic embeddings and TestModel
on a disposable local database. The same fixtures record the semantic evaluation
rubric. Live model quality has not been measured.

## What this feature does

Fresh loads and reloads open in simulated **Manager** mode. Use **Simulated role**
to switch to **Non-manager** when needed; the switch does not authenticate a person.

Select the fictional provider and enter a synthetic update in Non-manager or Manager
mode. The model extracts proposed changes and supporting text. The original update,
provider context, suggestions, and warnings are saved. Unknown requirements appear
as warnings, and empty extraction is retained as insufficient information.

In **Manager** mode, approve, approve with corrections,
or reject each suggestion independently. Only approved changes update the checklist.
Original proposals remain visible alongside the decision and its applied values.
This role switch demonstrates permissions and does not authenticate a person.

The **Updates** section accepts free-text updates. Pending suggestions appear directly
beneath their matching requirements in the **Onboarding checklist**, with the original
update, supporting text, and warnings. The checklist's pending count shows suggestions
waiting for a decision; saved checklist values change only after approval. Multiple
proposals for one requirement remain separate, newest first.

Click a requirement item in the **Onboarding checklist** to open **Edit requirement**.
Non-managers and archived providers show read-only saved fields. The history section
shows original updates, supporting text, decisions, manual edits, and
saved before/after values, with simulated Manager attribution for reviews and edits.
Choose **All update history** in the checklist heading to see every saved update,
including unmatched, failed, and unfinished analysis, or select a requirement in
the dialog to filter its activity. Historical evidence is read-only; pending review controls
remain beneath their checklist rows. **Refresh history** keeps the selected filter
and same-version review/edit drafts. Close or press Escape to return to the checklist,
confirming any unsaved draft discard;
changing providers or reloading the page closes history. The visible Non-manager
role uses the existing internal `proposer` API value and has the same permissions.

The striped checklist has colored, labeled status badges. Green means a recognized
finished status; blue is Pending, Scheduled, or Submitted; amber is Outstanding or
Incomplete; unfamiliar values are neutral and retain Needs review monitoring.
Color never replaces status text or changes completion rules. Red monitoring
indicators still follow saved deadlines and the server's Hawaii date.

In **Manager** mode, use a checklist row's **Edit** action to change **Status**,
**Expected completion date**, or **Deadline**, then **Save changes** or **Cancel**. Status
uses a requirement-specific dropdown, including the existing value when unfamiliar.
Dates are explicit full dates; clearing either date removes it on Save. Changing
one date never substitutes it for the other. Empty/invalid drafts cannot be saved.
Save or cancel a nonempty comment before changing role/provider or refreshing.
Other unsaved checklist drafts retain their existing reset behavior.
Analyzing an update preserves an open manual edit when that requirement's saved
version has not changed, including incomplete date input. Review dropdown choices
preserve the exact saved/proposed status wording when selected or approved.

The **Original update** field accepts free text about any part of the selected
candidate's onboarding status. The app proposes updates for review before saving
progress. Confirmed submissions clear the input; failed or uncertain submissions
and newer drafts remain available. Original wording stays in saved history.

**Sent to candidate** is an in-progress status. A simulated Manager acts as the
prototype's super user: choose **Make a new choice…** in a saved checklist or
review status dropdown to add a name. **This requirement only** is limited to this
candidate's selected requirement; **All status lists** includes current and future
checklists and creation previews. New choices mean in progress. Creating a choice
only selects it in the draft; save the checklist or review decision separately.
Existing statuses cannot be renamed/deleted through this control.

Choice names are single-line text up to 80 characters. Reserved/duplicate names
show validation feedback. An interrupted save retains its UUID for explicit
retry; reload checks its receipt without automatically writing again. The
status-choice migration needs separate authorization before applying it to Neon.

Each direct save updates the checklist and appends a **Manager checklist edit**
history entry atomically, with before/after values and time. It makes no model call
and does not approve pending suggestions. Even a deadline-only save advances the
checklist version: older pending suggestions must be reanalyzed before approval,
and concurrent stale edits conflict rather than overwrite another manager's work.

If a direct save response is lost, use **Retry checklist save**. The submitted values
and operation identity stay frozen, including in this browser tab across reloads
when browser storage is available. Return to that provider in Manager mode to retry;
the retry cannot reapply changes over later progress. A confirmed save with a failed
view refresh says it was saved; **Refresh data** or retry loads the saved state.
Manual saves appear alongside updates and review decisions in newest-first history.

Click a requirement item to open its details. Managers use **Add a comment (optional)**
in the shared editor; non-managers use **Add comment** to record administrative activity
such as "Sent out to candidate". Both simulated roles can save comments on active
providers. Comments appear in that requirement's history and persist after reload;
they never change statuses, dates, versions, or monitoring counts. Closing or changing
requirements warns before discarding an unsaved comment. Comments cannot be edited
or deleted; add another note to correct an earlier one.

Each Approve/Approve with corrections/Reject decision also has **Comment (optional)**.
A Manager entering only a comment in the checklist editor sees **Save
comment**; a real checklist change saves its comment with the edit. Comments accept
up to 2,000 characters of plain text and remain outside Ask AI's evidence.
Archived providers' comments are viewable without new comment controls.

If a comment response is lost, use **Retry saved comment** in the matching history
dialog. The original request and simulated role are retained across reloads when
browser storage is available. Review decisions similarly provide **Retry retained
Manager decision**. Reload checks saved history without automatically submitting
another write; a saved decision's original comment cannot be overwritten.
The comments migration must be applied before using this feature; obtain separate
authorization before applying it to the Neon application database.

In **Manager** mode, the green **+ Add provider** button opens five steps: fictional
name, configured provider type dropdown (including when only one is available),
optional proposed start date, requirements, and final review. Standard rows start
**Outstanding** with both dates **Not set**. Add a provider-only requirement by
entering its name, status dropdown, optional Expected completion date, and optional
deadline, then choosing **Save requirement**. It joins the combined draft list;
you can Edit/Remove it or add another before final review. These additions never
modify a shared template. A pending requirement editor must be saved or canceled
before Review.

The final **Add provider** button has no plus sign and saves the provider and all
requirements in one transaction, without a model call. No draft step writes to the
database. A changed standard checklist requires another review before saving.
Managers can create the first provider when templates are configured; types with
no requirements are unavailable. This screen does not edit existing profiles or
add/remove requirements after creation.

The new provider is selected after saving; the previous provider's update draft is
cleared. Duplicate names remain separate records, distinguished in the picker by
type, start date, and a short reference. If a save response is lost, retry the same
save using **Retry save** to recover the original record. Submitted details stay
frozen and survive reload in this browser tab. Recovery requires explicit Manager
action; it never posts automatically. If browser storage cannot retain a new save,
no creation request is sent. If saving succeeds but loading fails, use **Refresh
data** or **Reload saved provider** to load the saved view. Creation never resets
progress or reapplies template changes on retry. Cancel discards an unsent draft;
closing a submitted attempt retains its recovery record and cannot undo a save.

**Expected completion date** means when the item is expected to finish, such as a
scheduled drug screening. **Deadline** means the latest date it must finish. The
**?** help works on hover, keyboard focus, and tap. Both dates remain optional and
independent, and their underlying database/API fields are unchanged.

Each pending Manager decision shows the affected requirement as an editable
checklist row. Highlighted cells and text identify differences from saved values;
the original proposal remains visible while you select **Reviewed status** or
**Reviewed date**. Requirement names and deadlines are read-only. The saved
checklist and monitoring counts change only after approval.

The date field initially contains the proposed date, or the saved date when none
was proposed. Leave it untouched to keep that value, enter another date to set it,
or clear it to remove the date through **Approve with corrections**. Inferred dates
must remain nonempty and explicitly confirmed before approval.

Review and submit one suggestion at a time. Saving a decision, refreshing data,
or switching role/provider rebuilds the review rows and clears other unsaved edits.

For incomplete dates, Python uses the most recent valid occurrence on or before
the proposed start date. Check the original wording and inference explanation,
edit the inferred date if needed, then check **Confirm inferred date** and approve.
Editing a date clears its confirmation. Selecting a date is separate from changing
the deadline; a date correction never overwrites a requirement deadline.
Without a proposed start date, incomplete dates stay unset with a warning.

Checklist progress, pending suggestions, and completed decisions survive refreshes
and application restarts. A stale or already-reviewed suggestion cannot overwrite
newer progress; refresh or reanalyze before approving. A failed or interrupted
analysis remains visible and creates no reviewable partial suggestions. Retrying the
same request ID does not repeat analysis; editing/submitting a new proposal creates
a new request. Permanent accounts beyond this named pair, post-creation requirement additions/removals, and
semantic routing remain outside scope. Provider-type templates are separate from individual checklists;
template edits do not silently change established checklists.

The checklist shows **Finished**, **Remaining**, **Overdue**, and **Needs review**
counts, with a Monitoring label on each row. Remaining includes uncertain items;
Overdue and Needs review are subsets of Remaining. These synthetic completion
rules cover the five canonical Dentist requirements: Signed offer letter,
Received Hawaii/State NED licenses, Completed drug screening, and Approved insurance
credentialing. Status matching trims whitespace and ignores case without changing
the saved wording. Unrecognized statuses, requirements, or provider types show
Needs review, which refers to the completion rule rather than a pending suggestion.
Unconfigured provider-only additions use the explicit generic status list;
Completed means finished, while Outstanding/Pending/Scheduled/Incomplete remain
unfinished. Known provider/name rules still take precedence, and unfamiliar saved
or proposed values retain Needs review.

Monitoring uses only saved deadlines and the server's Hawaii calendar date
(`Pacific/Honolulu`). A deadline today is due today; an unfinished requirement
with an earlier deadline is Overdue. Finished items have no overdue warning.
An uncertain item with an earlier deadline shows **Deadline passed — needs review**
without increasing the confirmed Overdue count. Appointment dates and proposed
start dates never substitute for deadlines; existing missing deadlines remain unset.

The labeled as-of date describes the loaded snapshot. Loading a provider,
**Refresh data**, and successful analysis/review reload monitoring; there is no
automatic midnight refresh. Pending or rejected proposals and role switches leave
the counts unchanged. A failed immediate refresh after a saved analysis/review/manual edit retains
the whole previous snapshot and explains that saving succeeded. Provider selection,
creation, and **Refresh data** clear the old snapshot before loading a new one, so
a failed load cannot display another provider's checklist. An unavailable initial load
shows no counts and disables submission. Empty saved checklists explicitly show
zero counts and an empty message; no checklist is described as permission to start.

The automated tests establish application behavior with deterministic model output;
they do not measure real-model extraction quality. No tests run against the Neon
application database.
