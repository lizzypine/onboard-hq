# Ask AI answer validation diagnostics

The question “Which DEA forms are used?” sometimes returns Service unavailable
with `error=InvalidAnswer reason=unspecified`. The retained log cannot identify
which validation rule rejected that answer. This change makes the rejection
diagnosable; it does not establish or repair the cause of that production answer.
It supports the evidence-backed answers in `docs/proposal.md`, which stays unchanged.

## Approach

Extend the existing exact-message allowlist pattern to known internal
`InvalidAnswer` messages. Give each existing rejection message a distinct fixed
reason label, including citation selection/quote/span failures, outcome consistency,
and progress/handoff evidence checks. Messages that already combine conditions
keep one reason for that existing check. Unknown messages and non-string arguments
remain `unspecified`. Existing embedding reasons keep their labels.

This is smaller than introducing exception codes throughout the business rules
and avoids recording generated payloads, raw exceptions or tracebacks. Logging
answer content would violate the existing diagnostic privacy constraints.

## Boundaries and verification

Only server diagnostic reasons change. Preserve the existing stage/category,
bounded cause inspection, HTTP/SQLSTATE checks, public responses, citation rules,
model gateway, request limits and no-retry behavior. No questions, provider IDs,
source text, credentials, URLs, model payloads or arbitrary exception messages
enter logs. No database changes, question retention or production operations.
The diagnostics extension supplements `2026-12-04-ask-ai-diagnostics-design.md`.

Use real validators with synthetic evidence to prove distinguishable rejection
reasons and payload exclusion. Exercise the DEA question through JSON and NDJSON
with `TestModel`, a disposable PostgreSQL database and real model requests disabled:
a valid abstention completes as `cannot_answer`, while an invalid generated answer
keeps the generic unavailable response and emits only the fixed rejection label.
Run Ruff, mypy, the full local test suite and PR CI. After review, merge and
redeployment by the user, reproduce the question once and inspect its reason.
