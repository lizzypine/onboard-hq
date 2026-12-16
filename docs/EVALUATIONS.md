# Extraction evaluations

## Scope and source review

This comparison evaluates the 15 existing unblocked extraction cases. The two-provider case stays blocked. Licensing, retrieval, unified Ask AI, persistence and manager-review behavior are outside this benchmark. All providers and updates are synthetic.

Expected results were checked against the proposal examples and acceptance scenarios, exact original supporting text, assigned requirement scope, production Pydantic contracts and the approved incomplete-date policy. Day-only dates anchor to proposed start; next Tuesday and yesterday remain unresolved with warnings. Existing dataset review status remains draft.

The user reports that Steve reviewed the synthetic examples and requested a quick way to ask where a person is with onboarding. This is recorded as workflow feedback; his role/date, message-level realism confirmation and specific wording changes have not been supplied. The input review sheet collects that missing detail. His input review is separate from output scoring.

| Case | Expected result |
| --- | --- |
| `update-combined-example` | Hawaii dental license: Received; Drug screening: Scheduled; Insurance credentialing: Submitted; approval remains pending; State NED license: Outstanding |
| `update-license-received` | Hawaii dental license: Received |
| `update-screen-date` | Drug screening: Scheduled |
| `update-credentialing-submitted` | Insurance credentialing: Submitted |
| `update-ned-waiting` | State NED license: Outstanding |
| `update-two-requirements` | Offer letter: Signed; Hawaii dental license: Received |
| `update-date-unknown` | Drug screening: Scheduled |
| `update-relative-tuesday` | Drug screening: Scheduled |
| `update-corrected-day` | Drug screening: Scheduled |
| `update-credentialing-reversal` | Insurance credentialing: Incomplete |
| `update-vague-with-start` | No suggestions; insufficient information |
| `update-acceptance-license` | Hawaii dental license: Received |
| `update-acceptance-multiple` | Drug screening: Scheduled; Insurance credentialing: Submitted |
| `update-acceptance-vague` | No suggestions; insufficient information |
| `update-diagram-example` | Drug screening: Completed; State NED license: Outstanding |

Dataset version: `1`; SHA-256: `90f90b101d1d82b65c4cf94ab2ac06e0401ca6dbeee7de94be044001757feda2`.

## Controlled comparison

Baseline: current `app.agent.INSTRUCTIONS`. Variant: append the exact corrections/status-reversal guidance in the approved design. Both prompts are frozen before generation; no tuning after baseline results. The configured model and judge are gpt-6-luna, reasoning effort none, 2048 output tokens, 60-second stage deadline, zero SDK/structured-output retries, one repetition of each case per run, and at most 60 model calls total. Unspecified sampling settings retain provider defaults and are not represented as known effective values.

The deterministic checker and four-dimension 0/1/2 LLM judge are reported separately. Combined passing requires both, all judge dimensions equal to 2, and no hard failure. Execution failures are separate from ordinary negative scores. Unknown status wording is flagged for review rather than assumed equivalent.

## Actual runs and results

Live results are not yet recorded. No quality pass rate or model improvement is claimed before the approved execution. The final report will record both immutable runs, exact settings/prompts/hashes, outputs, scores, usage, errors, trace links and the standalone comparison chart.

## Human comparison

Pending actual human output judgments. Blinded response IDs hide variant labels and model verdicts. Agreements, disagreements and false-pass/false-fail examples must come from supplied human labels; no judge-error example is invented.

## Limitations and reproducibility

This is one repetition per case, uses proposal-derived examples and uses the same model family for generation and judging. Results cannot establish broad staff-message realism or production quality. See [`evals/README.md`](../evals/README.md) for exact validation, execution, report and human-import commands. Engineering tests use TestModel with real calls disabled; those results are not semantic evaluation scores.
