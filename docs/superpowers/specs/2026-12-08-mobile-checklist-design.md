# Readable mobile onboarding checklist

At phone and narrow-tablet widths up to 850 CSS pixels, show each saved requirement as a vertically
stacked, labeled card using the existing table DOM. Keep the desktop table above
850px. The current 760px minimum table width hides dates and monitoring off-screen
at a 390px viewport; horizontal page containment alone does not ensure readability.

Each phone card shows its existing name entry, status badge, expected completion
date, deadline and monitoring value within the available width. Keep status near
the name, dates paired where space permits, and monitoring clearly labeled. Wrap
long names/statuses safely. Keep provider-only labels, Editing state, ordering and
pending suggestions beside their actual saved requirement. Do not duplicate the
checklist or introduce separate phone state, new row actions or new network calls.

Use real visible phone-only field labels whose text is hidden from assistive
technology, retaining native table/header associations and explicit table roles
when changing display layout. Visually hide the column-header strip on phones;
keep its headers available to assistive technology. Keep the existing native name
button, guarded saved-cell pointer/touch entry, text-selection guard and busy
state. Provide visible expected-date help above the phone cards; hide the clipped
header's help button on phones. Keep desktop date help available. Dismiss an open explanation if responsive layout
hides its trigger; continue repositioning explanations whose triggers remain visible.

Pending Manager review comparisons also stack on phones, with visible Status,
Expected completion date and Deadline labels. Retain saved/original/proposed
values, native status/date controls, date help, optional comments, decision colors
and independent approval/correction/rejection. No saved progress changes until an
existing explicit approved action. Comparison inputs, evidence, actions and saved
cards must fit without horizontal scrolling at 320px and 390px. Preserve drafts
when resizing and keep the existing desktop comparison table.

Use a dedicated responsive stylesheet and a small shared phone-label DOM helper;
controllers retain their existing I/O responsibilities. Keep actual table, row and
cell elements, with explicit semantic roles and named column headers. Style only
the dashboard checklist and its inline comparison, not provider-wizard tables or
requirement dialogs. This supersedes only the affected phone table presentation
in earlier designs. `docs/proposal.md` stays unchanged; no database, model,
monitoring, history, role, retry or persistence changes.

Selected approach: reflow the same table rows into labeled phone cards. Shrinking
text or retaining horizontal swiping would keep critical values difficult to
read. A second mobile checklist would duplicate state and interaction handlers.
