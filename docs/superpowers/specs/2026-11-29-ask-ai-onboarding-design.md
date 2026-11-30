# Ask AI for licensing and onboarding progress

## Intent and scope

Replace every **Ask about this requirement** action and the checklist-heading
Ask AI action with one **Ask AI** launcher fixed at the bottom right. Users can
ask licensing questions, request an onboarding summary for the selected fictional
provider, and ask what or who is holding up progress. This extends the centralized
tracker in `docs/proposal.md`, which remains unchanged.

The user specified that a person may be named when saved evidence identifies
their role. Future signed-in users will also make update authors identifiable.
Update authorship and responsibility for outstanding work are separate facts:
recording an update does not establish responsibility for a delay. Real users,
sign-in, assignment fields, and real employee data remain future work.

This design proposes extending the documentation-only scope and launcher in
`2026-11-22-licensing-knowledge-design.md`. Its reviewed-source, citation,
provider-type, retention, and read-only-answer safeguards continue to apply.
The proposed persistence changes are recorded under **Unified Ask AI evidence
target** in `docs/database-design.md`; they are not implemented schema.

## Approaches

- **Recommended: one question box with evidence selection.** A bounded structured
  question plan selects saved onboarding facts, reviewed licensing documentation,
  or both. Mixed questions can combine an outstanding license status with its
  documented prerequisites. The user does not have to select a mode.
- **Alternative: Licensing and Onboarding modes.** Makes the evidence choice
  explicit but adds a decision before asking and handles mixed questions poorly.
- **Alternative: send all records and documentation for every question.** Avoids
  question planning but adds unrelated evidence, retrieval dependencies, and
  unbounded history. Exclude this approach.

The recommended approach uses the existing generation gateway and model. Selecting
evidence is not local/cloud model routing or an OpenCode integration.

## Launcher and explanation

- Keep **Ask AI** visible at the bottom right, clear of page actions and mobile
  safe areas. Disable asking until a provider is selected and coherently loaded.
  Both simulated roles may ask, including for archived providers.
- Place a separately focusable **?** beside the launcher, labeled **About Ask AI**.
  Show its explanation on hover, keyboard focus, and tap; support dismissal.
  The explanation says: “Ask about licensing requirements or the selected
  provider's onboarding progress. Answers use approved licensing sources and
  saved records, cite their evidence, and do not change the checklist. People
  are named only when saved evidence identifies their role.”
- Reuse the native Ask AI dialog and its question history, close/focus behavior,
  provider-change isolation, and read-only UUID recovery. Do not launch a nested
  dialog from requirement history. Remove per-requirement question actions and
  their browser binding fetch; keep licensing bindings for retrieval and source
  administration.
- Show the selected provider and the answer's captured date/time. Update the
  dialog description, placeholder, submit label, and examples to cover both kinds
  of question, including “Where are we with this person's onboarding?” and
  “Is anyone holding up onboarding?”

## Evidence and answers

1. Claim the request UUID and capture a coherent server-side provider/checklist
   snapshot before any model call. Include proposed start, archive state, exact
   assigned requirements, statuses, expected completion dates, deadlines, and
   versions. Derive monitoring with the existing plain-Python rules and Hawaii
   as-of date; the model does not calculate completion or overdue counts.
2. Capture a bounded set of the selected provider's saved administrative evidence
   and review/edit history. Saved checklist values govern current progress.
   Pending, rejected, failed, and unfinished analysis are not approved progress;
   preserve those distinctions when describing a reported handoff.
3. Run one tool-free structured question-planning call to select onboarding,
   licensing, mixed, clarification, or unsupported intent. Retain its result.
   Reject requests for other providers, writes, or unavailable external records.
   Ambiguous intent requests clarification rather than guessing a personal fact.
4. For licensing or mixed intent, use the existing scope-filtered hybrid retrieval
   and reviewed-source validation. Pure onboarding answers do not require a
   published corpus or embedding-service availability. Load embedding/model
   adapters only when their branch needs them.
5. Generate one structured answer from only the captured evidence. Release all
   database connections before both model calls and embedding requests. Allow at
   most two generation requests, with no automatic retries or tools. Planning or
   generation failure yields the retained Service unavailable outcome.
