# Open a requirement by clicking the item

Make the saved requirement item the entry point to its existing details/history
dialog. Remove the separate Add comment button from checklist rows and remove
the underlined-link styling from requirement names. Commenting remains available
inside the selected requirement's dialog, with its existing role/archive rules.

Use a plain-looking native name button for keyboard access and make the saved
row's other cells clickable by pointer/touch. Retain table semantics, exact
requirement identity, visible focus, and dialog focus return. Ignore row clicks
from interactive controls, text selection, or while loading/saving. Existing
Manager inline Edit remains independent; pending suggestion/editor rows do not
open details when their controls are used.

This uses the current dialog and controllers. Replacing table rows with links
would obscure the existing table semantics and duplicate the dialog entry points.
The current simulated roles, saved comments, model calls, persistence and schema
do not change. Keep the original proposal unchanged.

Verify removal of row comment controls/link styling, clicking different saved
cells, exact provider/requirement context, keyboard and focus return, mobile use,
busy-state guards, selection/copying, and independent Manager Edit behavior.
Existing comment tests should open the item and then Add comment in its dialog.
