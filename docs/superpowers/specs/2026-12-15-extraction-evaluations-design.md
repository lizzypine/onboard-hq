# Controlled extraction evaluations

## Intent and scope

Complete the final project's evaluation work using the 15 existing, unblocked
extraction cases in `evals/extraction.json`. Measure real extraction quality,
compare one prompt change, and compare the fixed judge's decisions with actual
human decisions. Keep `docs/proposal.md` unchanged. This extends the earlier
dataset-only design with an explicitly invoked evaluation runner; it does not
turn evaluation calls into automated tests or change deployed model behavior.

The user selected extraction rather than mixed extraction/Ask AI or Ask AI only.
Extraction has 15 directly proposal-derived cases and needs no licensing-source
publication. Mixed evaluation would also require reviewed retrieval/source
adapters and would obscure this first controlled comparison. Ask AI progress
quality remains a separate evaluation scope.

The user reports that Steve reviewed the synthetic examples and requested a way
to ask where someone is with onboarding for a quick status update. Record that
specific workflow feedback and its provenance. No additional reviewer credentials,
date, message-level realism confirmation, or suggested wording changes have been
provided. Do not claim those were verified. Prepare a review sheet showing the
inputs, proposal origins, expected results, and outstanding realism questions.

## Dataset and expected results

Freeze the selected case IDs, original dataset version/checksum, provider context,
original update, expected suggestions, date components, normalized dates, warnings,
and prohibited claims before either run. Keep the two-provider case blocked; do
not implement or invent its expected behavior. Check all selected requests against
production Pydantic contracts. Review expected results against the proposal's
sample/acceptance cases and approved incomplete-date policy, recording the checks
and unresolved issues. Preserve the dataset's draft review status unless an actual
review supports changing it.

Dataset checks establish internal consistency. Steve's reported workflow feedback
and any later message-level review are distinct evidence about realism.

## Runner and isolation

Use Pydantic Evals Cases, Dataset, evaluators and reports in a separate `evals/`
CLI. Add the matching `pydantic-evals` development dependency, keeping production
dependencies and gateway routing unchanged. Invoke the extraction and deterministic
date/scope processing directly; preserve raw structured extraction and normalized
results from the same generation. Do not call the persistence HTTP endpoint.

The extraction path needs no database. The runner must neither connect to Neon nor
create application accounts, provider records, updates or approvals. If a later
evaluation needs persistence, it requires its own isolated synthetic database and
design; it is outside this slice. Automated tests inject TestModel and in-memory
telemetry sinks with real requests disabled, retaining existing test guards.

Provide offline validation and replay/report commands that make no model/export
calls. Live generation and judging require an explicit CLI operation, never
pytest, CI, app startup, scheduled execution, or automatic retries/replay.

## Scoring

A deterministic evaluator checks inspectable facts: the exact scoped suggestion
set, duplicates/unsupported additions, exact supporting-text provenance, stated
date components, normalized dates and confirmation requirements, and required
warning categories. Check status values through documented, bounded semantic
aliases; flag unfamiliar wording for review rather than silently treating it as
equivalent. Keep each check/reason visible. This bounded check is not proof of
complete semantic correctness.

A fixed, separately identified LLM judge scores correctness, completeness,
evidence, and outcome using the existing 0/1/2 anchors, plus hard-failure flags
and reasons. Give it the same original context, expected results, raw/normalized
response, warnings and rubric in both runs. A single structured judge response
per successful case keeps the call count bounded. An evaluation response passes
only when the deterministic checks pass, all four judge scores are 2 and no hard
failure is reported. Report deterministic, judge and combined results separately.

Timeouts, unavailable models, malformed output or evaluator failure are execution
failures, never correct abstentions or ordinary failed answers. Keep attempted,
graded, failed, execution-failed, blocked and not-run counts distinct. An empty
denominator is undefined. Do not use the judge as human ground truth.

## Controlled baseline and prompt variant

Builder proposal: use the configured `gpt-6-luna` model for extraction and the
judge, with identities/settings recorded separately. Using the same model for the
judge can introduce correlated errors; disclose this and assess actual human
agreement. Keep the judge, settings and rubric fixed across both runs.

The baseline uses the current `app.agent.INSTRUCTIONS`. Change only the extraction
instructions for the second run by appending this fixed block:

> Preserve the latest explicitly reported state. A correction supersedes an
> earlier value for the same requirement; keep only the corrected current proposal.
> Returned or missing-information states remain unfinished. Submission is not
> approval. Quote the text establishing the proposal, and never report that it
> was saved.

This is an evaluation-only prompt; it is not applied to the deployed app. Freeze
the complete prompts and hashes before generating either run. Do not tune the
variant after looking at baseline answers. Use the same case order, context,
date-processing implementation, model, reasoning setting, token ceilings, judge
rubric and repetition count. The prompt text is the sole intended changed factor;
model outputs remain stochastic, so this is not a causal certainty claim.

Builder proposal: one repetition of each of 15 cases per run, at most one
generation and one judge request per case: at most 60 model calls total. Disable
SDK and structured-output retries, bound per-request time/output, and count every
attempt. Skip judging when extraction fails. Record configured versus effective
settings and actual usage/cost where available; do not invent prices. Additional
repetitions or changed models are separate experiments, not silent retries.

## Records, Logfire and retention

Retain baseline and variant in distinct immutable run directories under the
private, ignored `.superpowers/evaluations/` in the primary checkout, independent
of disposable worktree cleanup. Use restrictive directory/file permissions.
Keep raw outputs out of Git. Record run/experiment IDs, UTC times, app commit,
dependency versions, dataset/selection/prompt/rubric checksums, settings, request
counts, usage, duration, execution failures and exact response artifacts. Refuse
to overwrite a run. Freeze snapshots so later edits cannot change its evidence.

The user's request includes Logfire traces for the evaluation. This narrowly
extends the earlier evaluation dataset's no-export boundary for these synthetic
evaluation operations only. Use the existing approved US Logfire destination and
credential-redaction/export boundary, with run/case/variant correlation and
generation/judge spans. Never export credentials, login data, URLs containing
credentials or native exception payloads. Do not widen app telemetry or change
production secrets/IAM/revisions. Local private Logfire credentials exist; verify
usable configuration without exposing the token. Store trace IDs/links and verify
ingestion; a flush alone does not establish ingestion. Export problems must be
visible and must not trigger another generation.

## Human comparison and final documentation

After responses are frozen, prepare a blinded scoring sheet and a separate
run/case mapping. Let an actual human assess the outputs using the same anchored
rubric before showing judge verdicts. Record the human's identity/role and supplied
decisions, agreements/disagreements, false passes and false failures. Steve's
review of sample inputs does not substitute for output judgments. Never invent
human scores or a judge-error example; report none observed when appropriate.

Create `docs/EVALUATIONS.md` with the selected cases, expected-result checks,
reported realism review and its limits, baseline settings, changed factor, both
run identities/settings/results, failures and lessons, trace links, and a
standalone comparison chart. Include human agreement/error examples when actual
judgments arrive. Until then, show human comparison as pending and provide the
review sheet; do not claim requirement 7 complete.

## Verification and delivery

Offline tests exercise real deterministic checks, malformed/missing outputs,
call-budget enforcement, isolation, frozen comparison manifests, credential-safe
telemetry, artifact retention and actual human-label comparison using synthetic
fixtures. They are engineering checks, not live quality scores. Run Ruff, mypy,
the complete guarded test suite and PR CI. Open a separate PR, with exactly one
code-verified change diagram and observed results. Do not merge it. Identify any
remaining human review explicitly.
