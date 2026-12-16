# Final Project Proposal

ICS 603  
Lizzy Pine

## Project Goal

A web app that helps community health center staff track new healthcare providers' onboarding tasks, update their progress, and see if they're on track for their first day of work.

## Implemented Application

Onboard HQ is a deployed prototype using synthetic provider records and
administrative updates. This section describes the delivered app; references
below to the first model-connected feature describe an earlier implementation
stage. The original problem, sample inputs, acceptance scenarios, and
incomplete-date policy are retained.

The browser interface uses HTML, CSS, and JavaScript, with a Python FastAPI
backend packaged in Docker for Google Cloud Run. Pydantic validates request,
response, and structured model data. Neon PostgreSQL stores linked providers,
assigned checklists, original updates, suggestions, review decisions, comments,
and immutable edit history. Configured provider-type templates initialize each
provider's independent checklist. Managers can create fictional providers,
include provider-only checklist additions during creation, and archive or
restore providers without deleting their saved history.

For a staff update, the backend loads the selected provider's saved checklist
before calling the Pydantic AI extraction agent through the configured model
gateway. Original updates and proposed changes are retained for review. A
Manager can approve, correct, or reject suggestions independently, or explicitly
save a manual checklist edit. Python enforces scope, date resolution, review
authorization, retry identity, and version checks; the model does not apply
checklist changes. Monitoring derives completion and deadline warnings from
saved values using the Hawaii calendar date.

Ask AI also answers questions about captured saved onboarding progress and
Manager-published licensing guidance. Licensing retrieval combines keyword
search with embeddings stored in pgvector in the same Neon database. Python
validates selected evidence and assembles exact citations before returning an
answer. New questions and answers are temporary in the browser; enabled Logfire
tracing retains its own diagnostic copies. Source originals, reviewed versions,
passages, and embeddings remain stored separately from question views.

Workspace sign-in supports temporary demo sessions and, when provisioned, two
permanent administrators sharing one saved workspace. Demo work survives reloads
during a valid session and resets on logout or expiry; permanent records remain
between login sessions. Both use a clearly labeled simulated Manager/Non-manager
switch, which is not real staff-role authorization. Google Secret Manager
supplies configured production secrets through Cloud Run environment variables.

The [README](../README.md) links to the live app, recorded demo, slides, and
current architecture diagram. Automated tests use TestModel with real model
requests disabled and isolated local PostgreSQL. The separate
[evaluation report](EVALUATIONS.md) records the Pydantic Evals baseline and
prompt-only comparison over the same 15 synthetic cases, deterministic checks,
LLM-judge scores, human judgments, Logfire links, and comparison chart. Detailed
implemented database decisions remain in [database-design.md](database-design.md).

## Intended User and Problem

The intended users are community health center managers and administrative staff involved in onboarding new employees.

The problem: Onboarding information is spread across departments such as HR and credentialing. Updates arrive through emails, messages, and conversations, making it difficult to identify outstanding requirements and next actions. A shared application would centralize this information and help authorized users track progress.

## Example Input

A staff member selects fictional provider Dr. Kekoa Ejemplo and enters this synthetic update:

> Kekoa's Hawaii dental license was received. His drug screening is scheduled for October 22. Insurance credentialing has been submitted, but approval is pending. His NED license is still outstanding.

The LLM proposes:

| Requirement | Suggested Status |
| --- | --- |
| Hawaii dental license | Received |
| Drug screening | Scheduled - Oct. 22 |
| Insurance credentialing | Submitted; awaiting approval |
| State NED license | Outstanding |

The user reviews and approves or corrects the suggestions before saving.

## Sample Input Set

Synthetic sample inputs:

