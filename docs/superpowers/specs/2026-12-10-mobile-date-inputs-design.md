# Requirement date inputs fit on iPhone

The user reports that Expected completion date and Deadline in Edit requirement
consume the right margin on an iPhone 16 Pro. Current controls combine
`width: 100%`, horizontal padding and native date appearance. WebKit issue
[301648](https://bugs.webkit.org/show_bug.cgi?id=301648) documents incorrect
percentage width accounting for padded date inputs on iOS and explicitly notes
that desktop macOS does not reproduce it. Chromium and desktop WebKit probes of
our editor fit, so this is a matching documented mechanism, not a confirmed
on-device reproduction. No iOS simulator/device is available locally.

Use flex-column layout for each existing checklist field containing a native date
input. Give that input automatic width and explicit cross-axis stretch. This
avoids percentage width sizing while retaining full native date editing, picker,
padding, border, minimum height, label associations, error messages and original
input nodes. The two date controls must retain balanced visible margins inside
the fieldset at phone widths, when blank or populated and after resizing.

This is a bounded bug fix. Percentage-width adjustments tied to viewport pixels
would compensate by guesswork; replacing the native date UI or clipping overflow
would lose functionality or conceal the defect. Do not change status/comment
controls, other forms, draft/save/retry logic, date resolution, role rules or
persistence. Bump the checklist-editor stylesheet cache version in the page.
Keep `docs/proposal.md` unchanged; there is no database change.

Regression coverage uses the real form at 320/402/600px. In addition to normal
rendering, a test-only content-box override models the documented extra-padding
accounting error and must fail for the original percentage sizing. This is an
explicit approximation, not an iOS engine test. Verify margin geometry and native
input behavior independently, retained drafts across resize, and a real save of
both dates in isolated PostgreSQL. Run a separate local desktop WebKit smoke
check and inspect screenshots, without claiming real iPhone verification. Retain
existing Chromium CI setup; do not silently expand all tests to another engine.
