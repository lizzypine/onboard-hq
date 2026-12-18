# Database Design

## Purpose and scope

This document records the reviewed PostgreSQL data model for the synthetic
provider-onboarding prototype. It is a design reference, not an implementation
plan or executable SQL. Keep `docs/proposal.md` unchanged.

The implemented relational model contains **thirty-nine application tables**, described
by [the generated schema](../db/schema.sql) and
[the migration definitions](../db/migrations/). The first three migrations describe
the former eight-table UUID/JSON schema; the fourth performs the coordinated
integer-ID conversion, complete-checklist versioning, and normalized snapshots and
warnings. The fifth adds provider-only checklist rows and immutable initial
values for creation recovery, retaining twelve onboarding tables. The sixth adds ten
licensing knowledge tables for the source foundation. The seventh adds six
tables for retained questions and citations. The eighth adds five relations for
unified question plans and captured onboarding evidence. The ninth adds standalone
requirement comments and optional comments on saved edits and decisions. The
tenth migration adds a scoped status-choice catalog and a nullable captured
vocabulary reference on QA progress requirements. The eleventh adds workspaces,
the primary owner account, sessions and bounded login windows, backfilling
existing data into the permanent workspace. The twelfth adds public-demo admission
and usage controls. The thirteenth adds the bounded second permanent administrator
without creating another workspace or changing saved history. These
definitions are implemented in migrations and the generated snapshot; availability
in an application database depends on explicitly applying migrations. Migrations are not applied
automatically; follow [the cutover runbook](database-cutover.md) for an existing
database and obtain explicit authorization before changing Neon.

The `archived_at` field, active/archived viewing, archived write guards, and
Manager Archive/Restore endpoints and inline controls are implemented. Permanent
Delete controls and managed sign-in remain future work. Archive/Restore changes
only the existing lifecycle field and requires no additional migration.

Use synthetic provider records and administrative updates only. Preserve original
messages, proposed changes, supporting evidence, and independent Manager decisions.
Keep authorization and workflow rules in Python, request/model validation in
Pydantic, and relational integrity in PostgreSQL. Use raw SQL and dbmate for schema
changes. No ORM is used; this document describes the model rather than defining executable SQL.

## Design choices

### Dedicated runtime database login

The runtime permission target is the SQL-created `onboard_hq_app` login described
in [the role runbook](postgres-role.md). Explicit grants cover current runtime
tables and sequence use, with column-level updates and existing row-lock needs.
The role does not own objects, administer the database, modify shared templates,
or access migration metadata and legacy question-owned storage. Private
administrative commands retain a separately selected owner connection.

The [grant SQL](../db/operations/grant_app_role.sql) is an explicit operator step,
not a dbmate migration or a change to the implemented relational schema in
`db/schema.sql`. Production grants, caller credential selection, Secret Manager
bindings, and runtime IAM must be verified separately from repository/local-test
availability. Future migrations review new runtime grants explicitly; existing
grants do not automatically extend to new objects.

### Relational model choices

The **Provider creation walkthrough** below uses the same checklist model for
standard rows and creation-time provider-only requirements. Schema availability
in a deployed database must be verified with dbmate; committing or merging a
migration does not apply it.

- **Version complete checklists.** A checklist template row identifies one provider
  type and one `template_version`. Providers reference the version assigned at
  creation. A revised checklist gets another version; existing providers and their
  progress keep their assigned version.
- **Use shared definitions and membership rows.** Requirement names live in
  `requirement_definitions`; `template_requirements` relates them to complete
  checklist versions. This preserves named historical definitions without copying
  parent names into provider checklist or audit rows.
- **Keep provider progress separate.** `requirements` stores each provider's saved
  status, requirement date, deadline, and change counter. Catalog changes do not
  alter those values or silently backfill an established checklist.
- **Archive and delete serve different needs.** Archiving preserves all records
  and supports restoration. Confirmed permanent deletion removes the provider and
  all provider-owned history; shared catalog records remain.
- **Store captured state relationally.** Per-update requirement snapshots and
  ambiguity rows replace lists embedded in JSON. Original free-text messages and
  supporting quotations remain text evidence.

A single mutable checklist with only its current version number would lose the
contents of previous versions. A JSON checklist or warning array would conflict
with the requirement to store relationships and multiple values as related rows.
A retirement timestamp alone does not identify a complete checklist version, so
no `retired_at` column is included in this target model.

## Common column and constraint conventions

- Every non-junction table has `id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY`.
  Identity values are database-generated, not submitted as retry identities.
- The two junction tables use the composite primary keys stated below and have no
  additional `id` column. All primary-key columns are required.
- Every other required column is `NOT NULL`. Optional columns allow `NULL` and
  default to `NULL`. Required columns have no default unless explicitly listed.
- Calendar dates use `date`; moments use `timestamptz`. Transaction-time defaults
  use `now()`; the manual edit event time uses `clock_timestamp()`.
- Names, saved/proposed statuses, original update text, and ambiguity messages are
  nonblank after trimming. Status wording is preserved; do not impose a single
  fixed status enumeration on every requirement.
- Compare provider-type and requirement-definition names after trimming surrounding
  spaces and ignoring capitalization. Enforce uniqueness with unique indexes over
  those normalized names, while keeping a readable canonical display label.
  `Dentist` and `dentist` identify the same provider type.
- Provider display names may repeat. They never establish record identity.
- Every relationship uses a foreign key, including composite ownership/membership
  relationships. Every foreign key explicitly states its `ON DELETE` behavior.
- One-to-one relationships also make their foreign key unique. Fixed small sets
  of text values use `CHECK` constraints.
- Do not store lists, arrays, or relationship collections in a column. Do not copy
  parent names into child columns. A verbatim update or quotation can mention a
  name because it is original evidence, not a replacement for a foreign key.
- Each one-line description immediately above a table below is also the required
  comment describing what one row stores in an eventual SQL migration.

## Entity relationship diagram

This diagram shows the implemented relational onboarding model. The licensing relations are described below. Composite ownership and
standard-row template-membership constraints are specified separately below.

```mermaid
erDiagram
    provider_types ||--o{ checklist_templates : has_versions
    checklist_templates ||--o{ template_requirements : contains
    requirement_definitions ||--o{ template_requirements : appears_in
    checklist_templates ||--o{ providers : assigned_to
    providers ||--o{ requirements : has_progress
    requirement_definitions ||--o{ requirements : names_item
    providers ||--o{ updates : receives
    updates ||--o{ update_requirement_snapshots : captures
    requirements ||--o{ update_requirement_snapshots : captured_for
    updates ||--o{ update_ambiguities : has_warnings
    updates ||--o{ suggestions : produces
    requirements ||--o{ suggestions : proposes_changes_to
    suggestions ||--o| review_decisions : receives
    requirements ||--o{ checklist_edits : has_manual_history
    requirements ||--o{ requirement_comments : has_reported_comments
    requirements ||--o{ status_choices : has_scoped_choices
```

## Column-level model

### 1. `provider_types`

One row stores one provider type.

| Column | PostgreSQL type | Required | Default / constraint |
| --- | --- | --- | --- |
| `id` | `integer` | Yes | Identity primary key |
| `name` | `text` | Yes | Nonblank; normalized name unique |

A provider type has many checklist versions. Additional types require validated
requirements; this design does not invent new provider-type fixtures.

Engineering clarification: keep a provider-type name immutable once a checklist
version references it. This preserves historical analysis context through
references without copying type labels into child records. Type renaming is
outside this scope.

### 2. `requirement_definitions`

One row stores one reusable requirement definition.

| Column | PostgreSQL type | Required | Default / constraint |
| --- | --- | --- | --- |
| `id` | `integer` | Yes | Identity primary key |
| `name` | `text` | Yes | Nonblank; normalized name unique |