| Input | Expected Result |
| --- | --- |
| "Hawaii dental license received." | License: Received |
| "Drug screen scheduled for Oct. 22." | Screening: Scheduled, Oct. 22 |
| "Credentialing was submitted." | Credentialing: Submitted |
| "Still waiting on his NED license." | NED license: Outstanding |
| "Offer letter signed and license received." | Two proposed changes |
| "Drug screen scheduled, date unknown." | Scheduled; flag missing date |
| "Drug screen will happen next Tuesday." | In the first model-connected feature, flag unsupported relative-weekday wording and leave the date unset, as specified under **Data Use > Incomplete Dates**. |
| "Actually the drug screen moved to the 29th." | Propose correcting the drug-screening date using the most recent valid 29th on or before the proposed start date, as specified under **Data Use > Incomplete Dates**. Leave it unset and warn if there is no reference start date. Apply changes only after human approval. |
| "Credentialing was returned for missing info." | Credentialing: Incomplete |

## Expected Result and Value

The application will display each provider's requirements, statuses, deadlines, and proposed start date in one place. Managers should be able to identify outstanding items without contacting multiple departments. I will evaluate this improvement by checking whether the dashboard accurately reflects approved updates in synthetic scenarios.

## Big-Picture Sketch

![Big-picture sketch of the provider onboarding application](proposal-assets/big-picture-sketch.png)

## Workflow or Component Sketch

![Workflow or component sketch of the provider onboarding application](proposal-assets/workflow-component-sketch.png)

## Data Source and Access

The prototype will use manually created, synthetic data modeled after the general onboarding workflow at a local community health center. No real employees’ sensitive data will be used. My contact, a health center manager, will help validate the workflow and sample scenarios.

## Up to Three Core Features

1. **Centralized Onboarding Tracker:** View provider records, requirements, statuses, deadlines, and proposed start dates.
2. **Status and Deadline Monitoring:** Identify completed, pending, outstanding, and overdue requirements using application logic.
3. **LLM-Assisted Status Update Processing:** Extract proposed changes from free-text updates, with human approval required before saving.

## LLM Role

The LLM will interpret free-text updates using the provider's current requirements and statuses. It will return proposed requirement changes, dates, and supporting text, while flagging any ambiguities.

The first model-connected feature will send the selected synthetic provider's context and original update from the page to the model and display structured suggestions. The model will extract stated date components; plain Python will resolve incomplete dates. Suggestions will not change checklist statuses.

The application will use Pydantic AI with a model identifier supplied through `LLM_MODEL` and an OpenAI-compatible gateway supplied through `LLM_API_GATEWAY`. Its token will come from `LLM_API_TOKEN`. Configuration values will be read from the environment; credentials will not be included in the page or model prompt.

When `LLM_MODEL` is `gpt-6-luna`, explicitly set reasoning effort to `none` for Chat Completions so the gateway accepts the function tools used for structured extraction. Other configured models keep their default reasoning settings. Keep the configured model and gateway; this compatibility setting introduces no routing or fallback.

Model failures will produce a visible error rather than fixed placeholder suggestions. Automated tests will use `TestModel` with real model requests disabled.

Use Pydantic validation for application request/response contracts and structured model output. Validate identifiers, roles, review decisions, nonblank text, and dates before application changes are applied. Keep business rules in plain Python and relational integrity constraints in PostgreSQL; model output must pass validation regardless of the model used.

### Future Model Routing

The application may later use semantic routing to send some requests to a local model and others to a cloud model, using OpenCode at `opencode.ai` (referred to as `opencode-ai`). Investigate its supported interfaces before choosing an implementation. The routing policy, local/cloud model choices, and fallback behavior remain open questions. This is future work, outside the Neon persistence and manager-review slice; the current model gateway and shared validation rules remain in use.

## Data Use

The application will look up the selected provider's record and applicable onboarding requirements before processing an update. It will compare proposed changes with existing requirements and statuses. For example, an update mentioning a NED license should not automatically create a new requirement if that requirement is not associated with the provider type.

