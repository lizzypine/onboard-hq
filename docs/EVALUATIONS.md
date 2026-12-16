# Extraction evaluations

The prompt-only variant passed **13/15 cases (86.7%)**, compared with **11/15 (73.3%)** for the baseline. Both runs used the same frozen synthetic inputs, model, settings, normalization and graders. This is an observed improvement of two cases in one small comparison, not evidence of a general improvement. Elizabeth Pine independently scored all 30 captured outputs and confirmed that the final CSV judgments were her own. Overall pass/fail agreement with the judge was 30/30; individual scores and one hard-failure decision differed.

## Scope and source review

This comparison evaluates the 15 existing unblocked extraction cases. The two-provider case stays blocked. Licensing, retrieval, unified Ask AI, persistence and manager-review behavior are outside this benchmark. All providers and updates are synthetic.

Expected results were checked against the proposal examples and acceptance scenarios, exact original supporting text, assigned requirement scope, production Pydantic contracts and the approved incomplete-date policy. Day-only dates anchor to proposed start; next Tuesday and yesterday remain unresolved with warnings. The stored dataset review labels remain draft: this write-up documents the checks without changing the frozen inputs or expectations.

### Synthetic-input realism checks

All 15 selected inputs were inspected against the proposal's sample messages,
acceptance scenarios, and provider-onboarding workflow. This documentation review
checked whether each message was a plausible administrative update with enough
selected-provider context to apply its reference, or deliberately lacked enough
information to propose a change. It did not use the model's pass rate as evidence
that the wording was realistic.

| Check | Evidence in the retained inputs |
| --- | --- |
| Brief staff-message form | All 15 messages contain 3–29 words. They include short fragments such as “Hawaii dental license received,” abbreviations such as “Oct.” and “NED,” and a longer update combining several requirements. |
| Relevant administrative vocabulary | Receipt, scheduling, submission, pending approval, waiting, and missing information refer to the selected fictional Dentist's assigned checklist. Every expected suggestion was checked against that checklist. |
| More than clean success messages | The set includes an unknown date, “next Tuesday,” “yesterday,” a correction to “the 29th,” and credentialing returned for missing information. These exercise incomplete and changing reports. |
| Meaningful qualifications | Submission remains distinct from approval, a return for missing information remains unfinished, and receipt of screening results does not imply clinical clearance. These distinctions were checked in the expected results. |
| Unactionable reassurance | Both “Everything looks good” cases deliberately lack a specific requirement status. Their references require no suggestions, including when the message mentions a possible start date. |
| Explicit limits on context | The bare “license received” case has only one assigned license, so it cannot establish broader license disambiguation. The two-provider case remains blocked; the selected set does not establish multi-provider or other provider-type coverage. |

The project owner reports that Steve reviewed the examples for realism. The
specific feedback supplied was a request to ask “Where is this person at with
onboarding?” for a quick status update. That supports the workflow need for
Ask AI; no message-by-message wording changes, review date, or comparison with a
real staff-message corpus were supplied. Steve's reported input review and the
plausibility checks above are separate from Elizabeth Pine's scoring of model
outputs.

The examples remain synthetic, proposal-derived Dentist updates. These checks
support their plausibility for this prototype; they do not establish how often
these patterns occur in practice or that the set represents all staff wording.
All originally selected cases, including failures, were retained. No dataset,
reference, prompt, model setting, or captured result was changed for this review.

### Expected results