A definition can be shared across versions and provider types. This means one
canonical `Drug screening` definition can appear in several checklists, rather
than introducing case-only duplicates. Once used, its name is immutable. A changed
name uses a new definition in a new checklist version; historical references keep
the original label. Definition rows contain no statuses or provider progress.

### 3. `checklist_templates`

One row stores one complete checklist version for a provider type.

| Column | PostgreSQL type | Required | Default / constraint |
| --- | --- | --- | --- |
| `id` | `integer` | Yes | Identity primary key |
| `provider_type_id` | `integer` | Yes | Foreign key to `provider_types.id` |
| `template_version` | `integer` | Yes | Positive; unique together with `provider_type_id` |

One provider type can have Dentist checklist v1, v2, and later versions. Version
numbers belong to the whole checklist, not individual requirement definitions.
The greatest configured version number is the version for new providers. It must
have configured requirements. Existing versions and their membership are immutable
once assigned; version administration has no new user interface in this scope.

### 4. `template_requirements` — junction table

One row assigns one requirement definition to one checklist version.

| Column | PostgreSQL type | Required | Default / constraint |
| --- | --- | --- | --- |
| `checklist_template_id` | `integer` | Yes | Foreign key to `checklist_templates.id` |
| `requirement_definition_id` | `integer` | Yes | Foreign key to `requirement_definitions.id` |

The primary key is `(checklist_template_id, requirement_definition_id)`. A pair
cannot repeat. This table implements the many-to-many relationship between
complete checklist versions and reusable requirement definitions.

### 5. `providers`

One row stores one fictional provider and their assigned checklist version.

| Column | PostgreSQL type | Required | Default / constraint |
| --- | --- | --- | --- |
| `id` | `integer` | Yes | Identity primary key |
| `creation_request_id` | `uuid` | Yes | Unique creation retry identity |
| `name` | `text` | Yes | Nonblank; duplicates allowed |
| `checklist_template_id` | `integer` | Yes | Foreign key to `checklist_templates.id` |
| `proposed_start_date` | `date` | No | NULL |
| `archived_at` | `timestamptz` | No | NULL means active |

Provider type is obtained through the assigned checklist version, with no copied
type name or separate redundant type field. Provider name, proposed start date,
and assigned version stay fixed in this scope; profile editing and version
upgrades are not included. Archive/restore changes only the archive state.

A creation retry with the same identity and same input returns the existing
provider without resetting progress. Conflicting input under that identity fails.
New-provider creation checks the reviewed template ID and membership fingerprint
against the selected type's current version, then atomically initializes an
independent checklist. Standard rows start Outstanding with empty dates and
deadlines; additions use the Manager's reviewed initial values. All new checklist
change counters start at zero. A changed catalog requires another review before
creation. Retry comparison uses original additional values rather than current
progress, and succeeds after later progress/archive/catalog changes.

### 6. `requirements`

One row stores one provider's progress on a standard or provider-only requirement.

| Column | PostgreSQL type | Required | Default / constraint |
| --- | --- | --- | --- |
| `id` | `integer` | Yes | Identity primary key |
| `provider_id` | `integer` | Yes | Direct provider foreign key; also part of the standard provider/version foreign key |
| `checklist_template_id` | `integer` | No | Non-NULL identifies a standard membership; NULL identifies a provider-only addition |
| `requirement_definition_id` | `integer` | Yes | Direct definition foreign key; also part of standard template membership |
| `status` | `text` | Yes | Nonblank; standard creation supplies Outstanding, additions use reviewed values |
| `scheduled_date` | `date` | No | NULL; displayed as Expected completion date |
| `deadline` | `date` | No | NULL |
| `version` | `integer` | Yes | Default 0; nonnegative |
| `initial_status` | `text` | Conditional | Nonblank and required for additions; NULL for standard rows; immutable |
| `initial_scheduled_date` | `date` | No | Optional initial addition value; NULL for standard rows; immutable |
| `initial_deadline` | `date` | No | Optional initial addition value; NULL for standard rows; immutable |

For standard rows, the provider/version reference must match the assigned version,
and the version/definition pair must exist in `template_requirements`. Direct
provider/definition references protect additions whose null template ID bypasses
composite matching. A CHECK ties the presence of the initial-value receipt to row
origin, and the ownership trigger preserves origin/identity and initial values.
Later edits/reviews change current values and version only. The pair
`(provider_id, requirement_definition_id)` is unique. Names come from the referenced
definition, never a copied name column.

`version` is a checklist-item change counter for stale-write checks; it is not
an independently versioned requirement template. Every real status, requirement-date,
or deadline change increments it. Unapproved suggestions and unsaved drafts do
not change progress. Dates and deadlines remain independent.

### Provider creation walkthrough

The [Add Provider walkthrough design](superpowers/specs/2026-11-22-add-provider-walkthrough-design.md)
is implemented through the existing twelve-table model. Save requirement changes
only the modal draft; final Add provider atomically persists the provider, any
new shared definitions, and the complete checklist. A definition cannot repeat
within one provider after normalized-name comparison. Templates are never edited
by provider creation, and no live per-requirement addition/removal interface is
introduced.

The nullable source and immutable initial columns above let initial creation input
be reconstructed after later progress changes, without a JSON receipt or new
table. Stored/captured models retain each row's immutable provenance. Provider
deletion cascades to its additions and history, preserving shared definitions.

Unconfigured provider-only rows offer Outstanding, Pending, Scheduled, Incomplete,
Completed; Completed means finished and the other four mean unfinished. Known
provider/name mappings retain their existing vocabulary. Unknown standard
requirements/types and unfamiliar later statuses keep Needs review. Shared editing,
analysis, independent suggestion review, and history apply to additional rows.

Expected completion date names the existing scheduled_date field. Its optional
calendar date stays distinct from deadline; accessible help explains the difference.
The SQL/API name, saved values, and incomplete-date inference rules do not change.
Initialization produces no fabricated update, suggestion, review, or manual-edit
record. A submitted request is frozen for explicit Manager recovery in the same
browser tab, including across reloads; a confirmed save reloads its current view.

Apply migration five explicitly with DBMATE_NO_DUMP_SCHEMA=true before running
the updated app against that database. Its intentionally empty down section does
not reverse schema changes; rollback bookkeeping is not a downgrade procedure.
The separately authorized live rollout uses a verified backup and matching app
version. Managed sign-in and other deferred lifecycle controls remain outside scope.

### 7. `updates`

One row stores one original provider update and its analysis state.

| Column | PostgreSQL type | Required | Default / constraint |
| --- | --- | --- | --- |
| `id` | `integer` | Yes | Identity primary key |
| `request_id` | `uuid` | Yes | Unique analysis retry identity |
| `provider_id` | `integer` | Yes | Foreign key to `providers.id` |
| `original_text` | `text` | Yes | Nonblank; original input retained |
| `processing_state` | `text` | Yes | Checked set below; no SQL default |
| `message` | `text` | Yes | One analysis/result message |
| `failure_category` | `text` | No | Checked set below |
| `created_at` | `timestamptz` | Yes | Current transaction time |
| `completed_at` | `timestamptz` | No | NULL while unfinished |

Check `processing_state` against `processing`, `completed`, and `failed`. Check
non-NULL failure categories against `configuration`, `timeout`, and `model`.
A failure category is present exactly when processing state is failed.

The original provider context is represented by its fixed provider/type/version
references and the captured requirement rows below. There is no JSON snapshot
or ambiguity-array column. Save the original update and complete captured context
atomically before calling the model; release the database connection for the model
call. Save final suggestions and warnings together. Failed/interrupted analysis
must not expose partially reviewable suggestions. Reused request identities do
not repeat extraction; changed input under the same identity conflicts.