6. Validate each claim against supplied evidence before terminal persistence.
   Licensing citations retain their exact passage spans. Onboarding citations
   identify exact captured checklist rows or saved history excerpts, with IDs,
   timestamps, review state, and requirement/version context. Generated numeric
   and date claims must agree with the captured facts and Python monitoring.
7. Persist the plan, supplied progress evidence, answer, and citations. A repeated
   UUID reads the same processing/terminal receipt without recapturing or replaying
   calls. Preserve existing historical licensing answers and their citations.

Summaries state completed, outstanding, overdue, and uncertain items, proposed
start date, and relevant recorded next actions. Unknown deadlines and dates remain
unknown. Outstanding work does not establish a causal dependency or readiness to
practice. Identify a dependency only when evidence explicitly establishes it.

For a person/team attribution, cite the exact saved wording identifying that
person/team's role in the remaining work. Use factual language such as “The saved
update says HR is waiting for Sam's form”; do not infer blame, intent, or causation
from an overdue date, an author's identity, a job title, or document contact text.
If the evidence records only a role, name the role without inventing a person.
If responsibility is not recorded, say so and list the outstanding requirements.
Unreviewed reports must be labeled reported/unreviewed, not confirmed current
responsibility. Contradictory or ambiguous handoffs require clarification.

Only the selected provider's facts may support an answer. For the unresolved
multi-provider-message case in AGENTS, this slice does not support attribution
from a note about multiple providers: withhold that attribution, explain the
ambiguity, and request a provider-specific update. Continue to show the selected
provider's saved checklist facts. Do not assign another provider's people or work.

History selection must be bounded and transparent. Capture the full checklist;
select up to 50 recent history events, ordered by actual review/edit/submission
time with stable ID ties, with at most 24,000 supplied history characters. Retain
which events/excerpts were supplied and flag truncation. A question requiring
omitted evidence requests more information rather than asserting no such event
exists. Source policy passages retain their existing independent limits.

If licensing retrieval fails for a mixed question, a partial answer may present
supported saved progress while clearly identifying unavailable licensing guidance.
It must not convert an outage into a claim that no licensing requirement exists.

## Persistence, freshness, and future users

Retain normalized progress snapshots and citations separately from the licensing
corpus. Provider records and staff mentions are never embedded into that corpus.
Extend claim-integrity guards so every affirmative claim has valid licensing or
progress evidence; preserve terminal immutability, provider ownership, cascade
deletion boundaries, and existing UUID identities.

Compare captured checklist/history versions and the Hawaii monitoring date on
finalization and read. Label changed progress **Earlier onboarding snapshot**;
show its captured timestamp and require an explicit new question for current
facts. Keep licensing-source freshness warnings distinct. Never regenerate a
historical answer automatically or replace its captured evidence with live rows.

Future authenticated update authors can be retained as evidence provenance when
that feature is separately designed. This change must not fabricate missing
authors, backfill users from free text, add accounts, or treat “submitted by” as
“responsible for.” Existing simulated Manager attribution remains labeled.

Implement dbmate migrations and generate `db/schema.sql` only after design
approval. Applying migrations to Neon or production is a separate authorization;
design approval and automated local migrations do not authorize it.

## Verification

Use synthetic data and disabled real model requests in unit, PostgreSQL, and
real-browser tests, locally and in CI. Cover the original licensing answers and
citations; onboarding-only answers without guidance/embedding configuration;
mixed and unsupported questions; monitoring agreement; explicit named/team roles,
unknown responsibility, author-versus-responsibility, unreviewed/rejected reports,
contradictory handoffs, ambiguous multi-provider notes, bounded history, prompt
injection, exact evidence ownership, historical freshness, duplicate UUIDs,
concurrency, interrupted/lost responses, role/archive access, keyboard/tap help,
mobile layout, and removal of every per-requirement action. No answer changes
provider progress. Run Ruff, mypy, the full disposable-PostgreSQL suite, fresh code
review, and PR CI before reporting implementation complete.
