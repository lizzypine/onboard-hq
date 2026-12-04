# Default simulated Manager mode

Fresh page loads and reloads start with Manager selected. The initial HTML uses
the Manager background and visible **Manager mode** badge so presentation agrees
with the selected role before JavaScript initializes. Existing controllers read
the native selected option; no second role state or preference storage is added.

The role switch still supports Non-manager using the internal `proposer` value,
with the existing restricted controls and unsaved-draft guards. Missing API role
headers still default to `proposer`; this is a browser default for the prototype,
not authentication or a change to server authorization. Licensing guidance stays
initially collapsed. There are no database/schema changes or Neon operations.

Use the native selected option instead of setting the default after startup;
the existing role appearance/controller initialization already consumes it.
Keep `docs/proposal.md` unchanged. Verify a genuinely fresh browser load, Manager
controls/tint/badge, switching to the restricted Non-manager view, and reload
restoring the default. Role-specific regression helpers explicitly select their
test role instead of depending on the application's initial selection.