### 8. `update_requirement_snapshots` — junction table

One row stores one requirement's state when an update was submitted.

| Column | PostgreSQL type | Required | Default / constraint |
| --- | --- | --- | --- |
| `update_id` | `integer` | Yes | Part of update/provider foreign key |
| `requirement_id` | `integer` | Yes | Part of requirement/provider foreign key |
| `provider_id` | `integer` | Yes | Shared ownership component of both foreign keys |
| `status` | `text` | Yes | Nonblank captured value |
| `scheduled_date` | `date` | No | Captured value, including NULL |
| `deadline` | `date` | No | Captured value, including NULL |
| `requirement_version` | `integer` | Yes | Nonnegative captured change counter |

The primary key is `(update_id, requirement_id)`. Composite foreign keys require
both parents to belong to the same provider. Capture every requirement in the
provider's actual checklist, not only requirements later mentioned by extraction.
The captured values remain unchanged when current progress advances. Fixed profile
attributes and immutable definition/version references preserve the other context
without duplicating parent names.

### 9. `update_ambiguities`

One row stores one warning or ambiguity associated with an update.

| Column | PostgreSQL type | Required | Default / constraint |
| --- | --- | --- | --- |
| `id` | `integer` | Yes | Identity primary key |
| `update_id` | `integer` | Yes | Foreign key to `updates.id` |
| `message` | `text` | Yes | Nonblank warning text |

An update can have zero or more warning rows. Warning text need not be globally
unique: different updates can produce the same warning. No ordering column or
separate warning taxonomy is added.

### 10. `suggestions`

One row stores one proposed change to one provider requirement.

| Column | PostgreSQL type | Required | Default / constraint |
| --- | --- | --- | --- |
| `id` | `integer` | Yes | Identity primary key |
| `update_id` | `integer` | Yes | Part of update/provider foreign key |
| `requirement_id` | `integer` | Yes | Part of requirement/provider foreign key |
| `provider_id` | `integer` | Yes | Shared ownership component of both foreign keys |
| `requirement_version` | `integer` | Yes | Nonnegative captured change counter |
| `proposed_status` | `text` | Yes | Nonblank |
| `proposed_date` | `date` | No | NULL |
| `supporting_text` | `text` | Yes | Original supporting evidence |
| `date_text` | `text` | No | Original date wording |
| `date_inferred` | `boolean` | Yes | Default false |
| `date_explanation` | `text` | No | NULL |
| `date_requires_confirmation` | `boolean` | Yes | Default false |
| `created_at` | `timestamptz` | Yes | Current transaction time |

The update and requirement must belong to the same provider. The captured version
comes from the saved analysis context, so later progress makes an old suggestion
stale. `date_text` is evidence such as "on the 18th", not a calendar date stored
as text. Apply the proposal's incomplete-date policy; the provider's proposed
start date remains its reference, without substituting today's date.

### 11. `review_decisions`

One row stores the terminal Manager decision on one suggestion.

| Column | PostgreSQL type | Required | Default / constraint |
| --- | --- | --- | --- |
| `id` | `integer` | Yes | Identity primary key |
| `suggestion_id` | `integer` | Yes | Foreign key to `suggestions.id`; unique |
| `outcome` | `text` | Yes | Checked set below |
| `previous_status` | `text` | Yes | Nonblank |
| `previous_scheduled_date` | `date` | No | Prior value, including NULL |
| `applied_status` | `text` | Conditional | Nonblank for approval/correction; NULL for rejection |
| `applied_scheduled_date` | `date` | No | NULL can represent a cleared/absent date |
| `reviewer_role` | `text` | Yes | Check equals manager |
| `reviewed_at` | `timestamptz` | Yes | Current transaction time |
| `comment` | `text` | No | Optional bounded administrative comment |

Check outcomes against `approved`, `corrected`, and `rejected`. Rejection requires
both applied columns to be NULL and changes no checklist values. Approval or
correction requires a non-NULL applied status. The unique suggestion reference
implements one suggestion to zero or one decision.

Approval and its checklist change are atomic. Enforce Manager mode, inferred-date
confirmation, and stale-version checks in the review operation. Decisions preserve
the original suggestion; suggestion review does not alter deadlines.

### 12. `checklist_edits`

One row stores the before-and-after evidence for one direct Manager checklist save.

| Column | PostgreSQL type | Required | Default / constraint |
| --- | --- | --- | --- |
| `id` | `integer` | Yes | Identity primary key |
| `operation_id` | `uuid` | Yes | Unique manual-save retry identity |
| `provider_id` | `integer` | Yes | Part of requirement/provider foreign key |
| `requirement_id` | `integer` | Yes | Part of requirement/provider foreign key |
| `expected_version` | `integer` | Yes | Nonnegative |
| `resulting_version` | `integer` | Yes | Expected version plus one |
| `previous_status` | `text` | Yes | Nonblank |
| `previous_scheduled_date` | `date` | No | Prior value, including NULL |
| `previous_deadline` | `date` | No | Prior value, including NULL |
| `applied_status` | `text` | Yes | Nonblank |
| `applied_scheduled_date` | `date` | No | Applied value, including NULL |
| `applied_deadline` | `date` | No | Applied value, including NULL |
| `reviewer_role` | `text` | Yes | Check equals manager |
| `created_at` | `timestamptz` | Yes | Actual event time |
| `comment` | `text` | No | Optional bounded administrative comment |

A check requires at least one status/date/deadline value to differ, treating NULL
as a meaningful value. There is no copied requirement-name column. Names resolve
through the requirement's immutable definition/version references.

Save the checklist change and history entry atomically. Lock the requirement and
reject stale versions. An identical operation retry returns its saved result
without reapplying progress; conflicting reused identities fail. Ordinary history
updates/deletes are prohibited, with the provider-deletion exception below.

## Requirement activity comments

The approved [comments design](superpowers/specs/2026-11-30-requirement-comments-design.md)
is implemented by `20261130000100_requirement_comments.sql` and represented in
`db/schema.sql`. It adds a thirteenth onboarding relation, plus nullable comment
columns on `checklist_edits` and `review_decisions`; existing events retain NULL.
The target and the local migration definition agree. This does not assert that
the migration has been applied to Neon; changing Neon needs separate authorization.

One row stores one immutable reported comment on one provider requirement.

| `requirement_comments` column | PostgreSQL type | Required | Constraint |
| --- | --- | --- | --- |
| `id` | `integer` | Yes | Identity primary key |
| `operation_id` | `uuid` | Yes | Unique standalone-comment retry identity |
| `provider_id` | `integer` | Yes | Part of composite ownership key |
| `requirement_id` | `integer` | Yes | FK with provider to `requirements(id, provider_id)`, ON DELETE CASCADE |
| `comment` | `text` | Yes | Trimmed, nonblank, 1–2,000 characters |
| `author_role` | `text` | Yes | Checked `proposer` or `manager`, simulated attribution only |
| `created_at` | `timestamptz` | Yes | Actual event time, `clock_timestamp()` |

Both simulated roles can append standalone comments to an active provider's
existing requirement. The provider lock serializes comments with Archive/Restore.
These saves never update checklist values or increment requirement versions, so
they cannot change completion/overdue counts or invalidate pending suggestions.
Real edits and suggestion decisions remain Manager-only. Comments attached to
those operations commit with their immutable audit record; checklist edits still
require a real status/date/deadline change. Comment-only editing uses the
standalone operation rather than creating an artificial checklist edit.

