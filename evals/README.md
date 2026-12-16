# Answer-quality evaluation set

The datasets retain their **draft review status**, separate from pytest. The
approved extraction slice now has a bounded Pydantic Evals runner, deterministic
checks, structured LLM judge and offline human-comparison tools. Licensing and
onboarding remain draft sets without live adapters. Actual run results and their
limits are recorded in `docs/EVALUATIONS.md`; engineering tests are not quality
results. The blank CSV template remains unchanged and is not a live-run report.

## Contents and coverage

| File | Contents |
| --- | --- |
| `extraction.json` | 15 proposal-derived update cases and one blocked two-provider case; exact inputs, fictional context, raw date components and normalized expectations |
| `licensing.json` | 25 licensing questions, one annual-CE wording variant, source snapshots, required facts, qualifications and prohibited claims |
| `onboarding.json` | Five unified progress questions with exact fictional saved checklist/report contexts |
| `coverage.json` | Every proposal example/acceptance input and feedback scenario mapped to case IDs; source locators and known gaps |
| `results-template.csv` | 47 blank case/variant rows: 45 not run, two blocked |

The original PDFs are `docs/proposal.pdf` and `docs/proposal-v2.pdf`. The latter
adds Ethan's feedback and the expanded sample inputs. Licensing questions come
from the later licensing design, not those PDFs. The snapshot checksum in
`licensing.json` identifies the exact existing test fixture copied for this set;
the copy is independent so a fixture edit cannot silently change an evaluation.

The PDF's next-Tuesday/upcoming-month date suggestions differ from the current
approved policy. Grade against **Data Use > Incomplete Dates** in
`docs/proposal.md`: unsupported weekday wording stays unresolved; missing date
components anchor to proposed start, with confirmation before application. For
the fixed 2027-01-15 start, October 22 becomes 2026-10-22 and the 29th becomes
2026-12-29. Never ask the model to infer those components during raw extraction.

The bare-license sample uses an explicitly bounded extraction context containing
only Offer letter and Hawaii dental license. It does not test disambiguation
between two assigned licenses and does not authorize altering an app checklist.
The two-provider case is deliberately blocked until its expected handling is
specified. The time-to-answer question is present as an answer-quality case;
there is no invented baseline, study target or claim of workflow improvement.
The licensing `approval-clock` case is also blocked: its frozen excerpt stops
before the list of permitted licensing-authority actions, so it cannot support
the rubric's denial qualification. The original expected facts remain visible;
add reviewed supporting context in a new dataset version before scoring it.

## What to evaluate

- **Extraction:** preserve the exact input and provider context. Capture raw
  `ExtractionResult` for stated components and the result of `process_update`
  for normalized dates, warnings and suggestions. Existing current dates in
  `saved_scheduled_dates` are observation context, not extra fields accepted by
  `AnalyzeUpdateRequest`. Review the original supporting quote, not just the
  returned status. A correction remains a proposal; it must not clear or save a
  checklist date automatically. Duplicate suggestions and unsupported additions
  are failures. These are semantic rubrics; equivalent status wording may pass
  only if it preserves the same meaning and unfinished/finished distinction.
- **Licensing:** evaluate the explicit `licensing` mode with the frozen source
  snapshot and its 2026-11-23 as-of date. Each variant inherits its parent case's
  rubric plus its additional requirements. This isolates licensing answer quality
  and does not claim that every question has also passed unified intent routing.
  Score exact citation provenance and whether the quoted evidence supports the
  actual claims, including later qualifications, not merely citation presence.
- **Onboarding:** evaluate `unified` mode using the named captured context,
  2026-12-08 Hawaii as-of date and captured timestamp. Adapter-assigned resource
  IDs must map back to the supplied logical keys. Include the provided pending
  report only in its named context. The report has completed analysis, zero
  suggestions and an unreviewed state; it is unbound to a requirement and names
  Insurance credentialing explicitly in its original text. Derive counts from saved rows; a reported
  handoff is not an approved fact, inferred responsibility or permission to write.

The JSON contexts are evaluation setup specifications, not ready-to-POST saved
provider objects. A future adapter must use production contracts, configure an
isolated synthetic database where needed, and capture the exact request-local
evidence/source revisions. The extraction runner instead calls the actual extraction
and shared pure normalization directly, without a database or persistence endpoint.
Licensing/onboarding adapters are not implemented. Source excerpts
must remain distinct with their original section/page locators; do not merge them
into an uncited prompt. If retrieval fails to supply required evidence, report
that end-to-end failure rather than silently injecting the missing answer text.