For the first model-connected feature, provider context will come from the existing synthetic page fixture, without retrieval or a database. Valid suggestions will remain visible alongside warnings for unknown or non-applicable requirements. If no actionable suggestions remain after filtering, the application will report insufficient information and leave the checklist unchanged.

For the persistence and manager-review slice, the browser supplies a provider ID and update text; the server loads the authoritative checklist from PostgreSQL. Save the original update and captured provider context before extraction, and save suggestions and warnings together when extraction completes. Failed or interrupted analysis remains visible without partially reviewable suggestions. Reusing the same request ID must not repeat extraction; changed input with that ID is a conflict.

### Provider Types and Checklists

The database design will account for multiple provider types, including dentists and dental hygienists. Store provider types and their standard requirement templates separately from each provider's actual checklist. Initialize a provider's checklist from their type's templates, then retain that provider's own statuses, dates, and review history. Changing a template must not silently add, remove, or change existing checklist entries.

Individual providers may need exceptions to their type's standard checklist, but the exception policy is not yet determined. Keep provider checklist entries separate from templates so the policy can be settled later. The persistence and manager-review slice will not add exception controls or automatically create requirements from free-text updates. Validate each type's actual requirements with the health center contact rather than assuming that different types share the same checklist.

Managers can add fictional providers using a nonblank display name, a configured provider type, and an optional proposed start date. Enforce Manager mode on the server's creation operation; the role remains simulated. Only types with configured requirements are available. Create the provider and an independent copy of those requirements atomically. Every new requirement starts Outstanding, with no requirement date or deadline and version zero. Progress is entered afterward through approved suggestions or explicit Manager checklist edits described under Human Review.

Use one creation identity for retries, returning the existing provider without resetting progress or reapplying changed templates. Conflicting details under that identity must fail rather than overwrite the saved record. Display names do not establish identity: distinct fictional providers may share a name, and the selector must distinguish them. Place Add provider at the top right of the selection section in Manager mode. Provider creation adds no real employee records, type templates, checklist exceptions, or provider editing/deletion. Managers can edit existing requirement deadlines separately through the checklist editor.

Preview the selected type's requirements before saving; the server copies the configured template at creation time. A manager can create the first provider when templates exist. Select the saved provider and load its checklist, monitoring, and history together, clearing the previous provider's update draft. If that refresh fails, show that saving succeeded, clear the old snapshot, and retain the saved selection for Refresh data. An unconfirmed save response can be retried from the same form using its original creation identity.

### Incomplete Dates

For a date with a month and day but no year, infer the most recent valid occurrence on or before the provider's proposed start date. For a day alone, such as "on the 18th," infer the most recent valid occurrence of that day on or before the proposed start date. For example, a January 15, 2027 start implies October 22, 2026 for "October 22," and December 18, 2026 for "on the 18th."

Use actual calendar dates when resolving incomplete dates. Preserve fully specified valid dates as stated. When there is no proposed start date, leave incomplete dates unset and warn. Missing, invalid, or unsupported date wording will not be replaced with a guessed date; show a warning when a date is needed or a date mention cannot be resolved. Do not use today's date as a fallback reference.

Inferred dates will show the original wording, the inferred date, an explanation referencing the proposed start date, and an indication that user approval is required.

### Status and Deadline Monitoring

Derive completion from each requirement's saved status using rules specific to that requirement. Keep the existing manager approval workflow and explicit Manager checklist saves; do not introduce a separate completion field or let an unapproved suggestion or unsaved draft change monitoring results. Seeded initial statuses are also valid monitoring inputs. A saved deadline edit recalculates deadline monitoring using the server's Hawaii date; requirement dates and deadlines remain independent.

For the synthetic Dentist checklist, the following statuses mean finished:

| Requirement | Finished status |
| --- | --- |
| Offer letter | Signed |
| Hawaii dental license | Received |
| Drug screening | Completed |
| State NED license | Received |
| Insurance credentialing | Approved |