Use the same text limits for attached comments, with whitespace-only optional
input normalized to NULL. Retain immutable text rather than updating old notes.
Standalone retries lock the UUID and compare provider, requirement, normalized
comment, and simulated role; identical retries return one saved event and
conflicting reuse fails. Direct-edit retry comparisons include comment text.
Terminal reviews are reconciled from saved decisions after uncertain responses;
their original comment cannot be replaced by replaying the review.

Index `requirement_id` and `(provider_id, created_at, id)`; the unique operation
index supports read-only recovery. Ordinary updates/deletes are prohibited, with
the existing provider-deletion cascade exception. The history combines comments,
edits, and decisions by actual event time and exact provider/requirement identity.
Comments remain reported text outside Ask AI evidence, inferred assignments, and
the licensing corpus; explicit SQL projections also exclude attached comments
from existing captured progress evidence.

## Custom status choices

The [custom status design](superpowers/specs/2026-11-30-custom-status-choices-design.md)
uses the existing simulated Manager as the prototype's super user. The target is
implemented by `20261130000200_status_choices.sql` and represented in
`db/schema.sql`; this is not a claim that it has been applied to Neon. Its live
migration needs separate authorization from the prior comments migration.

One row stores one immutable Manager-created in-progress choice for a global or assigned-requirement status list.

| `status_choices` column | PostgreSQL type | Required | Constraint |
| --- | --- | --- | --- |
| `id` | `integer` | Yes | Identity primary key |
| `operation_id` | `uuid` | Yes | Unique retry identity |
| `label` | `text` | Yes | Trimmed single line, 1–80 characters; reserved built-ins rejected |
| `scope` | `text` | Yes | `global` or `requirement`, checked with ownership |
| `provider_id` | `integer` | Scoped only | NULL for global; part of composite ownership key |
| `requirement_id` | `integer` | Scoped only | FK with provider to `requirements(id,provider_id)`, ON DELETE CASCADE |
| `reviewer_role` | `text` | Yes | Checked `manager`; simulated attribution |
| `created_at` | `timestamptz` | Yes | Actual event time, `clock_timestamp()` |

**This requirement only** adds a choice to one candidate's assigned checklist row.
**All status lists** makes it available for current/future provider checklists
across types and creation-time additional requirements. Existing membership,
templates, saved statuses/dates and requirement versions are unchanged. Creation
of a choice does not save a checklist draft or approve a suggestion.

Normalized unique indexes use PostgreSQL 18 Unicode case-folding for global labels
and for labels within each assigned requirement. Global and local choices can
share a normalized label; local identity takes precedence on its own requirement.
An ownership index covers the composite foreign key. Choices are immutable,
with the existing provider-deletion exception for scoped rows; global rows are
shared catalog configuration and cannot be deleted through ordinary writes.

Manager authorization is enforced before writes. Serialize the UUID retry lock,
catalog duplicate checks, then the owning provider lock for scoped creation;
archived providers accept no new scoped choices. Identical retries reconstruct
the immutable receipt and conflicting scope/ownership/label reuse fails. Recovery
by UUID is read-only; the browser freezes attempts and requires explicit retries.

**Sent to candidate** is a built-in in-progress choice in every list. All custom
labels also mean in progress; no custom finished status or renaming/deleting
existing statuses is introduced. Unknown unregistered statuses retain Needs
review. Registering an existing unrecognized label can recognize its meaning,
but never writes a status or advances a checklist version.

Current requirement models derive optional `status_choice_id` by matching their
current label against applicable immutable catalog rows. Pure monitoring uses
that vocabulary identity rather than a stored completion flag. Keep base
`db/queries.py` independent of this later schema; hydrate catalog metadata in
current dashboard/provider reads, validation, and progress capture.

The nullable `qa_progress_requirements.status_choice_id` references
`status_choices(id)` with explicit ON DELETE NO ACTION and a partial FK index.
Captured answers retain the exact matched identity; old snapshots retain NULL.
Later catalog changes cannot reinterpret captured counts, and fingerprints flag
changed live semantics. New progress snapshots use monitoring rules version
`2`; retained version `1` snapshots preserve the earlier interpretation of
free-text Sent to candidate as Needs review. Version differences mark historical
answers outdated even on the same Hawaii date. Existing snapshots are not
rewritten. Dashboard metadata also supplies server-authored canonical aliases
for local/global labels so dropdowns use the same Unicode matching as saves.
This does not add comments to evidence, change licensing
retrieval, or introduce accounts. All migration tests use disposable PostgreSQL.

## Foreign keys, cardinality, and deletion policy

The composite keys below are intentional integrity constraints; they prevent a
child from linking one provider's data to another provider or checklist version.
All referenced column groups must be primary or unique keys.
The two composite relationships on requirements apply to standard rows with a
non-NULL template ID; direct provider/definition relationships protect every row.

| Child columns | Referenced parent columns | Cardinality, parent to child | ON DELETE |
| --- | --- | --- | --- |
| `checklist_templates.provider_type_id` | `provider_types.id` | One to many | RESTRICT |
| `template_requirements.checklist_template_id` | `checklist_templates.id` | One to many | CASCADE |
| `template_requirements.requirement_definition_id` | `requirement_definitions.id` | One to many | RESTRICT |
| `providers.checklist_template_id` | `checklist_templates.id` | One to many | RESTRICT |
| `requirements.provider_id` | `providers.id` | One to many; all rows | CASCADE |
| `requirements.requirement_definition_id` | `requirement_definitions.id` | One to many; all rows | RESTRICT |
| `requirements.(provider_id, checklist_template_id)` | `providers.(id, checklist_template_id)` | One to many | CASCADE |
| `requirements.(checklist_template_id, requirement_definition_id)` | `template_requirements.(checklist_template_id, requirement_definition_id)` | One to many | RESTRICT |
| `updates.provider_id` | `providers.id` | One to many | CASCADE |
| `update_requirement_snapshots.(update_id, provider_id)` | `updates.(id, provider_id)` | One to many | CASCADE |
| `update_requirement_snapshots.(requirement_id, provider_id)` | `requirements.(id, provider_id)` | One to many | CASCADE |
| `update_ambiguities.update_id` | `updates.id` | One to many | CASCADE |
| `suggestions.(update_id, provider_id)` | `updates.(id, provider_id)` | One to many | CASCADE |
| `suggestions.(requirement_id, provider_id)` | `requirements.(id, provider_id)` | One to many | CASCADE |
| `review_decisions.suggestion_id` | `suggestions.id` | One to zero or one | CASCADE |
| `checklist_edits.(requirement_id, provider_id)` | `requirements.(id, provider_id)` | One to many | CASCADE |
| `requirement_comments.(requirement_id, provider_id)` | `requirements.(id, provider_id)` | One to many | CASCADE |
| `status_choices.(requirement_id, provider_id)` | `requirements.(id, provider_id)` | One to many; scoped choices only | CASCADE |
| `qa_progress_requirements.status_choice_id` | `status_choices.id` | One to many; nullable captured vocabulary | NO ACTION |

Every "many" can be zero. Normal application creation still requires a configured,
nonempty template and initializes its full provider checklist in one transaction.
Template versions used by providers are protected from deletion. Unused version
deletion can cascade its membership rows. Referenced definitions and provider
types cannot be deleted. No catalog deletion interface is added by this design.

Provider deletion cascades through requirements and updates to all owned
snapshots, warnings, suggestions, decisions, and manual edits. No cascade points
from a provider back to shared types, definitions, or template versions. The
manual-audit protection must permit this root provider deletion while rejecting
ordinary audit mutation and deletion of a requirement to bypass that protection.

## Unique constraints and indexes

Besides primary keys and the two normalized-name unique indexes, require:

- `checklist_templates`: unique `(provider_type_id, template_version)`.
- `providers`: unique `creation_request_id` and `(id, checklist_template_id)`.
- `requirements`: unique `(provider_id, requirement_definition_id)` and
  `(id, provider_id)`.
