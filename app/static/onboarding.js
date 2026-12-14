"use strict";

import {renderReviewControls} from "./review.js?v=8";
import {providerLabel, setupProviderCreation} from "./providers.js?v=6";
import {setupChecklist} from "./checklist.js?v=17";
import {setupRequirementHistory} from "./requirement-history.js?v=11";
import {renderUpdateEvidence, renderSuggestionEvidence} from "./history-render.js?v=4";
import {setupDateHelp} from "./date-help.js?v=5";
import {setupProviderLifecycle} from "./provider-lifecycle.js?v=2";
import {setupAskAI} from "./ask-ai.js?v=5";
import {setupKnowledgeManager} from "./knowledge-manager.js?v=2";
import {setupComments} from "./comments.js?v=3";
import {setupSavedReviews} from "./saved-reviews.js";
import {setupStatusChoices} from "./status-choices.js";
import {updateStatusChoices} from "./statuses.js?v=2";

import {bootstrapSession, sessionRequest} from "./session.js";
import {demoLimitMessage} from "./demo-limits.js";

const session = await bootstrapSession();
setupDateHelp();

const providerSelect = document.getElementById("provider");
const roleSelect = document.getElementById("demo-role");
const submitButton = document.getElementById("submit-update");
const refreshButton = document.getElementById("refresh-data");
const updateText = document.getElementById("update-text");
const updateForm = document.getElementById("update-form");
const status = document.getElementById("request-status");
const pendingDetails = new Map();
let pendingCards = new Map();
const state = {provider: null, monitoring: null, history: [], edits: [], comments: [], checklistOptions: [], busy: false, generation: 0, pending: null, preferredProviderId: null};
let creation = null;
let checklist = null;
let lifecycle = null;
let requirementHistory = null;
let comments = null;
let savedReviews = null;
let statusChoices = null;
let lastConfirmedUpdate = null;
let updateRevision = 0;

function text(parent, tag, value) {
  const element = document.createElement(tag);
  element.textContent = value;
  parent.append(element);
  return element;
}

async function api(path, options = {}) {
  const response = await sessionRequest(path, options);
  const data = await response.json();
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail
      : Array.isArray(data.detail) ? data.detail.map(issue => issue.msg).filter(Boolean).join(" ")
        : data.detail?.message;
    const message = detail || "The request could not be completed. Please try again.";
    const error = new Error(message);
    error.status = response.status;
    error.code = data.code;
    error.responseComplete = response.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() === "application/json"
      && typeof data.detail === "string";
    error.requestMethod = (options.method || "GET").toUpperCase();
    error.retryAfterSeconds = Number(response.headers.get("Retry-After"));
    error.savedUpdateId = data.detail?.update_id;
    throw error;
  }
  return data;
}

function setBusy(value) {
  state.busy = value;
  providerSelect.disabled = value || !state.provider;
  document.getElementById("provider-state").disabled = value;
  roleSelect.disabled = value;
  refreshButton.disabled = value;
  submitButton.disabled = value || !state.provider || Boolean(state.provider.archived_at);
  document.querySelectorAll(".review-fields").forEach(element => {
    element.disabled = value || !state.provider || Boolean(state.provider.archived_at);
  });
  creation?.setBusy(value);
  checklist?.setBusy(value);
  lifecycle?.setBusy(value);
  askAI.setBusy(value);
  requirementHistory?.setBusy(value);
  comments?.setBusy(value);
  savedReviews?.setBusy(value);
}

function renderMonitoring() {
  const summary = document.getElementById("monitoring-summary");
  summary.hidden = !state.monitoring;
  for (const key of ["finished", "remaining", "overdue", "needs_review"]) {
    document.getElementById("count-" + key).textContent = state.monitoring ? state.monitoring.counts[key] : "";
  }
}

