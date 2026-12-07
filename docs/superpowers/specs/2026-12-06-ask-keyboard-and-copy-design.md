# Ask AI keyboard controls and app introduction

In the Ask AI question textarea, plain Enter/Return submits through the existing
form submit handler and button. Shift+Return keeps native multiline entry.
Composition/IME confirmation, modifier shortcuts and held-key repeats must not
submit. Empty questions and in-flight questions retain the current guards; no
new fetch, replay, storage or model path is introduced. Add visible shortcut help
associated with the textarea and a native mobile send-key hint. Keep the Ask question button for pointer/touch use.

Retain the current sample questions and add:

- How many CE credits does a dentist need each year?
- Which requirements are overdue?
- What do I need before applying for DEA?

Selecting any example only fills and focuses the question, without sending it.
The CE example is a question, not a statement of an annual licensing rule.
Answers continue using the same approved sources, captured progress and validation.

Use the user's exact app introduction, with a bold How it works: prefix and
1.2rem text: “How it works: Track each newly hired provider's requirements,
progress, deadlines, and proposed start date in one place. Turn administrative
updates into suggested checklist changes for Manager review, and ask AI about
saved progress and licensing guidance.” Replace the prototype notice with
“Prototype mode: All providers are fictional. Only manager mode can save checklist
changes.” Bold only Prototype mode: in that notice. These copy choices supersede
the introduction/notice text in the earlier overview design; source approval,
synthetic-data constraints and simulated-role behavior remain unchanged.

This is a presentation/keyboard change supporting `docs/proposal.md`, which stays
unchanged. No database or AI gateway changes. Verify real-browser Return,
Shift+Return, composition/repeat/blank/busy guards, example selection without POST,
and desktop/phone layout. All tests use TestModel and disposable PostgreSQL;
run Ruff, mypy, the full existing suite and required PR CI.
