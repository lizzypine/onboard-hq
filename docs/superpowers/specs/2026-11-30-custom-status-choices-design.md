# Manager-created status choices

## Intent and decisions

Support **Sent to candidate** and **Make a new choice…** in saved requirement
status dropdowns. The existing simulated Manager acts as the prototype's super
user; keep Non-manager/Manager and the internal proposer/manager API values.
This is simulated administration, not sign-in or real access control.

The user delegated scope decisions. Default **This requirement only** means one
assigned requirement for one candidate. **All status lists** means all current
and future saved requirement dropdowns across provider types, plus the creation
wizard's status lists. It changes available choices, never checklist membership,
templates, saved values or requirement versions. The original proposal is unchanged.

## Status semantics and approach

- Add **Sent to candidate** as a built-in in-progress choice in all lists. It is
  outstanding for monitoring and receives the existing progress badge tone.
- Add immutable custom choices rather than renaming/deleting historical statuses.
  New custom labels always mean in progress; explain this when creating one.
  Existing configured finished statuses retain their exact completion rules.
  Unknown statuses still mean Needs review unless registered as a custom choice.
- Persist an independent scoped catalog. A free-text option on every save would
  bypass administration and scope; modifying requirement templates would change
  an unrelated configuration. A third simulated role would expand the whole
  authorization model without adding real access control.
- Manager can add choices in saved checklist editing and suggestion review.
  Selecting Make a new choice opens a native dialog with status name, scope,
  explanation, Save choice and Cancel. Restore the prior dropdown value while
  the dialog is open; saving a choice selects it in the originating draft, but
  never saves the checklist or approves a suggestion.
- Global choices appear in creation previews and provider-only initial statuses;
  requirement-scoped choices apply only after a provider/requirement exists.
  Do not add status administration to the provider creation wizard.
- Labels are trimmed single-line plain text, 1–80 characters. Reject case-insensitive
  duplicates in the chosen scope and all reserved built-in labels. A scoped label
  may subsequently be promoted by adding the same global label; retain both
  immutable identities and prefer the local match when classifying that row.
- Archive guards apply to requirement-specific additions; global choices are
  independent catalog administration. The UI only offers creation for an active
  selected requirement. Enforce Manager server-side for both scopes.

## Persistence and consistency

Add `status_choices` with integer identity, UUID operation identity, checked
global/requirement scope, nullable provider/requirement composite ownership,
bounded label, Manager attribution and actual timestamp. Global rows have no
provider/requirement; scoped rows have both. Add normalized unique indexes per
scope and immutable-history guards with the existing provider-deletion exception
for scoped rows. Serialize retry identity and catalog duplicate checks, then the
provider lifecycle lock where scoped. Retry conflicts compare scope, ownership
and label; identical UUID retries return one receipt without changing anything.

Keep the pure monitoring rules free of I/O. Hydrate an optional matched
`status_choice_id` onto current requirement models from immutable catalog rows.
Its presence means recognized custom in-progress status; it is not a stored
completion value. The base provider/checklist query remains independent of the
catalog so historical migrations and seeds can still read earlier schemas.
Dashboard reads, direct-save validation, creation validation and dropdown
metadata must use applicable choices consistently.

Add a nullable `status_choice_id` foreign key to `qa_progress_requirements`.
Captured onboarding answers retain the matched vocabulary identity and derive
counts from that snapshot, including when the current catalog later changes.
New snapshots use monitoring rules version 2. Version 1 snapshots preserve the
prior handling of free-text Sent to candidate, and old rule versions flag
historical answers as outdated even without a date or saved-value change.
Capture hydration and fingerprinting use current catalog identities; old
snapshots retain NULL. No comments enter AI evidence. No extraction gateway or
licensing retrieval changes are needed.

Dashboard options include server-authored aliases for canonical local/global
labels. Refresh dropdown options in place, preserving saved/proposed values and
applicable draft text, and do not discard review corrections when only vocabulary
changes. Retained requests display their exact label, scope and original
provider/requirement before an explicit retry.

The frontend choice controller owns the native dialog, validated frozen UUID
request, save/retry/read-only receipt recovery and status feedback. Pass callbacks
to status dropdowns; do not give history, status DOM helpers or review rendering
their own HTTP/storage. Close/reopen and same-provider refresh must preserve the
original draft fields and comments. Context changes never apply a result to a
different provider, requirement, role or replaced dropdown. An uncertain request
retains its identity; no automatic writes. After reload, reconcile by UUID
read-only and expose unresolved choices for explicit retry or local dismissal.

Record the implemented schema in **Custom status choices** in
`docs/database-design.md`, regenerate `db/schema.sql` with disposable PostgreSQL,
and update AGENTS module guidance. The new migration requires separate Neon
authorization; earlier approval for the comments migration does not cover it.

## Verification

Use unit, PostgreSQL and real-browser tests, with TestModel and real requests
disabled. Cover role/scope/ownership, duplicates/concurrent retries/archive races,
reserved labels and bounds, no progress writes on choice creation, actual
custom-status saves, all lists including creation, preserved drafts, uncertain
outcomes and reload, safe text rendering, keyboard/mobile/reduced motion, and
captured custom-status monitoring. Run Ruff, mypy and the full isolated suite;
open a PR with one verified diagram and watch CI. Never merge.