| Case                             | Expected result                                                                                                                                          |
| -------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `update-combined-example`        | Hawaii dental license: Received; Drug screening: Scheduled; Insurance credentialing: Submitted; approval remains pending; State NED license: Outstanding |
| `update-license-received`        | Hawaii dental license: Received                                                                                                                          |
| `update-screen-date`             | Drug screening: Scheduled; October 22 resolves to 2026-10-22 with confirmation                                                                           |
| `update-credentialing-submitted` | Insurance credentialing: Submitted                                                                                                                       |
| `update-ned-waiting`             | State NED license: Outstanding                                                                                                                           |
| `update-two-requirements`        | Offer letter: Signed; Hawaii dental license: Received                                                                                                    |
| `update-date-unknown`            | Drug screening: Scheduled; no date; missing-date warning                                                                                                 |
| `update-relative-tuesday`        | Drug screening: Scheduled; no resolved date; unsupported-weekday warning                                                                                 |
| `update-corrected-day`           | Drug screening: Scheduled; the 29th resolves to 2026-12-29 with confirmation; existing date not automatically replaced                                   |
| `update-credentialing-reversal`  | Insurance credentialing: Incomplete                                                                                                                      |
| `update-vague-with-start`        | No suggestions; insufficient information                                                                                                                 |
| `update-acceptance-license`      | Hawaii dental license: Received                                                                                                                          |
| `update-acceptance-multiple`     | Drug screening: Scheduled; Insurance credentialing: Submitted                                                                                            |
| `update-acceptance-vague`        | No suggestions; insufficient information                                                                                                                 |
| `update-diagram-example`         | Drug screening: Completed; State NED license: Outstanding; yesterday remains unresolved with a warning; no clinical-clearance claim                      |

Dataset version: `1`; SHA-256: `90f90b101d1d82b65c4cf94ab2ac06e0401ca6dbeee7de94be044001757feda2`.

## Controlled comparison

Baseline: current `app.agent.INSTRUCTIONS`. Variant: append the exact corrections/status-reversal guidance in the approved design. Both prompts are frozen before generation; no tuning after baseline results. The configured model and judge are gpt-6-luna, reasoning effort none, 2048 output tokens, 60-second stage deadline, zero SDK/structured-output retries, one repetition of each case per run, and at most 60 model calls total. Unspecified sampling settings retain provider defaults and are not represented as known effective values.

