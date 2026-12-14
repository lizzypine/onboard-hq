# Public demo abuse protection

## Intent and scope

Keep the public synthetic demo freely accessible to strangers while bounding AI
consumption, retained demo data, and automated workspace creation. Preserve the
human-reviewed onboarding workflow in `docs/proposal.md` and the isolation and
temporary-answer boundaries in the existing designs. The user selected Turnstile
with application limits on the existing Cloud Run deployment. This document is a
proposed target for review; it does not authorize implementation, Neon migration,
deployment, or changes to cloud services.

The user reports a $5 project-token AI cap. Treat that as an external protection,
whose enforcement and reset period have not been independently verified. It does
not bound Cloud Run or database charges. Do not change the model, gateway, token,
or routing. Per-session allowances improve fair access; they are not a way to
identify a person, and re-login can obtain a new allowance.

## Approaches

1. **Turnstile and application limits (selected).** Keep the existing `run.app`
   URL; check demo login on the server and use shared PostgreSQL limits. Avoid a
   new load balancer. Rejected requests still reach Cloud Run, so this does not
   provide protection against all traffic floods or a hard infrastructure budget.
2. **Cloud Armor and an external load balancer.** Add filtering before the app,
   with Cloud Run ingress restrictions to prevent default-URL bypass. This adds
   infrastructure, charges, and operational work; defer it for this prototype.
3. **Application limits alone.** Simpler, but scripts can repeatedly create demo
   sessions below the request limits. Not selected because the user wants a bot
   challenge as well as limits.

## Proposed starting limits

The values below are the author's recommendations, not previously agreed user
requirements. Keep them in one validated server policy with these defaults; do
not expose tuning controls in the dashboard. Apply session/workspace restrictions
only to authenticated demo access, independently of the simulated role.

| Resource | Proposed maximum | Meaning |
| --- | --- | --- |
| Retained demo workspaces | 50 total | Includes expired and revoked workspaces until physically deleted |
| Session lifetime | 8 hours | Preserve the existing absolute expiry; no sliding extension |
| AI submissions | 20 per demo workspace | Combined Ask AI and newly claimed update analysis |
| Concurrent AI work | 1 per demo workspace; 4 across demos | Reserve before model or query-embedding calls |
| AI admission rate | 5 per fixed UTC minute per demo workspace | Rejected admissions do not consume the lifetime allowance |
| Providers | 10 per demo workspace | Includes the sample provider and archived providers |
| Assigned requirements | 50 per demo provider | Template rows and provider-only additions combined |
| Provider-only additional requirements | 10 per new provider | Template membership remains unchanged |
| Saved updates | 20 per demo workspace | Includes processing and failed analyses |
| Standalone requirement comments | 100 per demo workspace | Inline edit/review comments remain part of their bounded records |
| Direct checklist edit records | 100 per demo workspace | Includes edits with optional comments |
| Custom status choices | 30 per demo workspace | Scoped and workspace-global choices combined |

Cap demo provider/requirement names at 150 characters and custom status labels at
100 characters. Bound demo update input to 4,000 characters; retain the existing
question and comment limits. Bound all client-supplied text in demo mutations,
including free-text statuses, using these name/status/comment/update categories.
Use a 64 KiB actual streamed-body limit on demo JSON mutations, with the existing
smaller login-body limit extended only for the bounded Turnstile token. Reject
oversize bodies even without Content-Length and before decoding them. Keep these
demo business limits out of the permanent account's request contract.
If a configured template would exceed the demo checklist limit, decline that demo
creation without trimming or changing the template. The reviewed sample fixture
must fit all limits; an incompatible fixture makes demo login unavailable rather
than bypassing admission. At cutover, revoke pre-policy demo sessions and clean up
their workspaces before admitting fresh demos; do not guess usage from incomplete
historical records. Preserve the permanent workspace and its sessions.

Bound extraction output to one suggestion per assigned requirement and a bounded
warning list, with bounded supporting text and messages. Bound model output tokens
for demo calls, preserving complete structured/citation validation; truncation is
a visible failure, never partially approved output. The builder selects a tested
token ceiling that accommodates the bounded evidence contracts. Existing explicit
generation-call limits remain; one admission is a user submission, not necessarily
one upstream request. Include query embeddings under the same admission.

Saved reviews have at most one terminal decision per suggestion and therefore
remain available at the AI/update/comment limits. Optional comments on reviews and
edits retain the existing 2,000-character limit. No-op operations must not mint
unbounded audit records. Archive/restore changes no checklist membership and must
not free provider capacity. Bound all derived snapshots and suggestions through
the input, provider/checklist, update, and extraction-output limits above.

## Turnstile at demo login

Use a managed Turnstile widget for the exact shared `demo` username on the existing
login form. Keep the common personal/demo form, password toggle, and visual
identity. Render or reveal the widget when demo is selected; personal login must
remain usable without Turnstile. Switching username, expiry, successful submission,
or a failed login clears the old token. Explain verification failure accessibly,
allow an explicit retry, and do not store tokens or credentials in browser storage.

