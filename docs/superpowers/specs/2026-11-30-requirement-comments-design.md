# Comments on requirement activity

## Intent and scope

Provide an optional Comment field when saving a requirement change or deciding
an AI suggestion. Users can also save a comment, such as "Sent out to candidate",
without changing a status, expected completion date, or deadline. Keep comments
with their exact provider and requirement in persistent activity history.

This extends the centralized tracker and retained human review described in
`docs/proposal.md`; that proposal stays unchanged. This design defines the target
behavior and does not authorize a Neon migration.

The user requested comments with updates and explicitly confirmed comment-only
saves. The role policy, limits, placement, and persistence details below define
the implementation boundaries.

## Approaches

- **Recommended: requirement history with attached and standalone comments.**
  A comment accompanying a checklist edit or suggestion decision belongs to that
  immutable event. A standalone comment is its own immutable event. Both appear
  in the existing history and exact requirement filter. This preserves the
  distinction between reported activity and approved checklist changes.
- **Separate provider notes area.** Easier to isolate, but notes lose their
  requirement context and users must look in two places for activity.
- **Reuse free-text AI submissions.** Already retains text, but saving a simple
  comment would unnecessarily invoke extraction and propose checklist changes.

The recommended approach follows the requested comment-with-update interaction
and comment-only capability. A separate notes area and AI processing are outside
this change.

## User experience

- Add a labeled **Comment (optional)** textarea to the Manager checklist editor,
  shared between the row and history dialog, and to each suggestion's decision
  controls. Example placeholder: "Sent out to candidate". Attach the comment to
  Approve, Approve with corrections, or Reject as appropriate.
- Add an **Add comment** action for each saved requirement in either simulated
  role. It opens that requirement's history and a labeled Comment composer with
  **Save comment** and **Cancel**. The exact requirement must be selected; do not
  offer provider-wide comments from All requirements.
- A Manager can also enter only a comment in the checklist editor. When the
  three checklist values are unchanged, label the action **Save comment** and
  save a standalone comment. When a value changes, use **Save changes** and
  atomically attach any comment to the edit. Do not create an artificial edit.
- Allow multiline plain text, trim outer whitespace, and enforce a 2,000-character
  limit. A comment accompanying a real change or decision is optional; a
  standalone comment must be nonblank. An empty editor with unchanged values
  cannot save. Render all text through safe DOM text APIs.
- Show attached comments within their edit/review cards. Standalone cards are
  labeled **Comment**, show the requirement, actual saved time, and **simulated
  Manager** or **simulated Non-manager**. These labels do not identify a person.
  Merge cards into the existing chronological history with stable tie-breaking.
- Comments are append-only. Correct a prior note by adding another comment.
  Editing/deleting comments, threads, attachments, notifications, provider
  creation/lifecycle comments, and source-manager comments are outside scope.
- Keep keyboard focus inside the native dialog, include textareas in focus
  handling, and support narrow screens. Preserve a draft on closing/reopening
  the same provider/requirement view; cancel discards it. Do not silently carry
  a draft to a different provider or requirement. Explain any context switch
  that would discard a nonempty draft and require the user to save or cancel it.

## Authorization and saved values

- Recommended policy: either simulated role can append a standalone comment to
  an active provider's existing requirement. Only Manager can edit values or
  approve, correct, or reject a suggestion. Validate roles on the server.
- Archived providers retain visible history but accept no new comments, edits,
  or decisions. Serialize comment creation with the existing provider lifecycle
  lock so archive races have a definite outcome.
- A standalone comment never changes status, dates, deadline, requirement
  version, completion counts, overdue state, or a pending suggestion's validity.
  It does not need a captured requirement version because it asserts no change
  to checklist values. Check exact provider/requirement ownership instead.
- Attached comments save or fail in the same transaction as their edit/decision.
  Retain current Manager, version, date-confirmation, and immutable-event rules.
  Comment text cannot override any business rule.

## Persistence and retry contracts

- Add nullable `comment text` columns to `checklist_edits` and `review_decisions`.
  Existing rows remain NULL. When present, enforce trimmed nonblank text and the
  length limit in Pydantic and PostgreSQL. Include comments in returned history.
  Keep the real-value-change check on `checklist_edits` intact.
