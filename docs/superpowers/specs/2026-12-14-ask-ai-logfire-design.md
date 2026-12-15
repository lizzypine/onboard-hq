# Ask AI inspection in Logfire

## Intent and scope

Make Ask AI requests inspectable in the existing US Logfire project
`elizabethpine4/onboard-hq`, so an operator can follow a question through planning,
retrieval, model generation, validation, and delivery. This supports the reviewed,
evidence-backed answers in `docs/proposal.md`; that proposal stays unchanged.

The user chose full content inspection, including public demo requests, over
metadata-only traces and an isolated content-capture debugging mode. Capture
questions, actual model instructions and inputs, retrieved evidence sent to the
model, model responses (including rejected structured responses when available),
validation details, and the checked answers returned by the application. Include
model identity, reported token usage, stage durations, outcomes and cancellation.
This exposes the observable calls and responses, not private model reasoning.

## Approaches

- Metadata-only tracing preserves the former diagnostic policy but cannot show
  the generated content behind intermittent validation failures.
- Content capture confined to explicit synthetic debugging requests limits
  retention, but does not meet the user's request to inspect all Ask AI activity.
- Full Ask AI content tracing is the selected approach. Use Pydantic AI's native
  instrumentation for the question agents and focused application spans for the
  request and stages. Avoid broad HTTP, database, authentication, browser or
  extraction-agent instrumentation; those collect unrelated data.

## Retention and security boundaries

This design supersedes the content-exclusion rule in the December 4 and December
6 Ask AI diagnostic designs **only for explicitly enabled Logfire Ask AI
telemetry**. Ordinary application logs retain their existing bounded diagnostic
format. The dashboard still clears questions on close, provider change and reload.
No new question-owned database writes, browser storage, history, replay, source
publication or schema changes are introduced. Update agent guidance and
`docs/database-design.md` under **Temporary questions and legacy citation
relations** to distinguish temporary application state from retained external
diagnostics.

Question and answer copies in Logfire follow that project's configured retention
and access controls. Do not promise deletion when the dialog closes or when a
demo workspace expires, and do not change the project's retention or membership
as part of instrumentation. Document that the selected configuration retains
public demo content. Keep synthetic-data restrictions and show a concise Ask AI
notice that questions and responses are retained for debugging in Logfire.

Never collect application secrets, password values, authentication cookies,
authorization headers, connection strings or login requests. Keep SDK scrubbing
enabled and test credential exclusion. Arbitrary application, database and HTTP
exception payloads remain excluded; preserve allowlisted failure categories and
codes and record structured answer-validation details without credential-bearing
transport payloads. Content explicitly typed into a question is within the
approved capture scope; scrubbing is not a guarantee against every sensitive
value someone might type.

## Application wiring

Add the compatible Logfire SDK using uv and configure it once at application
startup, with stable service name `onboard-hq`. Enable export explicitly through
deployment configuration, use the confirmed US endpoint, and read the send-only
credential through `LOGFIRE_TOKEN`. Missing credentials must leave the app usable
without network export; tests must never inherit a live exporter.

Instrument only the licensing, planning and progress-answer agents, with content
capture enabled. Give them stable names. Place the request span around actual
answer production, including NDJSON producer execution, rather than just creation
of a StreamingResponse. Connect retrieval/embedding, validation and final answer
events to that same trace. Record available partial or rejected model output
without claiming that a failed or cancelled stream completed. Keep question and
answer payloads off span names and searchable identity fields.

SDK defaults, cancellation, streaming, exporter flush and local test helpers may
be settled during implementation. Preserve model routing, retries, token limits,
demo accounting, session authority, exact citation checks and public failure
responses. Telemetry failures must not fail an otherwise successful Ask AI call.

Keep native exception payloads out of SDK events; safe types and bounded validation
details are sufficient alongside separately captured model responses. Export
through one fixed OTLP destination after SDK scrubbing and a final credential/key
redaction boundary; disable SDK automatic exporters and reject ambiguous endpoint
or token configuration. Flush after normal terminal delivery and outside demo
admission deadlines, with bounded cancellation cleanup, so slow export cannot
turn a checked answer into a timeout. Use the public OpenTelemetry exporter
interfaces while retaining the Logfire SDK's native span and agent data format.

## Credentials and rollout

Reuse the wizard's existing ignored local credential; never print or commit it.
Production uses a separately managed send-only credential in Google Secret
Manager, supplied to the Cloud Run service as `LOGFIRE_TOKEN`. Document the exact
configuration and rollback. Prepare deployment changes for review; production
secret/IAM/revision changes require approval of their concrete scope. This work
does not authorize the separately pending demo cleanup Scheduler/IAM setup.

## Verification

Use an in-memory exporter and TestModel with real model requests disabled to
verify successful and rejected structured answers, planner and answer-call
linkage, retrieval, JSON and NDJSON delivery, cancellation and credential
exclusion. Keep automated telemetry offline and use only disposable local
PostgreSQL. Check that ordinary diagnostics and question-owned row counts remain
unchanged. Run Ruff, mypy, the full local test suite and PR CI.

Exercise the actual local application with synthetic data and TestModel, then
query fresh telemetry in the exact project for `service.name=onboard-hq` and the
exercised request. Verify content and parent/child relationships before claiming
ingestion works. No additional paid model reproduction is authorized by this
design. A production end-to-end check follows the separately approved deployment.