Configure the public site key and private verification secret through environment
configuration. Register only the exact production hostname
`onboard-hq-338091546888.us-west1.run.app`, with a distinct test configuration.
Production demo login fails closed when challenge configuration is missing or
invalid; owner login stays available. Local/test bypass is explicit and restricted
to development, following the existing production fail-closed configuration rules.

On the server, retain same-origin checks, the bounded login body, and existing
shared all/demo/owner login-attempt buckets. Reserve the login attempt before
external verification or password hashing. For exact demo requests, require a
bounded token and call Siteverify with a short timeout and no automatic retry.
Check success, the expected hostname, and action `demo_login`, then check the demo
password. Never create a workspace or session until all checks pass. A direct HTTP
client cannot bypass the challenge by omitting JavaScript, supplying a role, or
claiming to be the owner. Non-demo credentials still undergo owner verification.

Use Cloudflare's documented single-use, expiring token contract; also serialize
accepted token claims with an expiring digest-only replay guard, because remote
reuse detection is eventually consistent. Reserve that claim only after a valid
verification, before workspace creation, and enforce one admission atomically.
Keep at most the bounded successful-login rate times the token-validity period,
prune expired digests, and never persist raw tokens. Losing a response requires a
fresh challenge, not an automatic login replay. Missing/invalid verification is a
generic client error; dependency outage is a generic temporary-unavailable error.
Do not log credentials, challenge tokens, full Siteverify responses, or visitor IPs.

Turnstile is an abuse signal, not proof of a unique human. It does not replace
authorization, quotas, shared capacity checks, or the existing role simulation.
There is no new IP-based limiter in this slice: establishing trustworthy proxy IP
provenance and handling shared networks would need a separate design.

## Shared admission and persistence

Add an aggregate demo-usage row per demo workspace, with a cascading foreign key,
checked nonnegative counters, a minute bucket, and bounded AI lease metadata.
Maintain a singleton demo-control row with enabled state and a generation. Capture
the current generation in demo sessions; permanent sessions have none. Add only
the bounded aggregate global counters/lease slots and digest replay guard required
for admission. Name concrete tables/columns and migration constraints in the plan.

These are operational counters, not question records: do not store question text,
answers, question UUIDs, plans, evidence captures, candidates, citations, or
question-to-counter associations. No question history/recovery GET route, browser
question persistence, answer cache, or replay. A single aggregate lease generation
may distinguish a release from an older request; it is server-only, temporary
admission state and cannot retrieve an answer. Four fixed global lease slots bound
concurrency without creating one durable row per question. Licensing corpus rows
and permanent records are outside demo usage accounting.

Serialize capacity count plus workspace creation across app instances, inside
atomic login. Count all physically retained demo workspaces; reject a full demo
with 503 and a short Retry-After, without evicting an active visitor. Replacement
login can reuse its own workspace slot only if that old demo is removed in the
same committed transaction. Initialization failure rolls everything back.

Serialize each workspace's count checks and writes in the caller's transaction.
Resolve existing retry receipts and compare immutable input before enforcing new
write limits. A coherent retry of an already saved operation still works at the
limit and consumes no capacity; a changed retry remains a conflict. Validate
authorization, provider scope, active state, and expected versions as today. Count
checks, audit inserts, optional comments, and checklist mutations remain atomic.
Review decisions retain their existing terminal conflict behavior.

AI admission increments the lifetime and minute counters and reserves workspace
and global slots atomically. No database lease or transaction spans external calls.
After admission, failures count against the allowance; do not offer free retries
that can be used to run up costs. Invalid, busy, rate-limited, or exhausted requests
never reach the model. Saved-update receipt lookup precedes admission, so retries
do not repeat extraction. A new update's capacity reservation, saved claim, captured
snapshot, and AI admission commit together, or all roll back. Ask AI admits only
after basic request/provider validation and before any outbound work; closing its
view cancels work as today without persisting an answer.

Use expiring, owner-checked leases so process crashes cannot leave AI slots stuck.
Bound an admitted demo AI operation to 90 seconds including all upstream stages;
lease expiry is 120 seconds. Release only the exact reserved lease generation in
finally/cancellation cleanup, never a replacement's slot. Expired leases can be
reclaimed atomically. Do not start replacement work before expiry; propagate
cancellation and bound client timeouts. These bounds limit accepted application
work, not a promise that an external provider stops billing immediately.

Use a documented consistent lock order incorporating demo control/admission,
workspace access and quota, existing retry/provider locks, and lease slots. Check
session generation on all protected operations and streaming publication. Revoking
while a request is in flight prevents subsequent publication or commits through
the existing access validation boundary. Race tests must cover login/revoke,
capacity/replacement, concurrent writes, and stale lease release. Do not replace
existing owner/workspace locking with a second incompatible scheme.

## Visible behavior