- `updates`: unique `request_id` and `(id, provider_id)`.
- `review_decisions`: unique `suggestion_id`.
- `checklist_edits`: unique `operation_id`.

The composite unique keys containing an already-unique ID provide explicit
referenced keys for composite foreign keys; they do not merge different providers
or replace the integer primary keys.

Indexes must cover every foreign-key column used for filtering or joining. Reuse
primary-key and unique indexes where their leading columns provide coverage;
do not add redundant indexes solely because a constraint exists.

| Table | Additional index coverage beyond primary/unique keys |
| --- | --- |
| `template_requirements` | `requirement_definition_id`; its primary key already leads with `checklist_template_id` |
| `providers` | `checklist_template_id` |
| `requirements` | `(checklist_template_id, requirement_definition_id)` and `requirement_definition_id`; provider lookups have leading unique-key coverage |
| `updates` | `(provider_id, created_at, id)` |
| `update_requirement_snapshots` | `requirement_id`, `provider_id`; its primary key already leads with `update_id` |
| `update_ambiguities` | `update_id` |
| `suggestions` | `update_id`, `requirement_id`, `provider_id` |
| `checklist_edits` | `requirement_id` and `(provider_id, created_at, id)` |

The unique type/version key covers `checklist_templates.provider_type_id`.
The unique suggestion key covers `review_decisions.suggestion_id`.

## Archive, restoration, and permanent deletion

Archive/Restore controls are implemented beside the selected provider. Permanent
Delete controls remain deferred; provider-owned SQL cascades are tested. The
following rules govern the lifecycle interface.

- Only Manager mode can archive, restore, or permanently delete a provider.
  The role remains simulated until future managed sign-in is introduced.
- Archiving sets `archived_at`, removes the provider from active onboarding, and
  preserves the assigned template version, saved checklist, updates, suggestions,
  and history. Archived records remain available for viewing.
- While archived, block new update submissions, suggestion decisions, and manual
  checklist edits. Managers can restore or permanently delete the provider.
- Restoration clears `archived_at` without changing statuses, dates, deadlines,
  checklist membership, or history. Do not reset progress or switch to the latest
  template. Existing stale-version rules still apply to saved suggestions.
- Permanent deletion requires an explicit confirmation naming the provider and
  stating **"This cannot be undone."** Delete all provider-owned rows atomically,
  whether the provider is active or archived, while preserving shared catalog rows
  and every other provider's records.
- Archiving is not a completion status. Do not change requirement statuses to
  describe the provider's lifecycle.

The archive action confirms the provider's name and explains that saved records
are preserved and unsaved edits are discarded. After archiving, the app selects
that provider in Archived; Restore returns the same provider to Active. Loading
the selected checklist, monitoring, and history remains coherent. Empty Active
and Archived lists remain navigable.

`POST /providers/{id}/archive` and `POST /providers/{id}/restore` enforce Manager
mode and serialize with the same provider row lock used by updates, reviews,
and manual edits. Repeated archive preserves its existing timestamp; repeated
restore leaves it null. Neither operation changes requirement versions or creates
audit/model records. Previously claimed analysis may finish saving evidence;
archiving prevents new submissions, review decisions, and manual changes.

After a lost response, the browser reads current state without replaying a write.
It loads the actual Active/Archived view before reporting success. If a save is
confirmed but the view cannot load, or if both the response and reconciliation
are unavailable, clear stale editable data and offer Refresh data. Retain existing
frozen creation/manual-save recovery records. Lifecycle event history remains
outside scope.

Refresh after an unavailable lifecycle save reads that provider by ID before
choosing its actual Active/Archived view; it must not silently select a different
provider. Clear unsent update text while the original provider is unavailable.
Keep archived suggestion controls disabled through refresh. Hide and guard manual
save retries while archived, retaining the frozen operation through reload so
Restore can recover the same original save identity without duplicating history.

## Reduced synthetic example

These selected rows illustrate version references only. They do not redefine the
full synthetic Dentist fixture or settle real health-center requirements. IDs
are illustrative database-generated values.

`provider_types`

| id | name |
| --- | --- |
| 1 | Dentist |

`checklist_templates`

| id | provider_type_id | template_version |
| --- | --- | --- |
| 1 | 1 | 1 |
| 2 | 1 | 2 |

`requirement_definitions`

| id | name |
| --- | --- |
| 1 | Offer letter |
| 2 | Drug screening |
| 3 | Insurance credentialing |

`template_requirements` — selected membership rows

| checklist_template_id | requirement_definition_id |
| --- | --- |
| 1 | 1 |
| 1 | 2 |
| 2 | 1 |
| 2 | 2 |
| 2 | 3 |

`providers` — selected columns

| id | name | checklist_template_id |
| --- | --- | --- |
| 1 | Dr. Kekoa Ejemplo | 1 |
| 2 | Dr. Malia Example | 2 |

Kekoa keeps version 1 and his progress after version 2 is configured. Malia starts
with version 2. Statuses live in their individual `requirements` rows, not in the
shared template membership.

## Licensing substeps and knowledge

The [Licensing Substeps and Ask AI design](superpowers/specs/2026-11-22-licensing-knowledge-design.md) covers source management, question answering and proposed substeps. Migration `20261122000200_knowledge_sources.sql` implements the source foundation. Migration `20261122000300_knowledge_answers.sql` implements the legacy question/citation schema, which remains in `db/schema.sql`. Assigned substeps remain a separate proposal.

### Implemented source foundation

PostgreSQL 18 with pgvector 0.8.7 stores original content, passages, PostgreSQL full-text terms and vectors. The default space uses `text-embedding-3-small`, version `1`, with 1536 dimensions. A dimension constraint and space foreign key validate each stored vector. The active space and revision switch together after a complete reindex of all published versions. Migration, source import and source review are explicit operations.

| Implemented relation | One row stores |
| --- | --- |
| `knowledge_documents` | A source identity, title, publisher/source kind, and configured source URL or internal-guide identity. |
| `knowledge_versions` | An immutable published content version, original content, checksum, stated revision, retrieval/review/effective metadata, and source-document reference; drafts may change until publication. |
| `knowledge_publications` | An immutable Manager publication/supersession/withdrawal action with UUID retry identity and exact version reference. |
| `knowledge_scopes` | A version's allowed provider-type/jurisdiction/topic applicability; multiple scopes are separate related rows. |
| `knowledge_chunks` | A version's passage text, order, enclosing section, and page/paragraph/line or character locators. |
| `embedding_spaces` | A specific embedding model/version, dimensions, and activation identity. |
| `knowledge_embeddings` | One chunk's numeric vector in one embedding space, unique by chunk and space. |
| `requirement_knowledge_links` | A configured provider-type/requirement-definition binding to a knowledge topic; it does not alter checklist membership. |
| `knowledge_state` | A singleton with the active embedding-space ID and corpus revision. |
| `knowledge_review_issues` | One unresolved issue on a source draft. Every issue must be resolved before publication. |

The source byte limit is 16 MiB. Original bytes and their generated SHA-256 checksum stay in PostgreSQL. Drafts retain text and section/page offsets. Published, superseded and withdrawn evidence is immutable. Manager operations have UUID retry identities, payload fingerprints and saved receipts. Publication locks the corpus, verifies the draft revision, stores complete validated active-space vectors and changes both active versions atomically. Withdrawing a version preserves its original and chunks.

### Temporary questions and legacy citation relations

The [dashboard simplification design](superpowers/specs/2026-12-01-dashboard-simplification-design.md)
supersedes question retention in the earlier licensing and unified Ask AI designs.
`POST /qa/ask` now captures evidence in memory, returns one temporary cited answer,
and performs no question-owned database writes in either mode. The browser clears
questions and answers on close, provider change, or reload. There is no question
history, server cache, saved-answer GET route, UUID recovery receipt, or automatic
replay. A UUID correlates only the immediate response; asking again performs new
work against current saved evidence.