function renderChecklist() {
  document.getElementById("provider-description").textContent =
    state.provider ? state.provider.provider_type + " · Proposed start: " + (state.provider.proposed_start_date || "Not set") + (state.provider.archived_at ? " · Archived — viewing only" : "") : "";
  renderMonitoring();
  document.getElementById("empty-checklist").hidden = !state.provider || state.provider.requirements.length > 0;
  checklist?.render(state.provider, state.monitoring, state.checklistOptions);
  lifecycle?.render(state.provider);
}

function option(select, value, label) {
  const item = text(select, "option", label);
  item.value = value;
  return item;
}

function renderPendingSuggestion(suggestion, update, previous) {
  let container = pendingDetails.get(suggestion.requirement_id);
  if (!container) {
    container = document.createElement("div");
    container.className = "requirement-suggestion-content";
    text(container, "h3", "Pending suggestions");
    pendingDetails.set(suggestion.requirement_id, container);
  }
  const current = state.provider.requirements.find(r => r.id === suggestion.requirement_id);
  const statusOptions = state.checklistOptions.find(r => r.requirement_id === suggestion.requirement_id);
  const choices = statusOptions?.statuses || [];
  const currentValues = current ? {...current} : null;
  if (currentValues) delete currentValues.status_choice_id;
  const fingerprint = JSON.stringify([state.provider.id, roleSelect.value, currentValues, suggestion,
    update.update_text, update.created_at, update.message, update.ambiguities]);
  if (previous?.fingerprint === fingerprint) {
    const select = previous.card.querySelector('select[data-requirement-id]');
    if (select) updateStatusChoices(select, choices, statusOptions?.status_aliases || {});
    container.append(previous.card);
    pendingCards.set(suggestion.id, previous);
    return;
  }
  const card = text(container, "article", "");
  card.className = "suggestion";
  card.setAttribute("aria-label", suggestion.requirement);
  text(card, "h4", suggestion.requirement);
  renderUpdateEvidence(card, update, "h5");
  if (roleSelect.value !== "manager") {
    text(card, "p", "Proposed status: " + suggestion.proposed_status);
    text(card, "p", "Proposed date: " + (suggestion.proposed_date || "Not specified"));
  }
  renderSuggestionEvidence(card, suggestion);
  if (roleSelect.value === "manager") {
    renderReviewControls(card, suggestion, current,
      {busy: state.busy || Boolean(state.provider.archived_at), onDecide: (item, body) => savedReviews.decide(item, body),
        statusChoices: choices, commentDraft: previous?.card.querySelector(".review-comment textarea")?.value || "",
        onNewStatusChoice: context => statusChoices.choose(context)});
  } else text(card, "p", "Awaiting manager review.");
  pendingCards.set(suggestion.id, {fingerprint, card});
}

function renderPendingReviews() {
  const previous = pendingCards;
  pendingCards = new Map();
  pendingDetails.clear();
  let pending = 0;
  for (const update of state.history) {
    if (update.processing_state !== "completed") continue;
    for (const suggestion of update.suggestions) {
      if (suggestion.decision) continue;
      pending++;
      renderPendingSuggestion(suggestion, update, previous.get(suggestion.id));
    }
  }
  const summary = document.getElementById("pending-suggestions");
  summary.hidden = pending === 0;
  summary.textContent = pending ? pending + " pending suggestion" + (pending === 1 ? "" : "s") : "";
}

async function loadState() {
  const id = providerSelect.value;
  const generation = ++state.generation;
  const [dashboard, history, edits, commentEvents] = await Promise.all([api("/providers/" + id + "/dashboard"), api("/providers/" + id + "/updates"), api("/providers/" + id + "/checklist-edits"), api("/providers/" + id + "/comments")]);
  if (generation !== state.generation || providerSelect.value !== id) return;
  state.provider = dashboard.provider;
  state.monitoring = dashboard.monitoring;
  state.history = history;
  state.edits = edits;
  state.comments = commentEvents;
  state.checklistOptions = dashboard.checklist_options;
  askAI.syncProvider(state.provider);
  renderPendingReviews();
  renderChecklist();
  comments?.reconcile(state.comments);
  requirementHistory?.render(state.provider, state.history, state.edits, state.comments);
  checklist?.onSnapshotLoaded(state.edits);
  savedReviews?.reconcile(state.history);
  statusChoices?.syncContext();
}