These are prototype rules for synthetic examples, to be validated with the health center contact before applying them to actual workflows. Preserve the saved status wording. Match configured status values after trimming surrounding whitespace and ignoring case; unfamiliar statuses, requirements, or provider types show **Needs review** instead of a guessed completion result.

An unfinished requirement is overdue when its saved deadline is before the current Hawaii calendar date. A deadline today is due today, not overdue. A finished requirement receives no overdue warning even if its deadline has passed. A missing deadline produces no overdue warning. Keep appointment/event dates and proposed start dates separate from deadlines. This use of today's date for monitoring does not change the proposed-start-date reference for incomplete-date inference.

When completion needs review and the deadline has passed, show **Deadline passed — needs review**. Do not count that uncertain item as confirmed overdue. Show Finished, Remaining, Overdue, and Needs review counts for the selected provider. Remaining includes all requirements not known to be finished, including uncertain items; Overdue and Needs review are subsets of Remaining. Monitoring reflects a labeled as-of date and is recomputed when server data is loaded or refreshed.

Use the existing fictional dentist for these acceptance scenarios:

| Requirement | Saved status | Deadline | Expected result |
| --- | --- | --- | --- |
| Offer letter | Signed | Yesterday | Finished; no overdue warning |
| Drug screening | Scheduled | Next week | Outstanding |
| Drug screening | Completed | Yesterday | Finished; no overdue warning |
| Insurance credentialing | Incomplete | Yesterday | Outstanding and overdue |

Keep monitoring read-only. The mockup's dates are fictional test values; do not infer, populate, or change saved deadlines to make a demonstration show overdue items. Deadline entry/editing, additional provider-type rules, and readiness judgments are separate work.

## Saved Records

The database will persist the following linked records:

- **Providers:** Identity, provider type, and proposed start date.
- **Provider Types:** Named types such as Dentist and Dental Hygienist.
- **Requirement Templates:** Standard checklist entries associated with a provider type.
- **New-Hire Requirements:** Statuses and deadlines associated with each provider.
- **Updates:** Original free-text messages associated with each provider.
- **LLM Suggestions:** Proposed changes generated from each update.
- **Review Decisions:** Approvals, corrections, and rejections associated with each suggestion.

Each provider can have multiple requirements and updates, and each update can generate multiple suggestions. All records will remain available after restarting the application.

Every foreign key must explicitly state its deletion behavior. Use ON DELETE RESTRICT for referenced shared provider types and requirement templates. Deleting a provider uses ON DELETE CASCADE to remove that provider’s requirements, updates, suggestions, review decisions, and manual checklist edit history, while preserving shared catalog rows and other providers’ records. Manual checklist history remains immutable while its provider exists; cascading provider deletion is the exception. Any application operation that exposes permanent provider deletion must enforce Manager mode and require confirmation naming the provider and warning that deletion cannot be undone.

Use Neon PostgreSQL for application persistence, configured through `DATABASE_URL` in the environment. Manage the schema with dbmate SQL migrations. The initial Onboard HQ database is empty; the migrations will establish its tables. Keep credentials in the ignored `.env` file and commit only placeholders in `.env.example`. Automated database tests will use a separate PostgreSQL test database.

The first model-connected feature excludes saved records and resets temporary confirmations on refresh. The persistence and manager-review slice retains provider/checklist records, original updates and context, suggestions, and decisions across refreshes and restarts. A forward-only migration and an explicit idempotent synthetic seed establish the initial records; they do not run automatically at app startup.

Keep table-creation migrations in `db/migrations/` and the explicit synthetic seed in `db/seed.py`, runnable with `uv run --env-file .env python -m db.seed`. Seed the established fictional Dentist, provider, templates, and checklist into an empty migrated database; repeating the seed preserves saved progress and existing checklist snapshots. The first reusable query lives in `db/queries.py` as `fetch_provider`, which reads one provider and its own requirements by integer ID. Production repositories use this same parameterized query, and `tests/test_queries.py` verifies it against isolated PostgreSQL. Keep credentials blank in `.env.example` and include the non-secret default `DBMATE_NO_DUMP_SCHEMA=true` to disable automatic schema dumping.