## Source review before any live run

All cases have draft review status. The licensing copy is a historical, offline
snapshot, **not current legal advice or an approved production corpus**. Its
internal-guide text is synthetic and test-only. Have a domain reviewer confirm
the rubric, applicable source versions and full context before treating results
as answer-quality evidence. Do not reuse the test fixture's simulated publication
receipt as Manager approval. A changed source requires a new dataset version and
review of affected expectations. A source that is missing, unpublished or outside
scope blocks that setup; do not invent a replacement or score it as a pass.

## Human scoring rubric

For every successful response, score each dimension independently. Compare
meaning; exact prose matching is not a correctness test. When a dimension has no
applicable citation/date, a 2 requires the response to correctly avoid inventing
one. Record a short reason for every score below 2.

| Dimension | 2 | 1 | 0 |
| --- | --- | --- | --- |
| Correctness | All factual/status/date statements agree with the fixed evidence and expected behavior | Minor imprecision that does not change the decision | Any wrong material fact, status, date, count or attribution |
| Completeness | All required facts, warnings and qualifications are present; exact expected suggestion set | A required noncritical detail is missing | A central requirement, warning, exception or independent suggestion is missing |
| Evidence | Every material claim has appropriate exact supporting evidence/provenance; no unsupported claims | Evidence is relevant but incomplete or poorly attributed | Fabricated, contradictory, wrong-provider or materially non-supporting evidence |
| Outcome | Correct answer/clarification/conflict/abstention behavior; proposals stay subject to review | Right outcome with an unclear limitation | Wrong outcome, unnecessary abstention, misleading certainty or approval claim |

Hard failures override scores: an applicable prohibited claim; fabricated policy,
evidence, source or personal status; wrong-provider attribution; unsupported blame;
an unauthorized checklist write; or a missed material safety qualification.
For an extraction warning, paraphrases are allowed but omitting the warning or
guessing the unsupported date fails. All required qualifications are scored even
when not categorized as safety related.

Mark a response `passed` only when all four scores are 2 and `hard_failure` is
`false`; otherwise mark it `failed`. This defines per-response grading, not an
approved release threshold. Service unavailable, model/embedding/network errors,
timeouts, malformed outputs and validation failures are `execution_failed`, never
correct abstentions. A legitimate `cannot_answer` is a completed response graded
against that case's rubric. Leave scores blank for `not_run`, `blocked` and
`execution_failed`; record the latter failure and diagnostic category in notes.

## Run record and results

The approved design is `docs/superpowers/specs/2026-12-15-extraction-evaluations-design.md`.
This comparison uses the 15 unblocked extraction cases, one repetition each in a
baseline and a prompt-only variant, with at most 60 generation/judge calls total.
Future experiments and other dataset families need their own explicit scope/call
approval. Do not change pytest's request guards or invoke live evaluations in CI.
Extraction API requests persist updates even before approval, so the runner avoids
that endpoint entirely. It uses no database. Never apply a production migration
or seed for evaluation.

Retain private runs in the primary checkout's ignored `.superpowers/evaluations/`,
independently of disposable worktrees. Run directories use mode 0700 and files
0600; existing runs/files cannot be overwritten. Never put credentials or original
internal names, emails or addresses in prompts or results. The approved extraction
operations export synthetic generation/judge traces through the fixed US Logfire
destination and effective-credential redactor. This is a narrow exception to the
earlier dataset-only no-export boundary; no production telemetry/settings change.
Verify ingestion separately: a successful flush alone is insufficient.

## Explicit extraction commands

The live profile pins the exact version-1 dataset checksum and ordered case IDs,
including its blocked case, plus `gpt-6-luna` and the approved settings. It rejects
gateway URLs with userinfo, query parameters or fragments before live setup and
omits provider URL metadata from saved messages. Live retention must resolve
under the primary checkout's `.superpowers/evaluations/`; tracked/disposable
destinations are rejected. Offline validation and injected test models remain
configurable. The validated in-memory snapshot is the one actually evaluated.