function clearSnapshot() {
  ++state.generation;
  state.provider = null;
  state.monitoring = null;
  state.history = [];
  state.edits = [];
  state.comments = [];
  state.checklistOptions = [];
  askAI.syncProvider(null);
  renderPendingReviews();
  renderChecklist();
  requirementHistory?.render(null, [], []);
}

async function initialize(preferredId = state.preferredProviderId) {
  const selected = preferredId || providerSelect.value;
  setBusy(true);
  clearSnapshot();
  try {
    const providers = await api("/providers?state=" + document.getElementById("provider-state").value);
    providerSelect.replaceChildren();
    providers.forEach(provider => option(providerSelect, provider.id, providerLabel(provider, providers)));
    if (providers.some(provider => String(provider.id) === String(selected))) providerSelect.value = selected;
    if (!providers.length) {
      status.textContent = document.getElementById("provider-state").value === "archived"
        ? "No archived providers. Choose Active to view onboarding providers."
        : "No active providers. Choose Archived to view or restore providers, or ask a manager to add a fictional provider.";
      return false;
    }
    await loadState();
    state.preferredProviderId = null;
    creation?.onProviderLoaded(state.provider.id);
    status.textContent = "Saved checklist and review history loaded.";
    return true;
  } catch {
    clearSnapshot();
    status.textContent = "Saved data is unavailable. Try Refresh data or ask the administrator.";
    return false;
  } finally { setBusy(false); }
}

function clearConfirmedUpdate() {
  if (updateText.value === lastConfirmedUpdate) updateText.value = "";
}

function resetUpdateDraft() {
  updateText.value = "";
  lastConfirmedUpdate = null;
  state.pending = null;
}

updateForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (state.busy || !state.provider || state.provider.archived_at || !updateText.value.trim()) return;
  const bodyText = updateText.value;
  const revision = updateRevision;
  lastConfirmedUpdate = null;
  const key = JSON.stringify([state.provider.id, bodyText]);
  if (!state.pending || state.pending.key !== key) state.pending = {key, id: crypto.randomUUID()};
  setBusy(true);
  status.textContent = "Analyzing update…";
  let saved = false;
  try {
    const analyzed = await api("/updates/analyze", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({provider_id: state.provider.id, request_id: state.pending.id, update_text: bodyText})});
    saved = true;
    state.pending = null;
    if (updateRevision === revision) {
      lastConfirmedUpdate = bodyText;
      clearConfirmedUpdate();
    }
    await loadState();
    const hasPending = state.history.some(update => update.id === analyzed.id && update.processing_state === "completed" && update.suggestions.some(s => !s.decision));
    status.textContent = hasPending
      ? "Update and suggestions saved. Review pending suggestions beneath their requirements in the Onboarding checklist."
      : "Update saved. No pending suggestions from this update. Open a requirement, then choose View all activity for the saved result and any warnings.";
  } catch (error) {
    if (error.savedUpdateId) state.pending = null;
    if (!saved) {
      try { await loadState(); } catch { /* Preserve the last known view and the visible error. */ }
    }
    status.textContent = saved ? "Update saved, but the view could not refresh. Select Refresh data to load the saved update." : demoLimitMessage(error) || error.message;
  } finally { setBusy(false); }
});

