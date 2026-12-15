# Ask AI Logfire operations

## Capture and inspection

The approved configuration captures Ask AI content from demo and permanent-owner
requests in `elizabethpine4/onboard-hq` at `https://logfire-us.pydantic.dev`, under
service `onboard-hq`. Filter the Live view to **Ask AI request** and expand the
planning, retrieval, generation, validation and finalization spans. Agent names
are `ask_ai_planner`, `ask_ai_licensing` and `ask_ai_progress`. Inspect rejected
model responses and `ask_ai.failures` for structured validation field locations,
types and existing diagnostic reason codes. Token counts are those reported by
the model provider; absent usage is not an estimate of zero cost.

Questions, evidence, model responses and checked answers are retained by Logfire's
existing project settings. Closing the dialog or cleaning up a demo workspace
does not delete that external copy. Project membership and retention settings
are not changed by this rollout. Use synthetic information only.

The SDK keeps its default scrubbing plus configured credential-value redaction.
Exact domain words `credentialing`, `authority` and `authoritative`, and the public
source-publisher field `authority`, are permitted to avoid hiding reviewed
evidence. Other matches, credential fields, authorization values and configured
secret values remain scrubbed. Native exception recording is disabled: retain safe
error types and bounded validation fields/codes rather than upstream exception
inputs or traceback data. A final export boundary redacts normalized credential
values, parsed PostgreSQL passwords and structured JSON keys, including SDK scrub
metadata. Transport error bodies stay out of ordinary logs.
Native FastAPI telemetry is disabled so adding the global provider cannot collect
login or unrelated route data. Other agents and HTTP/database clients remain
uninstrumented.

Accepted request traces receive a bounded flush after normal terminal delivery,
outside the demo admission deadline, with bounded cleanup after cancellation or
failure. This preserves Cloud Run's active request CPU window without turning a
completed answer into an export-related timeout. Export or configuration failure
must not fail Ask AI. Interrupted work is recorded as cancelled/failed, rather than
as a checked completed answer. A completed computation is not proof that a client
received its last network frame.

The SDK's automatic network exporters are disabled. One standard OTLP trace
exporter sends only to `https://logfire-us.pydantic.dev/v1/traces`, after SDK
scrubbing and final redaction. Inherited OTLP endpoint variables and multiple write
tokens disable capture instead of adding a destination. The checked local project
file is pinned rather than following an ambient data-directory override. Tests
replace the final network sink with an in-memory exporter and remove inherited
OpenTelemetry exporter settings.

## Production rollout proposed for approval

The code/PR and the following cloud changes are separately reviewable. Never
merge the PR as an agent. Wait for the reviewed code to be merged and its build
to be deployed before enabling capture.

Verified target:

- Google Cloud project: `poetic-shell-516607-c4` (number `338091546888`).
- Cloud Run service: `onboard-hq`, region `us-west1`.
- Existing runtime identity: `338091546888-compute@developer.gserviceaccount.com`.
- Proposed new Secret Manager secret: `LOGFIRE_TOKEN`, automatic replication,
  containing a separate send-only token for `elizabethpine4/onboard-hq` (US).
- Proposed new permission: `roles/secretmanager.secretAccessor` for that runtime
  identity on this new secret only. No new service account or project-wide grant.
- Proposed service configuration: `LOGFIRE_ENABLED=true` and
  `LOGFIRE_TOKEN` referencing the newly created numeric secret version. Create a
  new revision of the already reviewed/deployed image; preserve all other
  environment variables, secrets, traffic settings and service configuration.

Before execution, re-read the service/revision and secret metadata. Confirm the
immutable image belongs to the approved merged source, the runtime identity still
matches, and the proposed secret does not unexpectedly exist. Stop to reconcile
any mismatch; never overwrite an unrelated token or deploy an older image.

Use the authenticated release-matched Logfire CLI with explicit `--region us`
and `--org elizabethpine4`. Validate the prepared local project's non-secret
metadata and reuse its identity. Only when production credential creation is
approved, call `token write --data-dir <prepared-project-directory>` through a
process API with captured stdout. The output is a raw secret even in JSON mode.
Transfer it directly to `gcloud secrets versions add LOGFIRE_TOKEN --data-file=-`
through stdin. Never display it, put it in arguments/history, save it in a PR or
temporary script, or ask someone to paste it into chat. Disable Google CLI file
logging for this private transfer. Keep the local development token separate.

After approval, the Google Cloud actions are:

1. Create only `LOGFIRE_TOKEN` and add its first payload version privately.
2. Grant the existing runtime identity access to only that secret.
3. Update `onboard-hq` with `--update-env-vars=LOGFIRE_ENABLED=true` and
   `--update-secrets=LOGFIRE_TOKEN=LOGFIRE_TOKEN:<numeric-version>` in `us-west1`.
4. Verify readiness, unchanged image/runtime identity/other configuration, and
   traffic reaching the new revision. Check `/login` without logging credentials.
5. Have a user submit an ordinary synthetic Ask AI question, then query a fresh
   trace in the exact Logfire project. Assistant-triggered paid reproductions need
   separate authorization. A flush or ready revision alone is not proof of app
   telemetry ingestion.

This does not authorize database migrations, source ingestion, demo account
revocation, cleanup jobs, Scheduler, logging exclusions, new accounts or broader
cloud access.

## Rollback

Set `LOGFIRE_ENABLED=false` on a new Cloud Run revision of the same approved
image. This stops future Ask AI collection while preserving the app's current
security behavior. Existing ingested records follow the project's retention.
Removing the secret reference/grant or revoking the separate production token is
a distinct credential-cleanup operation; inspect the active configuration first.

## Verification boundaries

Automated tests use the SDK's in-memory exporter, TestModel with real model
requests disabled, and disposable local PostgreSQL. They send no telemetry to the
real project. The separately authorized setup check runs the actual local HTTP
application with synthetic records and TestModel, exports its trace, and queries
fresh request/model spans in the exact project. It uses no paid model calls or
production database and creates no question-owned database rows. It proves local
instrumentation and ingestion, not that the production rollout has occurred or
that a real model's answer quality is correct.