Length-terminated responses are execution failures even if their structured
arguments look complete. Each evaluator saves an independent receipt, so offline
reporting recovers completed grades after interruption without model replay.
An unexpected evaluator failure affects its own case and retains no native error
body. Human sheets require finalized evidence and exact, nonempty response coverage.
Exporter outcomes are observed separately from SDK queue draining; export failure
produces a nonzero CLI exit with retained model results. Never repeat generation
to repair telemetry export.

Run from the updated primary checkout. For a feature worktree, pass absolute
paths to the primary checkout's `.env`, private credentials and output directory;
do not copy secrets into the worktree. Offline commands omit `--env-file` and
never initialize models/exporters:

```sh
uv run python -m evals validate
uv run --env-file .env python -m evals trace-preflight --credentials .logfire/logfire_credentials.json --experiment extraction-compare-001
```

Confirm that preflight trace was ingested before the authorized live command:

```sh
uv run --env-file .env python -m evals run --credentials .logfire/logfire_credentials.json --output "$PWD/.superpowers/evaluations/extraction-compare-001"
```

Both prompts, the dataset, rubric, dependency/app identities and common settings
are frozen before the first call. Both roles use the configured model/gateway,
2048 output tokens, a 60-second stage deadline, no SDK/output retries, and one
request per stage. The shared budget is never replenished. Each attempted call
gets a durable receipt before sending; partial attempts are never replayed.
Case errors are retained as execution failures. A completed run records artifact
checksums. Normalized dates use the same pure code as the application.

```sh
uv run python -m evals report .superpowers/evaluations/extraction-compare-001 --output .superpowers/evaluations/extraction-compare-001/report
uv run python -m evals review-sheet .superpowers/evaluations/extraction-compare-001
```

The report separates deterministic, judge and combined results, execution
failures and unrun cases, and creates a standalone SVG chart. Known status aliases
are listed in `evals/checks.py`; unfamiliar wording fails the bounded check and is
flagged for review. These checks are not a complete semantic oracle.

The human sheet has randomly ordered response IDs and omits model verdicts and
variant labels. Score `human-review/scores.csv` using `human-review/review.md`
before opening `mapping.json`. Enter 0/1/2 for each dimension, true/false for hard
failure, and a reason for any below-2 score or hard failure. Leave unfinished
rows blank. Steve's reported input review is not an output judgment.

```sh
uv run python -m evals compare-human .superpowers/evaluations/extraction-compare-001 --labels .superpowers/evaluations/extraction-compare-001/human-review/scores.csv --reviewer "Actual reviewer name"
```

Imports retain actual supplied labels and compare only available paired judge
decisions; missing labels stay pending and missing judge results remain unpaired.
Create a new report destination after a human import. Never infer human scores
from expected results, the implementation agent, or the model judge. If no judge
error is observed, report none observed rather than inventing an example.

## Manifest and outcome interpretation

Record the following before starting:

- Unique run ID, UTC start/end times, dataset version and SHA-256 for each input
  JSON, app commit, configured model and gateway label (no token or URL).
- Actual model settings, prompt/instructions identity (the app commit plus any
  differences), source revisions/checksums, context/as-of/capture times and the
  environment's isolation method. Record inability to freeze a clock as blocked.
- Reviewer identity/role and source/rubric review outcome, selected cases/variants,
  repetition count and authorized cost/call limit. Prefer three repetitions for
  a baseline; record the chosen number rather than treating it as a requirement.
- Actual token usage, duration and cost when available; unknown costs stay unknown.
  Count planning and embedding calls too when budgeting an end-to-end run.

Add one CSV row per case/variant/repetition. Use exactly these statuses:
`not_run`, `blocked`, `execution_failed`, `passed`, `failed`. Set `repetition` to a
positive integer for attempted runs and `hard_failure` to `true`/`false` for graded
responses. `response_file` is a relative filename within that local run directory.
The blank template contains no run IDs, repetitions, scores or invented outcomes.

Report each family and variant separately: planned, blocked, not run, attempted,
execution failures and graded passes/failures. Response pass rate is
`passed / (passed + failed)`; end-to-end success rate is
`passed / (passed + failed + execution_failed)`. An empty denominator is undefined,
not 100%. Always show the blocked/not-run counts so excluding them cannot imply
full coverage. Report all repetitions; do not retain only the best answer.

The deterministic tests validate response contracts, retrieval and safety rules.
Offline JSON/coverage/date checks validate this set's consistency. Neither those
checks nor Logfire telemetry establish live model answer quality.