updateText.addEventListener("keydown", event => {
  if (event.key !== "Enter" || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey
      || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  if (!event.repeat && !submitButton.disabled && updateText.value.trim()) updateForm.requestSubmit(submitButton);
});

updateText.addEventListener("input", () => {
  updateRevision += 1;
  lastConfirmedUpdate = null;
});
document.addEventListener("input", event => {
  if (event.target instanceof HTMLTextAreaElement && event.target.matches(
    "#ask-question, #requirement-comment, #checklist-comment, .review-comment textarea"
  )) clearConfirmedUpdate();
});
const getProvider = () => state.provider;
const getRole = () => roleSelect.value;
const askAI = setupAskAI({api, getProvider, getRole});
const knowledge = setupKnowledgeManager({api, getProvider, getRole,
  canManageSources: () => session.can_manage_sources, isDemo: () => session.kind === "demo"});
comments = setupComments({api, getProvider, getRole, setBusy, onSaved: loadState,
  canCompose: () => !checklist?.hasEditor(),
  onCancel: () => requirementHistory.cancelEdit(),
  onResolved: attempt => checklist?.resolveComment(attempt),
  onEditorFeedback: (message, id) => checklist?.commentFeedback(message, id),
  onStatus: message => { status.textContent = message; },
  onChange: () => requirementHistory?.syncEditor()});
savedReviews = setupSavedReviews({api, getProvider, getRole, getHistory: () => state.history,
  setBusy, onSaved: loadState, onStatus: message => { status.textContent = message; }});
statusChoices = setupStatusChoices({api, getProvider, getRole, onChoicesChanged: async () => {
  const providerId = state.provider?.id;
  if (!providerId) return [];
  const dashboard = await api("/providers/" + providerId + "/dashboard");
  if (state.provider?.id !== providerId) return [];
  const versions = new Map(state.provider.requirements.map(item => [item.id, item.version]));
  if (dashboard.provider.archived_at !== state.provider.archived_at
      || dashboard.provider.requirements.some(item => versions.get(item.id) !== item.version)) {
    await loadState();
    return state.checklistOptions;
  }
  state.provider = dashboard.provider;
  state.monitoring = dashboard.monitoring;
  state.checklistOptions = dashboard.checklist_options;
  renderChecklist();
  for (const select of document.querySelectorAll("select[data-requirement-id]")) {
    const options = state.checklistOptions.find(item => item.requirement_id === Number(select.dataset.requirementId));
    updateStatusChoices(select, options?.statuses || [], options?.status_aliases || {});
  }
  requirementHistory.syncEditor();
  return state.checklistOptions;
}});

function requirementDetails(requirement) {
  return pendingDetails.get(requirement.id);
}

function leaveRequirement(requirementId, closing = false) {
  if (!closing && comments.isPending() && !comments.canSelect(state.provider.id, requirementId)) return false;
  const leaving = [checklist, comments].map(controller => ({controller, ...controller.draftState()}))
    .filter(draft => draft.requirementId !== null && draft.requirementId !== requirementId && !draft.pending);
  if (leaving.some(draft => draft.dirty)
      && !window.confirm("Discard unsaved changes? Your changes and comment have not been saved.")) return false;
  for (const draft of leaving) if (!draft.controller.discardDraft()) return false;
  return closing || comments.canSelect(state.provider.id, requirementId);
}

requirementHistory = setupRequirementHistory({dialog: document.getElementById("history-dialog"),
  trigger: document.getElementById("open-history"), fallbackFocus: providerSelect,
  onEdit: (id, options) => checklist.startEdit(id, options),
  onEditorView: (id, host) => checklist.setEditorHost(id, host),
  onRetry: () => checklist.retrySave(), onRefresh: async () => {
    setBusy(true);
    try { await loadState(); } finally { setBusy(false); }
  }, onComment: id => comments.start(id),
  onCommentView: (id, host) => comments.view(id, host),
  onCommentRetry: () => comments.retry(), canSelect: (providerId, id) => leaveRequirement(id),
  onBeforeClose: () => leaveRequirement(null, true)});
checklist = setupChecklist({api, roleSelect, setBusy, onSaved: loadState,
  onEditorChange: () => requirementHistory.syncEditor(),
  onEditorCancel: () => requirementHistory.cancelEdit(),
  onHistory: (requirement, opener) => requirementHistory.open(requirement.id, opener),
  onCommentSave: (id, comment) => comments.save(id, comment), commentPending: () => comments.isPending(),
  onNewStatusChoice: context => statusChoices.choose(context),
  canOpenEditor: () => comments.allowEditor(),
  requirementDetails, onLegacyProvider: async provider => {
  document.getElementById("provider-state").value = provider.archived_at ? "archived" : "active";
  state.preferredProviderId = provider.id;
  if (!await initialize(provider.id) || state.provider?.id !== provider.id) throw new Error("Saved view unavailable.");
}});
creation = setupProviderCreation({api, roleSelect, setBusy, onCreated: async (id, archived = false) => {
  document.getElementById("provider-state").value = archived ? "archived" : "active";
  state.preferredProviderId = id;
  resetUpdateDraft();
  if (!await initialize(id) || state.provider?.id !== id) throw new Error("Saved provider could not load.");
  providerSelect.focus();
}});
lifecycle = setupProviderLifecycle({api, roleSelect, setBusy, onChanged: async provider => {
  const archived = Boolean(provider.archived_at);
  document.getElementById("provider-state").value = archived ? "archived" : "active";
  state.preferredProviderId = provider.id;
  resetUpdateDraft();
  checklist.resetDraft();
  if (!await initialize(provider.id) || state.provider?.id !== provider.id
      || Boolean(state.provider.archived_at) !== archived) {
    clearSnapshot();
    throw new Error("Saved provider view unavailable.");
  }
  return state.provider;
}, onUnavailable: (id, archived) => {
  document.getElementById("provider-state").value = archived ? "archived" : "active";
  state.preferredProviderId = id;
  resetUpdateDraft();
  providerSelect.replaceChildren();
  clearSnapshot();
}});
let previousRole = roleSelect.value;
function syncRoleAppearance() {
  document.body.dataset.demoRole = roleSelect.value;
  document.getElementById("manager-mode").hidden = roleSelect.value !== "manager";
}
syncRoleAppearance();
function hasUnsavedComments() {
  return comments.hasDraft() || checklist.hasCommentDraft()
    || [...document.querySelectorAll(".review-comment textarea")].some(input => input.value.trim());
}
document.addEventListener("click", event => {
  if (event.target.closest("#add-provider,#archive-provider,#restore-provider,#refresh-data") && hasUnsavedComments()) {
    event.preventDefault();
    event.stopImmediatePropagation();
    status.textContent = "Save or cancel the comment before refreshing or changing the provider.";
  }
}, true);
roleSelect.addEventListener("change", () => {
  if (hasUnsavedComments()) {
    roleSelect.value = previousRole;
    status.textContent = "Save or cancel the comment before changing the simulated role.";
    return;
  }
  previousRole = roleSelect.value;
  syncRoleAppearance();
  renderPendingReviews();
  creation.syncRole();
  checklist.syncRole();
  lifecycle.syncRole();
  knowledge.syncRole();
  requirementHistory.syncEditor();
  savedReviews.reconcile(state.history);
  statusChoices.syncContext();
});
knowledge.syncRole();
function changeProviderSelection() {
  if (hasUnsavedComments()) {
    providerSelect.value = state.provider.id;
    document.getElementById("provider-state").value = state.provider.archived_at ? "archived" : "active";
    status.textContent = "Save or cancel the comment before changing the selected provider.";
    return;
  }
  lifecycle.clearRecovery();
  state.preferredProviderId = null;
  resetUpdateDraft();
  initialize();
}
providerSelect.addEventListener("change", changeProviderSelection);
refreshButton.addEventListener("click", async () => {
  if (await lifecycle.refresh()) return;
  await initialize();
  await checklist.recoverLegacy();
});
initialize().then(() => checklist.recoverLegacy());

document.getElementById("provider-state").addEventListener("change", changeProviderSelection);