## Searchable Text

Saved administrative notes will provide text that could be searched by meaning. For example, a manager might search for "credentialing delays" or "providers waiting on professional licenses" to find relevant historical updates.

Semantic search and retrieval-augmented generation (RAG) are outside the first model-connected feature.

## Human Review

Users will see the original update alongside proposed changes and supporting text. Managers can approve, correct, or reject each suggestion, or explicitly save edits to an existing checklist row. Only approved suggestions and explicit Manager saves update checklist values. Original messages, review decisions, and manual edit evidence will be retained unless their provider is permanently deleted under the Saved Records deletion policy.

Anyone can propose an update. Only a manager can add a fictional provider, approve suggestions, or directly save checklist changes. Creating a provider initializes Outstanding requirements without a model call. For the prototype, a clearly labeled simulated Proposer/Manager role switch will represent those roles; enforce it on creation, review, and manual save operations. Actual sign-in and authenticated role enforcement are outside this slice.

Present the onboarding checklist as a striped table with clear row dividers, labeled status badges, and an Edit action for Managers. One row at a time can edit Status, Requirement date, and Deadline, using Save changes or Cancel. Requirement names are read-only. Use explicit full-date inputs; either date may be cleared, and untouched values remain unchanged. Unsaved/invalid/no-op drafts cannot change stored records. Changing role/provider or explicitly refreshing discards unsaved drafts.

Use requirement-specific status dropdowns in both the direct editor and Manager suggestion correction rows. For the synthetic Dentist, all five requirements offer Outstanding, Pending, and Incomplete, plus Signed for Offer letter, Received for each license, Scheduled/Completed for Drug screening, and Submitted/Approved for Insurance credentialing. Preserve saved and originally proposed unfamiliar values verbatim as options rather than silently replacing them. For unconfigured types/requirements, offer Outstanding and existing/proposed values only; retain Needs review monitoring. Status choices and completion rules share one vocabulary; extraction still retains stated statuses as evidence. The direct-save server validates against authoritative choices plus the locked current status.

Use a teal table header and subtle blue stripes. Opening Edit immediately gives the entire checklist editor a pale yellow background, matching the selected preview; it must not wait for a field change. Changed fields use a stronger yellow with their Will change labels. Pair every status badge color with its status text: green for recognized finished values, blue for Pending/Scheduled/Submitted, amber for Outstanding/Incomplete, and neutral for unfamiliar values. Color does not change completion rules; unfinished blue items remain Remaining. Red overdue indicators continue to follow deadline rules. Keep focus, contrast, keyboard operation, and narrow table scrolling accessible.

A direct Manager save changes status/date/deadline and appends an immutable before/after history record in one transaction, without a model call or fabricated suggestion. Record the provider/requirement, operation identity, submitted values, prior/applied values, expected/resulting checklist versions, simulated Manager role, and time. Lock the requirement and reject stale versions instead of overwriting newer progress. Any real change, including deadline-only edits, increments its version and makes older suggestions stale. An identical operation retry returns its saved event without reapplying progress; conflicting reused identities fail. Lost responses and failed post-save reloads remain recoverable with honest saved/uncertain wording and no mixed-provider snapshot.

Rename the free-text section Updates. Suggestions and review history is a disclosure, closed on initial page load and provider change. Preserve the user's open/closed choice during normal refresh, analysis, and decisions; do not auto-open it after analysis. Show pending suggestion counts in the closed summary and point users there after analysis. Show manual edits as Manager checklist edit entries alongside original updates and decisions, newest first with changed fields, before/after values, and times. Pending suggestions are distinct from monitoring's Needs review count.