The [Ask AI Logfire design](superpowers/specs/2026-12-14-ask-ai-logfire-design.md)
adds an explicitly enabled external diagnostic retention exception: questions,
model prompts/evidence/responses, validation details and checked answers from both
demo and permanent-owner requests may be retained in `elizabethpine4/onboard-hq`
(US). Those copies follow the Logfire project's retention and access controls;
browser clearing and demo-workspace cleanup do not delete them. Ordinary logs
remain content-free and credentials remain excluded. This changes no application
tables, question-owned writes, cache/recovery behavior or implemented schema.

Read-only repeatable-read transactions capture provider/checklist/history and
eligible licensing version IDs coherently. Source text is loaded only for licensing
or mixed retrieval; a content-reading outage does not block a pure progress answer
or the progress portion of a mixed answer. Connections are released before outbound
model/embedding calls. Exact quoted citations are assembled from that request's
captured evidence. A final read checks current progress fingerprints, Hawaii date,
and source eligibility so changes during generation produce freshness warnings.
Reviewed source originals and versions remain stored, allowing View retained source.

The [Ask AI delivery design](superpowers/specs/2026-12-02-ask-ai-delivery-design.md)
adds opt-in `Accept: application/x-ndjson` responses to the same POST. Checked
sections and the final freshness-checked answer remain request-local, with bounded
backpressure and cancellation on disconnect. A complete licensing draft is one policy section with strict exact-span and
outcome validation; supported outcomes can also contain later exceptions, so
policy prefixes are withheld until generation completes. Qualifications and
conflicting positions stay together before the final freshness check. A failed or interrupted stream clears the
browser's unfinished answer. JSON callers retain the existing response contract.
Streaming creates no question, event, capture or citation records and adds no
schema changes. Ordinary diagnostics contain only stage/error categories; the
explicitly enabled Logfire exception above permits retained Ask AI content.

The following legacy tables, their immutability constraints, and existing records
remain implemented in `db/schema.sql`; the new request path never populates them.
The unified progress tables below have the same legacy status. There is no schema
migration, historical-data deletion, or Neon operation in this change. Cleanup of
existing questions is a separate decision. Onboarding updates, suggestions, reviews,
manual edit history, and comments retain their existing persistent storage.

#### Legacy schema

| Implemented relation | One row stores |
| --- | --- |
| `qa_runs` | A retryable question, captured selected-provider/type/requirement context, model/retrieval configuration, processing/outcome state, and validated terminal answer/failure metadata. |
| `qa_run_topics` | One resolved question topic retained for later eligibility checks. |
| `qa_corpus_versions` | One source version eligible in the corpus snapshot captured for a question. |
| `qa_retrieved_chunks` | One ranked candidate or adjacent context passage, with keyword/vector/fused ranks and the order of passages supplied to the answer agent. |
| `qa_claims` | One ordered final answer claim belonging to a QA run. |
| `qa_citations` | One claim's supporting retrieved chunk, exact quoted text/span, and validated locator reference. |

Foreign keys enforce provider/requirement ownership and the chain from each citation to an ordered claim and a supplied context passage from the captured corpus. Provider-owned question history follows the existing database deletion boundary. Archiving preserves it. Shared source versions and originals remain retained.

Relational rows represent scopes,
candidates, claims, and citations. The numeric pgvector value and the derived
`tsvector` search representation are explicit search-data exceptions to the
no-array/list convention; neither stores a relationship collection. Their original
source text remains available. Vector dimensions and embedding-space compatibility
must be validated; different model spaces never share a similarity comparison.

An approved version has complete extracted chunks and embeddings before publication.
One atomic publication switches applicable active versions and increments a corpus
revision token. Failed ingestion cannot expose partial content. Superseded and
withdrawn versions/chunks remain for saved citation provenance, with new answers
restricted to eligible approved versions. Effective dates are optional evidence,
not inferred from URL timestamps. Unknown dates remain unknown.

Retain the original official content inside the controlled source-version storage
so saved citations do not depend on a remote PDF remaining at the same URL. The source foundation uses bounded PostgreSQL binary/text storage. No document-upload route is introduced.
Internal contact text is approved procedure evidence, not a provider's personal
onboarding record. No real employee forms or filled applications enter the corpus.

Legacy QA runs stored eligible version membership, candidates, claims, citations,
and UUID processing/terminal receipts. Those records remain subject to their SQL
integrity and provider-root deletion boundaries but are no longer exposed by the
application. Archived providers can still ask temporary questions.

Both search paths use the same captured published version IDs. Each version needs
one reviewed scope row matching provider type, jurisdiction and one captured topic.
The Hawaii request date controls effective periods. Dental and renewal topics share
exception coverage. NED, PDMP and DEA questions share related prerequisite guidance.
General licensing, internal and statutory topics are included. Clear question
intent selects a topic family. Ambiguous and unrecognized questions search all
supported topics within the provider scope. The requirement hint provides answer
context. A source can retain an unresolved topic in draft. Publication uses the
same configured vocabulary as retrieval and checks every topic before embedding.
Current-request eligibility checks use the captured in-memory topics. The vector path uses the
captured active space. Each path keeps at most 20 ranks. Reciprocal rank fusion
uses a constant of 60. Generation receives at most 12 passages and 24,000 passage
characters, with room reserved for adjacent same-section qualifications. The
answer agent has no mutation or network tools. Temporary response citations use exact
source references and spans. Response metadata comes from the immutable source records. A changed
corpus revision or effective-period eligibility marks the result outdated before it is returned. Offline fixtures check retrieval and citation structure. Live semantic quality
requires a separate authorized evaluation.

### Unified Ask AI evidence and legacy schema

The [Ask AI onboarding design](superpowers/specs/2026-11-29-ask-ai-onboarding-design.md)
extends licensing questions with saved onboarding progress and cited handoff
reports. Migration `20261129000100_qa_progress.sql` implements the following
relations in the generated local `db/schema.sql` snapshot. It has not been applied
to Neon by this implementation; changing Neon requires separate authorization.
These relations describe the legacy schema; current unified questions use temporary
request-local captures under **Temporary questions and legacy citation relations**.

| Implemented relation | One row stores |
| --- | --- |
| `qa_progress_snapshots` | Captured provider metadata, question time/Hawaii date, monitoring rules version, bounded-history flag, and saved-data fingerprint. |
| `qa_progress_requirements` | An assigned checklist row's membership, name, status, expected completion date, deadline, and version at question capture. |
| `qa_progress_evidence` | One supplied provider/checklist representation or bounded update/review/manual-edit excerpt with exact source identities, event time and captured review state. |
| `qa_question_plans` | The immutable structured evidence scope, clarification reason, responsibility intent, and planning-model identity. |
| `qa_progress_citations` | One answer claim's exact end-exclusive span in supplied progress evidence, separate from licensing citations. |

The legacy `qa_runs` relation provided the UUID claim and immutable terminal-answer
identity. Current POST requests still default to licensing and the single question
box sends unified mode, but neither mode writes that relation or provides durable
retry semantics. Mixed answers indicate unavailable licensing guidance without
suppressing supported progress. Temporary captures include proposed start/archive
state and question time; checklist rows include exact requirement membership,
status, dates, deadline, version, and captured custom vocabulary identity.
Monitoring is computed using the captured Hawaii date and rules version.
For streamed onboarding or mixed answers, a constructed, cited checklist overview
can precede evidence selection. It is labeled as an answer in progress; the final
response rechecks freshness and supplies the remaining checked content. This
changes delivery timing only, not the schema, authority of evidence, or retention.