Return 429 for demo AI rate, concurrency, or lifetime limits and write-capacity
limits; distinguish them with bounded allowlisted codes. Send Retry-After only
for limits with a known retry time. Show a plain explanation such as “This demo
session has used its 20 AI requests. You can still view and review saved work.”
Do not silently sign out, erase drafts, repeat calls, or claim an unsaved edit was
saved. Busy/minute-limit feedback may invite an explicit retry; lifetime-limit
feedback must not promise that waiting resets the allowance. Keep frozen mutation
retry identities and reconciliation behavior intact, including capacity rejection.
A complete, correlated admission-denial response confirms that no new write was
made: preserve editable input and show the limit. A transport failure or uncertain
response retains the frozen attempt and uses existing read-only reconciliation;
never thaw or discard an unconfirmed attempt merely because capacity is now full.

Generic unified Ask AI failures say “Ask AI is temporarily unavailable. Please
try again in a minute.” Keep the current question available for an explicit retry
while its view stays open. Do not name database warm-up without a confirmed cause
or automatically replay the question.

No new quota dashboard, registrations, email verification, invitations, reminders,
or recurring bot challenges during normal checklist work. A fresh demo login needs
a fresh challenge. Personal-account operations retain existing behavior and never
consume demo allowances or demo global AI slots.

## Reliable cleanup and emergency revocation

Keep opportunistic startup/background cleanup, but do not rely on an in-process
timer for Cloud Run. Add a CLI mode that drains bounded batches under a total
deadline, suitable for a Cloud Run Job invoked every five minutes by Cloud
Scheduler. Use existing PostgreSQL expiry and workspace deletion rules and
nonblocking locks. Process at most 100 workspaces per job with a 60-second deadline;
retry remaining work on the next invocation and report bounded aggregate backlog
counts. More than one invoker is safe. Delete expired replay digests and usage rows
with their workspace; permanent data and shared source material are preserved.
The retained-workspace cap bounds backlog even if scheduling is unavailable.

Provide a private operator CLI to disable demo admission and increment the shared
demo generation atomically. Every current demo session becomes invalid across all
instances; active answer streams stop through existing revocation checks. The
cleanup job also deletes revoked-generation demo workspaces in bounded batches.
Re-enabling permits only fresh logins and never revives old sessions. Commands
report aggregate outcomes without tokens or workspace contents. No public endpoint
or simulated Manager control can operate this switch. Password rotation alone
continues to affect only new authentication; use the CLI for full revocation.

## Operational setup and boundaries

Implementation includes a reviewed runbook/job configuration for Turnstile setup,
its environment keys, migration/cutover order, cleanup invocation, revocation and
re-enable, and monitoring. Cloud Scheduler/Job access uses a dedicated service
account and least privilege; no public cleanup HTTP route or secrets in job args.
Use the existing environment/secret delivery mechanism without exporting secrets
into checked-in YAML or command output. Deploy compatible schema and code together;
old revisions must not remain an unprotected alternate traffic path.

Metrics/logs use allowlisted categories and aggregate counts: challenge failures,
admission denials, retained/expired demos, cleanup failures, and lease saturation.
No question/update/comment content, usernames, passwords, raw tokens, IP addresses,
or full remote error payloads. Review Cloud Run's maximum-instance configuration
to constrain scaling; it is not a hard dollar cap. No cloud changes are performed
as part of drafting or approving this design. Turnstile setup, job scheduling, and
production deployment belong to the implementation rollout, after the changes
are concrete and reviewable. Applying migrations to Neon requires separate
authorization under the existing project rules.

## Verification and builder choices

Automated unit, disposable-PostgreSQL integration, and real-browser tests use mocked
Siteverify and TestModel with real model requests disabled. Cover invalid/missing,
wrong-host/action, expired/replayed and unavailable challenges; owner independence;
exact quota boundaries and no outbound work when denied; concurrency across pools;
retry correctness at capacity; archived-provider counting; all comment/edit paths;
body/text/output bounds; expiry/backlog and cleanup races; revocation and stream
cancellation; lease crash recovery; and unchanged temporary-question behavior.
Run ruff, mypy, and the full local test suite and required CI checks.

The builder may choose internal module names, SQL lock implementation, token ceiling,
and exact accessible layout within these contracts. Split policy, external
verification, admission repositories, transport wiring, and operator commands by
responsibility. Update AGENTS.md's Layout for implemented responsibility changes.
Keep `docs/proposal.md` unchanged. Update the **Public demo abuse protection**
section of `docs/database-design.md` as target becomes implemented; a design or
generated snapshot is not evidence that Neon was migrated.

## Sources

- [Turnstile setup](https://developers.cloudflare.com/turnstile/get-started/)
- [Turnstile server validation and token semantics](https://developers.cloudflare.com/turnstile/get-started/server-side-validation/)
- [Turnstile hostname management](https://developers.cloudflare.com/turnstile/additional-configuration/hostname-management/)
- [Cloud Run background CPU behavior](https://docs.cloud.google.com/run/docs/tips/general)
- [Cloud Run ingress and default-URL bypass](https://docs.cloud.google.com/run/docs/securing/ingress)
- [OWASP resource-consumption controls](https://api-security.owasp.org/editions/2023/en/0xa4-unrestricted-resource-consumption/)
