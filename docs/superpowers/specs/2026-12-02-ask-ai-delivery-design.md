# Ask AI delivery and requirement dialog dismissal

## Intent and boundaries

Address the reported Ask AI outage, show checked answer content sooner, remove
question-capture wording, identify AI-generated results, and allow outside clicks
to dismiss the requirement editor. Preserve the original proposal in
`docs/proposal.md` and the temporary-question boundary in
`2026-12-01-dashboard-simplification-design.md`.

Questions, answers, stream events, request identifiers, and evidence remain
request-local. No database migration, Neon write, question history, browser
question storage, model routing change, or automatic request replay is required.

## Approaches

- **Validated sections, recommended:** send useful sections after evidence
  validation, with a final response after the existing freshness checks. This
  preserves exact citations and avoids showing unchecked model output. The user
  selected showing each validated part as soon as ready.
- **Raw token previews:** lowest apparent latency, but text can arrive before its
  citations and qualifications. The user chose validated sections instead.
- **Animate a completed answer:** preserves final validation but does not reduce
  the wait for useful information, so it does not meet the request.

Use the existing FastAPI/Pydantic AI stack and generation gateway. The particular
stream framing and module boundaries are implementation choices, not additional
product decisions.

## Ask AI failure

Gateway configuration is read from the process environment. Recreate a local
Docker container using `.env` to apply a changed URL; restarting an existing
container retains its old environment. Verify connectivity and actual question
completion separately from the deterministic test suite.

Restore and manually verify gateway connectivity when possible. Do not replace
the model or gateway, disable certificate verification, change the computer's
network configuration, or extend timeouts to hide this failure. Distinguish
connection/timeout failures from invalid evidence in bounded diagnostics containing
only the stage and error category. Never log question text, prompts, answers,
credentials, or evidence. Keep failures safe and allow an explicit new question.

## Answer delivery

Keep the existing JSON POST contract for existing callers. Add an opt-in streaming
response for the dashboard, with explicit correlated section, completion, and
failure events. The route owns HTTP framing; orchestration owns generation and
validation; the browser owns incremental presentation.

Question planning remains one complete structured call. For onboarding and mixed
questions, the server can construct and cite the checklist overview as soon as
planning selects that scope, before the evidence-selection call completes.
Responsibility and handoff claims still require the full existing quote checks.
Treat the full licensing draft as one policy section, validate all citation
spans and outcome rules, then publish it before final freshness checks. Even a
supported answer can place an exemption or effective-period restriction in a
later claim; span checks alone cannot establish that a prefix stands on its own.
This conservatively delays policy text until generation completes, while the
constructed onboarding overview can appear earlier. Do not expose partial JSON,
unfinished quotations, model reasoning, or separate an exception from its rule.

Streamed content is an answer in progress until finalization. Show that state
explicitly and retain the existing current-progress/current-guidance warnings
after final freshness checks. On failure or disconnection, remove unfinished
answer content and explain that the answer could not be completed. Never leave
a partial answer presented as a completed supported answer. Preserve the maximum
of two unified generation calls, no automatic model retries, and release database
connections before outbound calls and while awaiting the client.

Keep the waiting indicator until the first section arrives, then indicate that
the answer is still being completed. Closing or changing provider aborts the
browser request, clears all question content, and ignores any late events.
Reopening never replays or recovers the request. A second submit cannot mix events
with the first. Reuse safe text DOM rendering for every section and citation.

## Copy and AI attribution

Place **AI-generated answer** at the start of every delivered Ask AI result and
streamed section view. Do not depend on an optional model-name field to show it.
Failures use clear failure wording instead of an answer badge.

Remove **Question captured**. Label onboarding evidence time **Onboarding records
as of** and label the terminal response time **Answered** using `completed_at`.
An in-memory evidence timestamp does not mean that a question was saved. Remove
remaining user-facing suggestions that questions or answers are retained.

## Requirement dialog

A pointer click on the backdrop outside the requirement dialog requests the same
close action as X, Cancel, and Escape. Clicks within the dialog, including padding,
and drags beginning inside it must not close it. Preserve existing unsaved-edit
confirmation, frozen-save protection, mounted comment/editor state, and focus
restoration. Apply the behavior to the existing requirement/history dialog only.

## Verification

Use TestModel with real requests disabled in all automated layers and disposable
local PostgreSQL only. Cover checked sections arriving before generation finishes,
invalid/unfinished citation withholding, supported policies with later exemptions,
final freshness warnings, actual ASGI disconnects during idle work/blocked sends, failed and
interrupted streams, no question-owned writes/storage/recovery, duplicate-submit
protection, and close/reopen/provider isolation. Browser tests cover AI attribution,
replacement timestamps, outside-click closing, inside clicks and drags, unsaved
confirmation cancellation/acceptance, frozen saves, comments, and focus restoration.

Run Ruff, mypy, and the full pytest suite, then open a pull request with the
required verified change diagram and watch CI. Report gateway connectivity and
manual real-model verification separately from deterministic test results.