Each supplied history row retains exact source update/suggestion/review/edit IDs,
the review state at capture, its actual event timestamp, and supplied excerpt
boundaries. Keep provider and exact requirement ownership enforceable through
relational keys. Bound the supplied set and record truncation; do not represent
an omitted event as absent from all history. Retain attribution text as evidence
without turning names into user accounts or assignments.

An eligible original-note/supporting span is retained separately from serialized
event metadata for handoffs and next actions. A multi-suggestion update cannot
inherit approval from one of its clauses; an approved review supports only its
own requirement's exact original supporting span. Clipped events have no eligible
attribution span. Ambiguous, conflicting and multi-provider reports retain their
evidence and prompt a provider-specific clarification while preserving checklist
facts. Planner reasons and missing-fact descriptions use bounded codes with
server-authored labels. In mixed answers, policy selections render exact quoted
source spans rather than free prose that could invent personal progress.

Progress citations bind a claim to a supplied captured checklist row or history
excerpt with exact support references/spans. Terminal guards require valid progress
or licensing citations for every affirmative claim; quote checks and ownership
foreign keys remain enforced. Unified terminal answers allow up to 240 constructed
and cited claims for larger checklists; licensing generation and legacy terminal
answers retain their 12-claim limit. Legacy persisted captures and terminal answers remain
immutable and follow provider-root cascade deletion. New evidence and answers exist
only in request memory and the active browser dialog.

Pure progress questions must not depend on embedding credentials or published
guidance. Include response provenance only for stages actually
used; existing licensing question history has no application read endpoint. Preserve original evidence
and warn when captured progress differs from current saved versions or when its
Hawaii monitoring date has changed. No provider history is added to the knowledge
corpus. Future authenticated author identities are a separately designed extension
and do not establish responsibility for outstanding work.

### Assigned substeps and reviewed progress target

| Proposed relation | One row stores |
| --- | --- |
| `licensing_step_sets` | An immutable published set version bound to provider type and exact parent requirement definition, separate from parent checklist templates. |
| `licensing_step_items` | One ordered definition/instruction in a set, immutable after publication. |
| `licensing_step_sources` | One item-to-source-passage reference supporting that instruction. |
| `requirement_step_assignments` | A Manager's explicit assignment of one published set to an existing provider requirement, with UUID retry identity; unique by parent requirement. |
| `requirement_substeps` | A provider's saved status and version for one assigned item, unique by assignment/item. |
| `substep_proposals` | Original administrative note, proposed status, and captured saved status/version for one provider-owned substep, with UUID retry identity. |
| `substep_decisions` | One immutable terminal Manager decision for one proposal, preserving original input and actual before/after status/version; proposal reference is unique. |

These are proposed additions, not extra rows in existing LLM suggestions, parent
review decisions, or manual-edit history. Use integer identity resource keys and
distinct UUID request/operation keys consistently with current API conventions.
Use `timestamptz` for moments and `date` for stated effective dates. Required textual
fields are nonblank. Fixed substep statuses are Outstanding, Pending, Incomplete,
and Completed; no waiver or Not applicable status is introduced.

Use composite ownership/membership foreign keys where needed to prevent cross-
provider or wrong-set references, and validate type/definition applicability against
the assigned parent. Declare each FK's deletion policy in the eventual migration.
Shared versions/evidence referenced by progress or QA cannot be deleted; withdraw
or supersede them. Provider-owned additions follow the existing provider-owned
history retention/deletion boundary without introducing a deletion endpoint.

Assignment locks the provider/parent, checks active lifecycle and published-set
applicability, and atomically initializes all items Outstanding. It changes neither
the parent's fields/version nor its fixed template membership. No automatic backfill,
set replacement, removal, or checklist-template upgrade is authorized. The current
synthetic checklist lacks a DEA parent; DEA documents remain searchable, and a DEA
set requires an already assigned, explicitly configured DEA requirement.

Proposal submission captures the authoritative substep state. Decision application
serializes with lifecycle changes and competing substep reviews, checks Manager
role and expected version, and atomically writes the terminal decision plus any
real status/version change. Rejections preserve progress; stale approvals fail;
stale proposals may still be rejected. Real changes increment only the substep
version, leaving existing parent-status concurrency checks independent. Terminal
retries return the original receipt, and conflicting payload reuse fails.

Completion totals are derived from assigned saved substeps. They are separate from
parent completion/monitoring and never mark a dental license Received. No stored
rollup, automatic parent save, substep dates, or recurring task reset is proposed.

## Demo sessions and permanent owner account

The base design is **implemented in migration `20261212000100` and `db/schema.sql`**. The scoped
[design](superpowers/specs/2026-12-12-demo-session-workspaces-design.md) describes
temporary demo workspaces and one privately provisioned permanent username/password
account, sharing one login form. Migration `20261215000100` adds the bounded
second administrator described below. Public registration, invitations, permanent
accounts beyond this pair, and account-administration UI remain outside this target.
Applying the migration to Neon, creating the real account, and deployment remain
separately authorized rollout actions.

- Add `workspaces` with an explicit demo/permanent kind. Preserve existing providers,
  checklists, histories, comments, and status choices in one permanent workspace.
  Each successful demo login receives its own fresh synthetic sample workspace;
  never clone the permanent workspace's mutable data into a demo.
- Store the primary and fixed named administrator in `owner_accounts`, with normalized usernames distinct from `demo`,
  an encoded Argon2id password hash, credential version, and immutable permanent
  workspace reference. Private operator create/reset commands use hidden terminal
  password input; no default credentials, plaintext password column, startup
  provisioning, public creation/reset route, or email recovery is introduced.
- Add `auth_sessions` with a unique random-token digest, a distinct nonsecret
  session-context identity, creation/expiry times, and workspace ownership. Each
  temporary demo workspace has exactly one session; the permanent owner can have
  multiple sessions referencing the same permanent workspace. Constraints enforce
  matching account/workspace kinds and ownership.
- Add required workspace ownership to providers and workspace-level status choices.
  Provider children retain their relational owner chains. Scope request/operation
  retry uniqueness and reads to the workspace, including root UUID lookups; copied
  foreign keys must not expose another workspace's receipts or progress. Require
  the expected session identity as a stale-view check in addition to the cookie,
  including login/logout transitions, so a stale demo tab cannot create records
  using a new owner's cookie after an account switch.
- Keep reviewed provider types, templates, standard definitions, and approved
  licensing sources shared. New provider-only definitions and all custom status
  choices belong to their workspace. Enforce private-definition ownership and
  prevent private definitions entering shared templates/licensing bindings. Existing
  provider-only definitions must not become visible through demo catalogs/reuse.
- Demo logout/expiry deletes only that demo workspace and its complete owned data,
  preserving immutable evidence until its owner is deleted. Permanent-owner
  logout/expiry deletes only sessions. Private password reset revokes all owner
  sessions and preserves saved records. Cleanup never deletes permanent workspaces
  or shared catalogs/sources, and never disables history guards.
- Authorize shared source management only for authenticated owner capability plus
  the simulated Manager role. Demo Manager remains limited to its own onboarding
  workspace and can read published licensing evidence. The simulated role switch
  is still not authenticated staff-role administration.

`auth_login_windows` stores only fixed all/demo/owner minute buckets and counters,
never submitted identities, passwords or IPs. Admission happens before password
work; Argon2id hashing/verification uses bounded workers outside database leases.
Account and workspace transaction locks serialize reset, logout, cleanup and saved
work; each business transaction revalidates the captured session. Reads, retry
receipts and writes all require explicit workspace access. Child audit ownership
derives solely from its provider, enforced by composite foreign keys. Existing
immutable histories retain their values and IDs during backfill.