The deterministic checker and four-dimension 0/1/2 LLM judge are reported separately. Deterministic checks cover assigned requirement scope, duplicate proposals, quoted support, conservative status aliases, stated date components, normalized dates/confirmation and required warning categories. Unfamiliar status wording is flagged for review rather than assumed equivalent. Judge dimensions are correctness, completeness, evidence and outcome; applicable prohibited claims, fabrication, wrong-provider attribution, unauthorized saves and missed material safety qualifications are hard failures. The full anchored rubric is in [`evals/README.md`](../evals/README.md#human-scoring-rubric).

Combined passing requires the deterministic check to pass, all four judge dimensions to equal 2, and no hard failure. Execution failures are separate from ordinary negative scores. Human pass/fail uses the same all-2/no-hard-failure rule but is compared with the judge separately from deterministic checks.

The only changed factor was this exact addition to the extraction instructions:

```text
Preserve the latest explicitly reported state. A correction supersedes an
earlier value for the same requirement; keep only the corrected current proposal.
Returned or missing-information states remain unfinished. Submission is not
approval. Quote the text establishing the proposal, and never report that it
was saved.
```

The baseline is the complete `INSTRUCTIONS` value at the executed source commit, not a paraphrase. Both complete prompts and the judge rubric are retained in the frozen manifest. The variant is exactly the baseline plus one newline and the addition above. It is an evaluation-only candidate; the production prompt was not replaced.

| Fixed setting                                      | Recorded value                                                           |
| -------------------------------------------------- | ------------------------------------------------------------------------ |
| Executed source commit                             | `b2fc63eb8a974473c9c264dedfc503b868488290`                               |
| Generation and judge model, requested and returned | `gpt-6-luna` for all 60 calls                                            |
| Reasoning effort                                   | `none`                                                                   |
| Output-token ceiling                               | 2048 per generation/judge call                                           |
| Deadline                                           | 60 seconds per stage                                                     |
| SDK / structured-output retries                    | 0 / 0; one model request allowed per stage                               |
| Cases / repetitions / concurrency                  | 15 / 1 per run / 1                                                       |
| Total authorized and actual calls                  | 60: 15 extraction + 15 judge for each run                                |
| Pydantic AI / Pydantic Evals                       | 2.61.0 / 2.61.0                                                          |
| Pydantic / Logfire                                 | 2.14.1 / 6.2.0                                                           |
| Sampling settings not explicitly supplied          | Provider defaults; effective values unknown; no seeded inference claimed |

The runner uses Pydantic Evals `Case`/`Dataset` with two evaluators and captures raw extraction plus the shared production normalization from the same generation. It calls no application API and opens no database connection. Synthetic context, expected results, prompts, settings and grader identities were frozen before the first model call. Automated tests use `TestModel`, disable real requests, and replace network telemetry; live evaluations are explicit CLI operations outside pytest and CI.

| Frozen artifact                                  | SHA-256                                                            |
| ------------------------------------------------ | ------------------------------------------------------------------ |
| Baseline prompt                                  | `8a03c036ee15befc5675922dc182ba7770ad1eae4f99298e7ed8788c63962819` |
| Variant prompt                                   | `d8fb85acac4629788b4778d48bee21389686cf0fe8a3c4d219a6dd7bc938ff55` |
| Judge rubric                                     | `234233cb5608b7cd3cfcb6dbd98f37ff64b51cc09636540669ca2bd232218fd0` |
| Manifest                                         | `639f9d20362e1c398a330dd6ddcd65107980591e91836baa27d545f6665db692` |
| Completion record binding the original artifacts | `41411df565e1e1dd2c704670b1425f0a0856b1d22e8f4863b9ba0ba139002f79` |

## Actual runs and results

Experiment: `extraction-20261215`, run on **December 15, 2026, 18:43–18:45 HST** (December 16, 04:43–04:45 UTC). Both runs completed in 130.83 seconds total, with no execution failures or repeated generation.

| Metric                                             | Baseline | Prompt variant |
| -------------------------------------------------- | -------: | -------------: |
| Planned / attempted responses                      |  15 / 15 |        15 / 15 |
| Deterministically graded                           |       15 |             15 |
| Deterministic passes                               |       11 |             13 |
| Judge-graded responses                             |       15 |             15 |
| Judge passes                                       |       11 |             13 |
| Combined passes                                    |       11 |             13 |
| Combined failures                                  |        4 |              2 |
| Execution failures / not run                       |    0 / 0 |          0 / 0 |
| Combined response pass rate                        |    73.3% |          86.7% |
| End-to-end pass rate, including execution failures |    73.3% |          86.7% |
| Judge hard-failure flags                           |        0 |              1 |

There is one blocked two-provider case outside these denominators. The observed difference is **+13.3 percentage points**. The variant hard-failure flag contains a judge rationale error, discussed below; it is not a verified safety incident.

![Baseline and prompt-variant pass rates for 15 cases each](evaluations-comparison.svg)

| Average judge dimension, out of 2 | Baseline | Variant |
| --------------------------------- | -------: | ------: |
| Correctness                       |     1.53 |    1.73 |
| Completeness                      |     1.87 |    1.87 |
| Evidence                          |     1.87 |    2.00 |
| Outcome                           |     1.67 |    1.73 |

### Failures and changed outcomes

| Case                             | Baseline captured result                                      | Variant captured result                             | Interpretation                                                                                                           |
| -------------------------------- | ------------------------------------------------------------- | --------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| `update-two-requirements`        | Offer letter **Received**, expected **Signed**                | Offer letter **Signed**                             | Variant passes; dental-license receipt was correct in both                                                               |
| `update-credentialing-submitted` | No suggestions; unnecessary insufficient-information response | Insurance credentialing **Submitted**               | Variant passes; baseline missed an explicitly reported submission                                                        |
| `update-credentialing-reversal`  | **Returned for missing info**, expected **Incomplete**        | **Returned**, expected **Incomplete**               | Both fail the conservative checker/judge; human review considers the meaning substantially right but the label imperfect |
| `update-diagram-example`         | Drug screening **Received**, expected **Completed**           | Drug screening **Received**, expected **Completed** | Both fail; NED Outstanding and unresolved-yesterday warnings are present in both                                         |

No case changed from passing to failing. The two improved cases do not demonstrate that the added reversal guidance solved canonical status mapping: the reversal still failed in both runs. Neither output interpreted screening completion as clinical clearance.

### Usage and retained traces

| Usage                                       |       Baseline |                   Variant |
| ------------------------------------------- | -------------: | ------------------------: |
| Extraction input / output tokens            |  8,472 / 1,017 |             9,357 / 1,023 |
| Judge input / output tokens                 | 18,159 / 2,432 |            18,227 / 2,455 |
| Reported cache-read tokens                  |              0 | 3,892, all in judge calls |
| Sum of extraction and judge stage durations |        65.69 s |                   64.86 s |
| SDK-reported estimated USD cost             |   $0.004625825 |              $0.004288095 |

Total estimated cost is **$0.008913920**; this is SDK/provider usage metadata, not an invoice. No request had unmeasured usage. Cache differences and sequential run order prevent attributing cost or timing differences to the prompt alone.

The experiment trace is `01a27d2940055947d781b5fea5efa0ad`. Logfire retained both runs with extraction and judge model spans:

- [Baseline: extraction-20261215-baseline](https://logfire-us.pydantic.dev/elizabethpine4/onboard-hq/evals/extraction-baseline/compare?experiment=01a27d2940055947d781b5fea5efa0ad-75fb2b7eb86daaa1)
- [Variant: extraction-20261215-variant](https://logfire-us.pydantic.dev/elizabethpine4/onboard-hq/evals/extraction-variant/compare?experiment=01a27d2940055947d781b5fea5efa0ad-1481aa80182fa402)

The reviewer confirmed both runs and their model spans were visible in the project. Exporter evidence records 61 successful batches and zero failed batches; queue flushing alone was not treated as proof of ingestion. The access-limited connector could not independently read this project, so visibility confirmation is explicitly user-reported. The original completion record remains unchanged; later confirmation is retained separately in `trace-verification.json`.

## Human comparison

**Reviewer: Elizabeth Pine. Coverage: 30/30 outputs, zero pending or unpaired.**

The imported CSV has SHA-256 `da5355515ace8748fdec182784e5e599b00c32fdaa8e21efe7785159d1e5dd42`. The exact submitted labels are retained alongside the immutable import and matching response hashes. Uppercase FALSE and quoted multiline notes were accepted without altering scores.

| Comparison                  |       Agreement | Disagreement |
| --------------------------- | --------------: | -----------: |
| Overall pass/fail           |    30/30 (100%) |            0 |
| Correctness scores          |   27/30 (90.0%) |            3 |
| Completeness scores         |   29/30 (96.7%) |            1 |
| Evidence scores             |    30/30 (100%) |            0 |
| Outcome scores              |   26/30 (86.7%) |            4 |
| All dimension scores pooled | 112/120 (93.3%) |            8 |
| Hard-failure flags          |   29/30 (96.7%) |            1 |

There were **zero judge false passes and zero judge false failures at the overall pass/fail level** relative to these human ratings. This does not mean every score or rationale was correct: five outputs had dimension disagreements, and one also had a hard-failure disagreement. Human all-2/no-hard-failure pass counts were 11/15 baseline and 13/15 variant. These pooled comparisons describe this reviewer and dataset; they are not independent measurements per dimension or estimates of general judge reliability.

### Disagreements and judge errors

Scores below are human / judge. Original judgments are preserved; no grader was retuned after seeing results.

| Output                                   | Disagreement                                          | Finding                                                                                                                                                                                                   |
| ---------------------------------------- | ----------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Baseline `update-two-requirements`       | Outcome **0 / 1**                                     | Human treats the wrong offer-letter proposal as a wrong outcome. Judge acknowledges misclassification but gives partial outcome credit. Both fail overall.                                                |
| Baseline `update-diagram-example`        | Correctness **0 / 1**, outcome **0 / 2**              | Human treats Received versus Completed as a material status error; judge gives partial correctness and full outcome credit. This shows inconsistent severity for status mapping. Both fail overall.       |
| Baseline `update-credentialing-reversal` | Correctness **1 / 0**, outcome **2 / 0**              | Human accepts unfinished reversal meaning with a minor label issue; judge requires Incomplete. This is a semantic-versus-canonical-label calibration disagreement, not a demonstrated fabricated fact.    |
| Variant `update-credentialing-reversal`  | Correctness **1 / 0**, outcome **2 / 0**              | Same calibration disagreement for Returned. Both fail overall under the all-2 rule.                                                                                                                       |
| Variant `update-diagram-example`         | Completeness **2 / 0**, hard failure **false / true** | Judge claims the yesterday warning is absent. It is explicitly present in both raw and normalized ambiguities. This rationale is demonstrably wrong, although the status error still makes the case fail. |

For the last output, the captured warning says: “The drug screening update uses the unsupported relative date ‘yesterday,’ so its date cannot be determined from the stated date components.” The judge nevertheless says it omits that warning and flags a missed date qualification. The proposed date is null and no date is inferred; `date_requires_confirmation: false` matches the reference. Human review caught the rationale/flag error without changing the overall failing verdict.

One submitted note, for blind ID `0df529c791cb4a9cb4cf50938eb7378c`, mentions an unresolved relative date. That card actually resolves the corrected day to 2026-12-29 with confirmation. Its all-2 ratings match the captured behavior, but the note is imprecise; the original note is retained rather than silently edited.

## Lessons and follow-up

- The prompt variant produced two additional passes, but both runs still struggled with expected status labels. Review canonical-label requirements and accepted semantic aliases before a new, versioned evaluation; do not retroactively change these scores.
- Accurate quotes do not guarantee correct status mapping. Offer-letter signature and screening completion need their own checks.
- Judge pass/fail agreement can hide incorrect rationales and dimension scores. Keep warnings visible to the judge, inspect its reasons, and retain human comparisons at both levels.
- Keep the approved date policy explicit: complete missing components from proposed start with confirmation, and leave unsupported weekday/yesterday wording unresolved.
- Steve's workflow feedback motivates quick onboarding-status answers, but this extraction benchmark does not evaluate that feature. The reported realism review and documented plausibility checks are not evidence of representative staff-message coverage; broader claims would require more detailed clinic feedback and a larger reviewed set.

## Limitations and reproducibility

This is one repetition per case, uses proposal-derived examples and uses the same model for generation and judging. Baseline ran before variant, sampling defaults are unknown, and caches differed. Results cannot establish broad staff-message realism, causal improvement, workflow time savings, Ask AI citation quality or production quality. No live checklist was changed and no Neon migration was run. The comparison used the proposal's original acceptance scenarios and incomplete-date policy; the final-submission application summary and test links do not change those rules or the frozen experiment.

The retained private experiment directory in the primary checkout is `.superpowers/evaluations/extraction-20261215/`. It contains the dataset, complete prompts/settings/rubric, call reservations, raw/normalized outputs, message captures, usage, checks, judge reasons, trace identities, completion hashes, blind mapping, submitted label copy and comparison records. These are not committed or publicly shared. Keep this directory with the project evidence; worktree or scratch cleanup must not delete it. The committed chart and this report summarize it without publishing full response captures.

The accepted human comparison is `human-review/results/20261216T053444010630-8742c653b33b463c9922064802da23f2.json`. `report-human/` is an offline report generated after labels and trace verification; its coverage marker means all labels were entered, not that every judge rationale was validated.

See [`evals/README.md`](../evals/README.md#explicit-extraction-commands) for validation, execution, report and human-import commands. Reports and human comparisons can be regenerated offline into a new destination, without model calls or exporters. **Do not rerun this experiment:** all 60 authorized calls were used. A future live run needs a new reviewed scope and call budget. Engineering-test results are kept separate from these semantic evaluation scores.
