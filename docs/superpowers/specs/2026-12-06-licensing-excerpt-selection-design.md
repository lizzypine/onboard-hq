# Server-owned licensing excerpts

Ask AI can reject a licensing answer because a generated quotation is absent
from its cited passage or repeated without a valid position. Select server-owned
excerpt IDs instead of asking the model to reproduce text and count characters.
This implements evidence-backed answers in `docs/proposal.md`, which stays unchanged.

## Approach

Use a bounded request-local catalog of exact excerpts from only the passages
already selected by retrieval. Prompt-only instructions leave copying/counting
errors possible. Fuzzy matching or replacing a rejected quote would weaken the
existing evidence contract. The selected approach removes those generated fields
and retains the exact validator on server-assembled citations.

The catalog contains the whole passage and up to fifteen consecutive text parts
split at sentence, semicolon, or newline boundaries. Parts partition the original
text without trimming, normalization or omitted characters. Stop splitting after
fourteen boundaries and retain the remaining tail as one part. Skip boundaries
that would produce whitespace-only parts. A single whole-passage part shares its
whole-passage ID instead of creating a duplicate span. IDs identify the chunk and
whole passage or numbered part; they are resolved only against this request's
catalog. Repeated words in different parts have different IDs and exact positions.

Keep retrieval's twelve-passage and 24,000-character context limits. Each passage
must be nonblank and at most 1,400 characters, matching extraction and citation
bounds. Reject invalid/duplicate selected chunks rather than truncating content.
The catalog has at most sixteen entries per passage and 192 total. The prompt
shows the whole-passage ID and each consecutive part's ID/text once, preserving
full context without duplicating source text or displaying character arithmetic.

## Generation and validation

Licensing generation returns the existing outcomes, claim text, qualifications
and lists of excerpt IDs. Mixed-policy selection returns outcomes, missing-fact
codes and excerpt IDs, with no free policy narrative. Neither schema accepts
generated licensing quotes, offsets, passage IDs or source metadata. Progress
and handoff evidence contracts remain unchanged.

Licensing instructions make the existing eight-citation-per-claim limit explicit.
Prefer a whole-passage ID when supporting text spans many parts of that passage;
if evidence from multiple passages still exceeds the limit, split the claim into
smaller supported claims. Preserve supporting evidence, exceptions and
qualifications rather than dropping them to fit. This guidance does not guarantee
model compliance: over-limit output remains invalid, with no automatic retry.

Python resolves selected IDs to immutable catalog entries and builds the existing
`CitationRef` and `AnswerDraft` contracts. Unknown IDs, IDs outside the supplied
context, duplicate spans and invalid outcomes remain failures. Run the existing
strict `validate_answer` before publishing anything. Keep complete policy answers
and later exceptions/conflict qualifications together. Exact citations alone do
not prove semantic entailment; retain the reviewed-source acceptance evaluation.

This supersedes model-supplied licensing quote/offset generation in the earlier
licensing and mixed-answer designs and the licensing offset-repair design.
The exact resolver remains available for direct/legacy citation validation;
the question generation paths use only excerpt selections. Public requests,
responses, citation locators, retained originals and the browser remain compatible.

## Boundaries and verification

Keep the gateway, model, one-call licensing limit, two-call unified limit, no
automatic retries, retrieval eligibility, freshness checks and temporary answers.
Add no database/schema changes, corpus changes, question-owned writes or model
calls. The **Temporary questions and legacy citation relations** section of
`docs/database-design.md` remains unchanged. Log only fixed diagnostic labels;
never include excerpts, IDs, questions, prompts, credentials or exception payloads.

Use TestModel with real requests disabled. Cover Unicode, repeated text, exact
partitioning and bounds, unknown/unselected IDs, duplicate selections, malformed
generated fields, outcome consistency, and licensing/mixed JSON and NDJSON.
Preserve exception/conflict evaluation, source locators and freshness behavior,
no question retention, and real-browser citation rendering. Run Ruff, mypy, the
full disposable-PostgreSQL suite, independent review and PR CI. A live reproduction
after the user merges/deploys remains separate from automated tests.
