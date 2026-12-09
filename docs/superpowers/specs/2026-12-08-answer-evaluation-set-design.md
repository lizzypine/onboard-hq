# Separate answer-quality evaluation set

Create a versioned, offline evaluation package under `evals/` for the proposal's
synthetic extraction examples, the existing 25 licensing questions, and selected
onboarding-progress questions. This is a dataset and human scoring protocol, not
a live-model runner or an automated answer-quality claim.

## Approach and scope

Use separate JSON datasets with explicit fictional contexts and expected behavior,
a proposal coverage map, and a blank per-case scoring template. Keeping this in
pytest would continue substituting TestModel responses and would not measure live
answer quality. Adding an automatic LLM judge or live runner would add cost,
configuration and scoring decisions outside the requested evaluation set. The
selected file-based approach is an implementation choice within the requested set.
No product code, dependencies, database schema or model configuration changes.

## Cases and authority

Extraction includes the PDF's combined example, nine Sample Input Set rows,
failure case, three acceptance inputs, and the diagram's two-requirement example.
Retain duplicate intent where the original wording differs and map each origin.
Fix fictional context and dates; score raw stated date components separately from
the application's normalized result. `docs/proposal.md` stays unchanged. Its
current incomplete-date policy supersedes the revised PDF's today/upcoming-month
wording: next Tuesday is unresolved; day-only dates anchor to proposed start.
Include the suggested two-provider message as blocked/unscored until its behavior
is specified; do not imply support or silently drop the coverage gap.

Copy the existing licensing fixture's 25 cases and reviewed offline passages into
an independent snapshot, retaining source revisions, hashes, as-of date, expected
outcomes, required facts, qualifications and prohibited claims. Identify the
origin as the later licensing design, not the proposal PDF. Internal passages are
synthetic and test-only. This dataset is draft evaluation material, not Manager
publication or a current legal-policy assertion. Add the user's annual CE wording
as a variant of the existing CE case, with its biennial/new-license qualifications.
Onboarding cases use explicit saved fictional checklist/history evidence and
must distinguish approved progress, reported handoffs and unknown responsibility.

## Scoring and execution boundaries

Score each returned response for correctness, completeness, evidence support and
outcome appropriateness using 0/1/2 anchors and documented failure gates. Do not
score wording identity. A crash or Service unavailable is an execution failure,
not a correct abstention. Blank/not-run rows remain unrun, not zero or passed.
Record model, gateway label (no URL/token), app commit, dataset/source identity,
settings, captured times, repetitions and actual usage/cost when available.
Never treat deterministic tests or Logfire traces as semantic evaluation.

This change makes no live calls and grants no future live-run authorization.
Future runs need separate authorization, synthetic inputs only, and an isolated
local evaluation database rather than Neon or the application database. Extraction
API runs can save updates/suggestions, so even unapproved runs need isolation.
Do not put credentials, original internal contacts/addresses, real providers,
or raw run output into git. Review/reconcile source applicability before running;
record unavailable/unpublished contexts as blocked rather than inventing evidence.

## Verification

Validate JSON and CSV syntax, unique IDs, every proposal reference, all 25 licensing
IDs, exact source quote support, provider requirement scope, expected partial-date
normalization, progress counts and blank result status. Review dataset fidelity
independently. Run required Ruff, mypy and full pytest, plus PR CI; these validate
repository integrity only, not live model answer quality.