The first model-connected feature will include an editable date field and a Confirm date button for each inferred date. Confirmation will apply only to that suggested date in the current page, without approving a status change or saving a record. Editing a date will clear its confirmation, and submitting another update will reset confirmations. General suggestion approval, correction, rejection, and applying checklist status changes remain outside this feature.

In the persistence and manager-review slice, a manager's approval includes any required inferred-date confirmation. Corrected approval retains the original proposal and records the applied status/date; rejection changes no checklist values. Apply the checklist change and review decision atomically. A suggestion can receive one terminal decision, and an approval against an older checklist version must conflict rather than overwrite newer progress. Requirement dates remain separate from deadlines.

Show the affected requirement as a checklist-style row inside each pending suggestion's manager decision area. Keep the saved checklist above unchanged until approval. Status and Requirement date are editable; Requirement name and Deadline are read-only. Show saved and originally proposed values, and highlight reviewed values that differ from the saved values with text as well as color. Update that comparison as the manager edits, while retaining the original update and supporting text.

Edit dates directly in the row. An untouched date uses the proposed date, or the saved date when no date was proposed. Entering a different date sets it; clearing the field removes the date only through corrected approval. Invalid dates cannot be approved. Inferred dates still require explicit confirmation, which resets after a date edit; they cannot be approved with an empty or unconfirmed date. Each suggestion retains its own Approve, Approve with corrections, and Reject decisions.

Unsubmitted field edits are temporary browser drafts. Reloading saved data, changing the selected role/provider, or saving a review decision rebuilds the review rows and discards those drafts. Only submitted decisions and their applied values persist.

## One Failure Case

Input: "Everything looks good. We should be okay for November 1."

This is a failure case because no specific requirement is identified, the application should report insufficient information and leave existing statuses unchanged.