Logout commits server revocation without expiring the fixed-name cookie in its
response: an older delayed response must not erase a newer login's cookie. The
retained opaque value has no server authority and is replaced at next login or
normal expiry. This supersedes the scoped design's immediate-cookie-clearing
detail while preserving its server deletion and stale-session boundaries.

Forward dbmate migrations, upgrade/backup rehearsals, isolation tests and deletion
races run only on disposable PostgreSQL. Live availability depends on the explicit
coordinated cutover; the generated snapshot is not evidence of Neon migration.

### Bounded second permanent administrator

The [shared persistent administrator design](superpowers/specs/2026-12-15-shared-persistent-admin-design.md)
defines one bounded additional account, `demo-persistent-storage`, sharing the
existing permanent workspace with the primary account and retaining the same
application capabilities. This is implemented in migration `20261215000100` and
`db/schema.sql`; that does not establish that Neon has been migrated.

The singleton account bound is replaced with two unique immutable account kinds,
`primary` and `persistent_demo_admin`; only the second kind may use the fixed new
username, and it must use that name. Preserve the existing primary account,
workspace, saved records and sessions. Keep separate password hashes, credential
versions and account-scoped session revocation. Neither logout nor expiry deletes
the shared permanent data. Temporary public demo deletion remains unchanged.
Neon migration, real-account creation and deployment require their separate concrete
rollout review. Additional accounts beyond these two remain outside the target.

## Public demo abuse protection

The [public demo abuse design](superpowers/specs/2026-12-13-public-demo-abuse-design.md)
governs Turnstile-verified demo login, shared admission limits, bounded demo data,
reliable expiry cleanup, and operator-controlled revocation on the existing Cloud
Run deployment. Repository code implements this target; this does not establish a
live migration or authorize migrating Neon or deploying cloud resources.

The schema foundation is implemented in
`db/migrations/20261213000100_public_demo_limits.sql` and the generated
`db/schema.sql`: shared disabled-by-default demo control, immutable captured
session generations, workspace usage counters, four reusable AI slots, and
expiring challenge digest storage. New login transactions cap retained demo
workspaces at 50 and initialize sample provider usage. Generation checks apply to
session resolution and scoped transactions; legacy demos are backfilled at
generation zero and cannot authenticate through the new code. Permanent sessions
and data are preserved. Storage counter charges are atomic with provider/update/
comment/edit/choice creation, after receipt matching and input/scope/version
validation. Archived providers retain their capacity, and inline review/edit
comments remain in their existing records. Demo text/checklist bounds and a
64 KiB received-JSON-body limit are implemented without changing permanent
contracts. AI admission atomically combines the 20-submission lifetime allowance,
five-per-minute rate and one-per-workspace/four-global expiring leases. New saved
update claims commit their snapshot/storage charge/admission together; matching
receipts do not reserve again. Temporary questions preflight scope before admission
and create no question-owned writes. Work has a 90-second deadline and 120-second
lease expiry; release checks the exact slot generation. A deleted workspace leaves
its slot occupied until exact release or expiry so cancellation cannot immediately
overlap replacement work. Demo login verifies Turnstile before password comparison
and commits a SHA-256 replay claim with workspace creation under the capacity gate.
Claims expire after five minutes and are capped at 180; failed initialization rolls
them back. Only digests and expiry are stored. Owner login does not depend on the
challenge service. Private disable/enable/status commands update the shared control
state without a public endpoint. Bounded draining attempts at most 100 demo
workspaces under a 60-second budget, skips unavailable ordered locks and advances
its cursor, rechecks expiry/generation after locks, and prunes expired digests.
Expired personal-session cleanup shares the budget while preserving permanent
data. Aggregate backlog counts reflect the last bounded read; expired and revoked
counts may overlap. The job template and operational runbook are implemented
artifacts; Turnstile keys, Neon migration, Cloud Run deployment, Scheduler/job setup,
smoke checks and explicit demo enable remain separately verified operational work.
The snapshot is not evidence of a live Neon migration.

The implemented schema adds cascading per-demo-workspace aggregate usage counters and expiring
AI admission metadata, a singleton demo enabled/generation control captured by
demo sessions, bounded global lease slots, and an expiring digest-only accepted
challenge replay guard. Concrete DDL/constraint names are in the migration and
implementation plan. Permanent sessions and source material do not consume demo quotas.

Counters contain no question text, answers, UUIDs, plans, evidence, citations,
or question associations. The temporary-question/no-new-question-owned-writes
boundary remains in force; operational lease generations cannot recover answers.
Workspace admission and retained-data limits are serialized across instances;
receipt reconciliation precedes new-write limits, and capacity checks commit
atomically with their writes. Expired/revoked demo deletion cascades usage records
without deleting permanent data. `docs/proposal.md` remains unchanged.

## Future work and boundaries

The implemented application uses the bounded **Demo sessions and permanent owner
account** design above.
Managed external sign-in, permanent users beyond the named pair, staff memberships, and
authenticated Manager/Proposer role mapping remain deferred. Current simulated
roles are not real access control.

Do not add real employee data, provider-profile editing, provider version upgrades,
post-creation requirement additions/removals or other checklist exceptions,
archive-event history, document uploads,
forwarded-email processing, automated reminders, model routing, stored completion
flags, or stored dashboard counts. Licensing substeps remain proposed. Source management, scope filtering and indexing
are implemented, along with cited question generation and answer retention. Completion and
Hawaii-date deadline monitoring stay derived from saved statuses and deadlines.

The forward migration, data transformation, integer API contracts, captured-state
queries, programmatic template configuration, and lifecycle race guards are
implemented for existing workflows. Their local cutover/backup rehearsal and
operational gates are described in `docs/database-cutover.md`. These preserve
complete captured context, retry safety, immutable historical references, and
provider-scoped deletion. Live migration and future action controls remain
separate release decisions.

## Required migration review before execution

Read each eventual migration line by line against this checklist **before running
it**. This target design is not a claim that unwritten migrations pass the checks.

| # | Check | Defect to look for |
| --- | --- | --- |
| 1 | Every table has a primary key | Missing PRIMARY KEY; also verify the required integer identity or composite-junction form |
| 2 | Every relationship is a foreign key | A child stores a parent's name instead of referencing its ID |
| 3 | No column stores a list | Comma-separated values, relationship arrays, or nested JSON collections |
| 4 | Required columns are NOT NULL | Needed values can be NULL without a deliberate conditional rule |
| 5 | Values that must not repeat are UNIQUE | Duplicate normalized catalog names, versions, or retry identities are possible |
| 6 | A junction table cannot hold a pair twice | Missing composite PRIMARY KEY on its two relationship keys |
| 7 | Filter/join columns have index coverage | A used foreign-key column lacks a suitable leading-column index; count covering primary/unique indexes |
| 8 | Every table is needed by the approved scope | No current or explicitly agreed target feature reads, writes, or checks it; deferred login tables are an example |
| 9 | Moments use timestamptz; calendar dates use date | A resolved date or timestamp is stored as text; original date wording is legitimately text |
| 10 | Column types match their values | An arithmetic version counter is text, or an identifier type disagrees with its referenced key |
| 11 | Every foreign key states ON DELETE explicitly | A deletion policy is left to PostgreSQL's default |

Also verify nonblank and fixed-value checks, named row-purpose comments, immutable
version/history rules, ownership constraints, and preservation of other providers
and shared catalogs during deletion. Use `DBMATE_NO_DUMP_SCHEMA=true` for credentialed
connections and explicit no-dump migration commands. Generate schema snapshots only
from passwordless disposable local PostgreSQL. Keep credentials in `.env`; automated
tests use guarded disposable test databases and never the Neon application database.