- Add `requirement_comments`: identity integer `id`; unique UUID `operation_id`;
  integer `provider_id` and `requirement_id` with composite foreign key to
  `requirements(id, provider_id)`; nonblank bounded `comment`; checked
  `author_role` (`proposer` or `manager`); and `created_at timestamptz` defaulting
  to `clock_timestamp()`. Enforce immutable rows with the existing deletion
  policy, explicit foreign-key deletion behavior, and a row-purpose SQL comment.
  Index exact requirement reads and provider/time/id ordering.
- Use a separate standalone-comment endpoint and typed request/response models.
  Send only UUID identity and comment; never accept status/date fields there.
  Provide provider-scoped comment reads and read-only UUID reconciliation.
- Acquire the retry lock before writing. An identical standalone-comment retry
  returns the retained event once; reuse with a different provider, requirement,
  text, or author role conflicts. Frozen requests include their original role;
  require switching back to that role before retrying.
- Include attached comment text in manual-edit retry comparisons. Preserve
  terminal suggestion decisions: after an uncertain response, read the saved
  decision and compare the submitted decision/comment; never append a second
  decision or silently replace its comment. Conflicting text is a conflict.
- Freeze the complete request, endpoint choice, and role before sending. Keep
  explicit retry and reconciliation feedback, without automatic write retries.
  Existing retained drafts without a comment remain recoverable as NULL. Clear
  resolved drafts only after the coherent checklist and history load succeeds.

## Boundaries and integration

- Keep HTTP mapping in routes and validation in Pydantic, with pure rules and
  transaction-owned repository writes. Give standalone comments their own
  models, orchestration, repository, and frontend controller rather than adding
  another responsibility to the checklist or history controller.
- The checklist controller owns its shared comment field and routes comment-only
  saves through the comment controller; suggestion controls pass the comment to
  existing saved-review orchestration. The comment controller owns standalone
  requests, validated recovery, and composer state. The history dialog mounts
  supplied composer/editor nodes through callbacks, without acquiring HTTP or
  storage responsibilities.
- Load comments with provider/checklist/history data and publish the view only
  for the same selected provider. Include standalone events in the pure history
  projection; keep its exact requirement filtering and timestamp ordering.
- Comments are reported administrative text, not reviewed facts, assignments,
  inferred responsibility, or licensing sources. This slice does not add them
  to Ask AI's captured evidence. Keep all comment text out of existing progress
  evidence serialization, including nested decision serialization, until that
  support has its own explicit citation design. Historical answers remain
  immutable. Existing approved status/date evidence remains available.
- Once approved, record the proposed tables/columns and retry rules in a
  **Requirement activity comments** section of `docs/database-design.md`, clearly
  distinguishing target from `db/schema.sql`; update AGENTS layout guidance for
  new module responsibilities. Use a dbmate migration and regenerate the schema
  against disposable local PostgreSQL. Applying it to Neon needs separate
  authorization. Do not edit `docs/proposal.md`.

## Verification

Use TestModel with real requests disabled throughout. Unit tests cover comment
normalization/limits, role and archived guards, retry identity comparisons,
unchanged-value routing, safe event projection, and exclusion from AI evidence.
PostgreSQL tests cover ownership/constraints, append-only evidence, atomic attached
comments, standalone retries and conflicting reuse, archive races, and unchanged
requirement versions and monitoring. Verify older records and frozen drafts.

Real-browser tests cover comment-only saves in both roles, comments with all
three review decisions and manual edits, persistence after reload, exact
requirement/provider scoping, keyboard/textarea focus, narrow layouts, cancel and
context changes, stale real edits, uncertain response recovery without duplicate
comments, and coherent history refresh. Run Ruff, mypy, and the full unit,
PostgreSQL, and browser suite with a disposable local database. Review the code
and follow the repository's PR/diagram/CI workflow before reporting completion.

The implementer may choose endpoint names, focused module names, layout spacing,
and recovery-key versions within these boundaries.