[Automated failure-case test](../tests/test_saved_updates.py#L214): the exact input
above produces no suggestions and leaves the saved checklist and proposed start
date unchanged.

## Three Acceptance Criteria

1. **Successful extraction and approval:** Given an outstanding Hawaii dental license, when the user enters "We received his Hawaii dental license," then the application proposes Received and applies it only after approval. Tests: [save suggestions without changing the checklist](../tests/test_saved_updates.py#L40), [apply changes only after Manager approval](../tests/test_reviews.py#L45).
2. **Multiple requirements:** Given drug-screening and credentialing requirements, when the user enters "Drug screen scheduled for October 22 and credentialing submitted," then the application proposes two independently reviewable changes. Test: [independent review decisions for multiple suggestions](../tests/e2e/test_review_workflow.py#L89).
3. **Ambiguous input:** Given an update without a specific requirement status, when the user enters "Everything looks good," then the application reports insufficient information and preserves existing statuses. Test: [ambiguous updates preserve the saved checklist](../tests/test_saved_updates.py#L214).

These automated tests use controlled TestModel output to check application
behavior. The approval and independent-review tests use equivalent checklist
scenarios with different example messages. The exact three proposal inputs and
their semantic expectations are also retained as `update-acceptance-license`,
`update-acceptance-multiple`, and `update-acceptance-vague` in the
[extraction evaluation dataset](../evals/extraction.json); their live results are
reported separately in [EVALUATIONS.md](EVALUATIONS.md).

## Testing Strategy

The persistence and manager-review slice requires automated unit, integration, and end-to-end tests:

- **Unit tests:** Pydantic validation, pure scope/date rules, simulated-role decisions, correction rules, and stale-version checks, without a database or real model.
- **Integration tests:** FastAPI operations with a separate PostgreSQL test database, including dbmate migrations, repository persistence, atomic approvals, rejection history, duplicate/stale decisions, and errors. Use deterministic model output rather than live model calls.
- **End-to-end tests:** A real browser against the running app and isolated PostgreSQL, with `TestModel` substituted at the model boundary. Exercise proposing, switching simulated roles, manager approval/correction/rejection, and persistent checklist/history after refresh and application restart.

Run all three layers in local verification and CI. The local `uv run pytest` command lazily creates and cleans up a disposable loopback PostgreSQL 18 cluster when no explicit `TEST_DATABASE_URL` is supplied; focused pure tests do not start a database. An explicitly supplied test URL must pass the existing isolation guard and is never replaced with a fallback. CI uses its separate PostgreSQL service and also checks the owned-cluster lifecycle. Pin the dbmate development tool for `npx dbmate status`; verify migrations report no pending changes and load the synthetic seed explicitly. No automated test calls a real local or cloud model, or writes to the Neon application database. Keep Ruff, mypy, and the complete pytest suite as required checks.

Direct checklist editing tests cover Manager enforcement, type-specific dropdowns, unfamiliar values, explicit/cleared/invalid dates, immutable audit history, atomic rollback, ownership, concurrent edits and approvals, stale versions, idempotent/conflicting retries after later progress, failed responses/reloads, deadline-only monitoring, and restart/provider isolation. Browser tests also cover disclosure defaults/preservation, pending counts, heading/button placement, stripes/colors, keyboard use, and narrow layouts.

Use pytest with real isolated PostgreSQL for integration tests and Playwright for browser tests. The browser test server substitutes `TestModel` and disables real model requests in its own process. Cover saved state after app restart, lost-response retries, stale/concurrent review, correction/rejection, date confirmation, and safe rendering of supporting text.

For status and deadline monitoring, turn the four synthetic acceptance scenarios into unit tests. Add missing/today/future/past deadline boundaries, unfamiliar statuses, completion reversals, and provider-type boundaries. Integration tests must derive monitoring from stored records; browser tests must verify counts and labels after manager approval and refresh. Use a controlled clock and fictional deadlines in the isolated test database, never the Neon application database.

## Outside Version One

The initial prototype will exclude:

- Processing of updates sent by forwarded email
- Integration of document uploads
- Automated reminders
- Real employee records

## Open Questions

### Project decisions

- Which requirements should each provider type include? The schema will support multiple types; the initial persistence/review fixture remains the existing synthetic dentist.
- Do individual providers need checklist exceptions, and how should those exceptions be reviewed and recorded? This remains undecided.
- Which additional statuses, provider-type completion rules, and deadline-entry rules apply? The synthetic Dentist's initial completion mappings and monitoring behavior are specified under **Data Use > Status and Deadline Monitoring**; validate real workflow rules with the health center contact.
- Anyone can propose updates; a manager approves checklist changes. Use simulated roles for the prototype rather than actual sign-in.
- Valid suggestions will be shown alongside warnings for unknown or non-applicable requirements; no applicable suggestions will produce an insufficient-information response.

### Technical questions

- Use Pydantic AI structured output through the configured OpenAI-compatible gateway; the model identifier is deployment configuration supplied through `LLM_MODEL`.
- Use Neon PostgreSQL, with `DATABASE_URL` supplied through the environment, and dbmate SQL migrations for schema changes.
- Investigate OpenCode (`opencode.ai`) for possible future local/cloud semantic routing; resolve its integration, routing policy, model choices, and fallback behavior in a separate slice.
- How should semantic search work?
- How should the application be deployed?

## Next Investigation

The biggest uncertainty is how to model onboarding requirements and statuses accurately while keeping the prototype small enough to complete.

I will review a typical provider onboarding workflow with my contact to identify the most important requirements, their possible statuses, and how they differ by provider type. I will also ask the manager to evaluate several synthetic HR/credentialing updates to determine whether they reflect realistic communications.

The initial persistence/review fixture will remain the existing synthetic dentist and its small checklist, while the schema supports additional types such as dental hygienists. Validate their requirements before adding more fixtures. The investigation will also help determine whether the synthetic updates provide enough detail for reliable LLM extraction and whether individual checklist exceptions are needed.
