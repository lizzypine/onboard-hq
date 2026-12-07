# Free-text update example

Show a persistent, explicitly fictional example beneath the Updates instructions:
“The offer letter was signed. Drug screening is scheduled for January 12, 2027.
Insurance credentialing is still pending.” This demonstrates multiple administrative
updates and a fully specified date without needing a provider name or inferred year.

Associate the example and existing help with the Original update textarea through
`aria-describedby`. Keep the field empty and retain its existing placeholder;
the example is explanatory text, never automatically entered or submitted.

This clarifies the free-text workflow in `docs/proposal.md`, which stays unchanged.
There are no database, model or review-rule changes. Inspect desktop/phone rendering
and run the existing required checks; no new tests are needed for explanatory copy.
