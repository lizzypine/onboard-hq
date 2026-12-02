# Dashboard simplification and temporary Ask AI answers

## Intent

Reduce redundant controls and initially visible detail. Distinguish the simulated
Manager role at a glance. Remove visible question history and stop database
retention of new Ask AI questions and answers. Keep `docs/proposal.md` unchanged.

This design changes the requirement-dialog presentation and the question-retention
requirements in the licensing and unified Ask AI designs. It does not change
onboarding update, suggestion, checklist edit, review, or comment retention.

## Approaches

Use request-only answer generation: capture evidence in memory, return the cited
answer in the POST response, and discard the server's question context when that
request finishes. The browser displays one current answer until the dialog closes,
the provider changes, or the page reloads. This is the recommended approach.

A temporary server cache would permit recovery but still retain questions and
answers beyond their requests. Removing only the history UI would continue the
database retention the user explicitly asked to stop. Neither meets the requested
behavior as directly as request-only generation.

Use native disclosure controls for the two collapsible areas. Custom accordion
controls would duplicate keyboard and expanded-state behavior already provided
by the browser. Use a pale amber page background and a textual Manager mode badge
for the role distinction; the tint and badge are proposed design choices.

## Dashboard and requirement dialog

- Remove the Manager Edit button and its Action column from saved requirement
  rows. Opening a requirement continues to mount the existing shared editor in
  the dialog. Preserve guarded row clicks, keyboard access, unsaved drafts,
  version checks, comment behavior, and frozen save recovery.
- Put the requirement dialog's Update history in a native `details` disclosure
  beneath the form. It starts closed on every dialog opening and when selecting
  another requirement. Refresh history and the scoped history entries belong
  inside the disclosure. In the separate All update history view, show saved
  activity directly so its explicit entry point remains useful.
- Keep saved update evidence, suggestions, independent review decisions, comments,
  and immutable edit history intact. Collapsing history changes presentation only.
- Put Manage licensing guidance in a native disclosure that starts closed on page
  load and whenever Manager mode is entered. Preserve Manager-only visibility,
  source review/publication, explicit operation checks, and source-dialog focus.
  Collapsing the catalog must not discard a source operation or replay a write.
- Use the exact update placeholder **Enter an onboarding update**. Retain the
  prototype's synthetic-data notice and restrictions.
- Use a pale amber background around the existing white content cards in Manager
  mode, with a visible **Manager mode** badge beside the role controls. Restore
  the existing background in Non-manager mode. Follow the accepted role selection,
  including a role change rejected because of an unsaved comment. Keep status,
  warning, checklist, and dialog colors readable and semantically distinct.

## Ask AI lifecycle and contracts

- Remove Question history, history loading, historical-answer selection, saved
  question reconciliation, and Check for answer controls.
- Keep provider-scoped licensing, progress, handoff, and mixed answers with exact
  validated citations. Planning and evidence selection retain their existing
  call limits, model gateway, validation, and scope restrictions.
- Both licensing and unified POST requests use temporary evidence. No inserts or
  updates to `qa_runs`, question plans, retrieved-candidate membership, captured
  progress snapshots/evidence, claims, or citation tables occur on success,
  abstention, model/retrieval failure, or interrupted-response paths.
- Read a coherent provider/checklist/history and licensing eligibility snapshot
  in short transactions. Release connections before outbound model or embedding
  calls. Retain source versions and exact locators in the response so current
  citations and View retained source continue to work.
- Recheck saved progress and applicable source eligibility before returning the
  answer, retaining the existing changed-progress and changed-guidance warnings.
  Evidence IDs are scoped to the current answer and are not saved-answer IDs.
- Define a temporary answer response contract without a database answer ID or
  processing receipt. A request UUID may correlate the immediate response; it
  does not promise durable deduplication, replay, or later recovery.
- Remove the saved-answer, request-reconciliation, and provider-answer-list GET
  routes. Old callers cannot create retained questions through an alternate mode.
- Keep question text and the current answer only in the active browser dialog.
  Do not write them or pending question identities to localStorage or
  sessionStorage. Remove the obsolete pending-question storage key when the new
  client initializes.
- Show the existing question-scoped waiting feedback while the POST is pending.
  Disable duplicate submissions for that view. A failed or disconnected request
  shows a clear message allowing the user to ask again, without automatic retries.
- Closing the dialog clears its question and answer. A late response cannot
  populate a reopened dialog or another provider's dialog. Closing or reloading
  loses the result, and reopening does not recover or replay the question.
- Update user-facing language that currently says questions or answers are saved.

## Data boundary

This change stops new application-database retention. Existing historical question
rows and tables remain in the database, with their public read routes removed.
Deleting existing records or dropping tables is a separate cleanup decision; this
implementation includes no Neon migration, cleanup command, or production write.
Keep source originals, reviewed licensing versions, and onboarding records.

Update the question/citation and unified progress sections of
`docs/database-design.md` to distinguish the implemented legacy schema from the
new runtime behavior. Update the affected AGENTS.md module guidance. This design
does not make claims about retention by the separately configured model gateway.

## Implementation boundaries

Routes retain dependency wiring and HTTP mapping only. Read-only question-context
repositories capture coherent evidence; orchestration owns generation and answer
assembly; pure rules continue to validate citations and build progress facts.
Extract shared progress-evidence construction rather than duplicate the existing
scoping, bounded-history, comment exclusion, or custom-status rules.

The checklist controller continues to own drafts, requests, and frozen recovery.
The history dialog mounts the shared editor through callbacks. Removing row
controls must not create a second editor or change manual-save behavior.

## Verification

Use TestModel with real model requests disabled throughout. Run Ruff, mypy, and
the full suite against disposable local PostgreSQL, followed by PR CI.

Replace obsolete question-retention/recovery expectations with tests proving no
new question-owned rows across licensing, progress, and mixed requests, including
failure and response-loss paths. Preserve tests for coherent capture, provider
scope, comments exclusion, citation validation, concurrent saved-data/source
changes, Hawaii date handling, call limits, and no connections during model calls.

Browser tests cover the absent row Edit/Action controls, immediate dialog editing,
initially collapsed disclosures and their keyboard operation, all-history access,
preserved manual/comment recovery, Manager tint/badge and rejected role changes,
the new placeholder, absent question history/storage/recovery calls, late-response
isolation, explicit asking again after failure, citations, and mobile layout.
