"use strict";

import {recoveryStorage} from "./session-storage.js";

import {statusBadge} from "./statuses.js?v=2";
import {createChecklistEditor} from "./checklist-editor.js?v=2";
import {orderChecklist} from "./checklist-order.js";
import {addMobileCellLabel} from "./checklist-labels.js?v=1";
import {inspectLegacyAttempt, legacyAttemptKey, recoverLegacyAttempt} from "./checklist-recovery.js?v=2";
import {demoLimitMessage, isDefiniteDemoDenial} from "./demo-limits.js";

const pendingKey = "onboard-hq:pending-checklist-edit:v2";

function text(parent, tag, value, className = "") {
  const node = document.createElement(tag);
  node.textContent = value;
  node.className = className;
  parent.append(node);
  return node;
}

function savedCell(row, label, value, className = "") {
  const cell = text(row, "td", "", className);
  addMobileCellLabel(cell, label);
  const content = text(cell, "span", "", "checklist-value");
  if (value instanceof Node) content.append(value);
  else content.textContent = value;
  return cell;
}

function restoreAttempt() {
  try {
    const value = JSON.parse(recoveryStorage().getItem(pendingKey));
    const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
    if (value && Number.isSafeInteger(value.providerId) && value.providerId > 0 && Number.isSafeInteger(value.requirementId) && value.requirementId > 0 && uuid.test(value.body?.operation_id)
        && typeof value.providerName === "string" && typeof value.body.status === "string"
        && Number.isInteger(value.body.expected_version) && value.body.expected_version >= 0
        && [value.body.scheduled_date, value.body.deadline].every(d => d === null || typeof d === "string")) return value;
  } catch { /* Keep the in-memory retry available if browser storage is unavailable. */ }
  return null;
}

function monitoringLabel(indicator) {
  if (indicator.completion === "finished") return "Finished";
  if (indicator.completion === "needs_review") return indicator.deadline_state === "past" ? "Deadline passed — needs review" : "Needs review";
  if (indicator.deadline_state === "past") return "Overdue";
  return indicator.deadline_state === "due_today" ? "Outstanding — due today" : "Outstanding";
}

export function setupChecklist({api, roleSelect, setBusy, onSaved, onLegacyProvider, onHistory,
  onCommentSave, onNewStatusChoice, commentPending = () => false, canOpenEditor = () => true,
  onEditorChange = () => {}, onEditorCancel = () => false, requirementDetails = () => null}) {
  const body = document.getElementById("requirements");
  const notice = document.getElementById("checklist-status");
  const retry = document.getElementById("retry-checklist");
  let provider = null, monitoring = null, options = [];
  let busy = false, editId = null, draft = null, syncDraft = null, editor = null;
  let needsRefresh = false;
  let editorRow = null, editorFields = null, editorCell = null, editorHost = null, hostRequirementId = null;
  let pending = restoreAttempt();
  let uncertain = Boolean(pending);
  let message = pending ? "A checklist save needs confirmation. Retry the saved attempt." : "";
  let messageContext = pending ? {providerId: pending.providerId, requirementId: pending.requirementId} : null;

  let legacyAttempt = null, legacyResult = null, legacyBusy = false, legacyMessage = "";
  try { legacyAttempt = inspectLegacyAttempt(recoveryStorage()); } catch { /* Keep current in-memory recovery available. */ }
  const legacyRegion = document.createElement("section");
  legacyRegion.setAttribute("aria-label", "Older checklist save");
  const legacyStatus = text(legacyRegion, "p", "");
  legacyStatus.id = "legacy-checklist-status";
  legacyStatus.setAttribute("role", "status");
  const checkLegacy = text(legacyRegion, "button", "Check older save");
  checkLegacy.type = "button";
  const dismissLegacy = text(legacyRegion, "button", "Dismiss older save");
  dismissLegacy.type = "button";
  notice.after(legacyRegion);

  function renderLegacy() {
    legacyRegion.hidden = !legacyAttempt && !legacyMessage;
    const details = legacyAttempt ? "Older checklist save for " + legacyAttempt.providerName
      + ". Status: " + legacyAttempt.body.status + ". Expected completion date: " + (legacyAttempt.body.scheduled_date || "Not set")
      + ". Deadline: " + (legacyAttempt.body.deadline || "Not set") + ". " : "";
    legacyStatus.textContent = details + legacyMessage;
    checkLegacy.hidden = dismissLegacy.hidden = !legacyAttempt;
    checkLegacy.disabled = dismissLegacy.disabled = busy || legacyBusy;
  }

  function forgetLegacy() {
    legacyAttempt = null;
    legacyResult = null;
    try { recoveryStorage().removeItem(legacyAttemptKey); } catch { /* A future reload can safely confirm again. */ }
  }

  async function recoverLegacy() {
    if (!legacyAttempt || legacyBusy) return;
    legacyBusy = true;
    setBusy(true);
    legacyMessage = "Checking saved history…";
    renderLegacy();
    try {
      legacyResult = await recoverLegacyAttempt({api, attempt: legacyAttempt});
      if (legacyResult.kind === "saved") {
        legacyMessage = "This older checklist save was already saved. Loading its current checklist and history…";
        await onLegacyProvider(legacyResult.provider);
      } else {
        legacyMessage = legacyResult.event
          ? "The operation has different saved values. This draft is retained; no change was submitted."
          : "The saved operation is unavailable. This draft is retained until you dismiss it; no change was submitted.";
      }
    } catch {
      legacyMessage = "The current saved view is unavailable. This draft is retained; check again when data loads.";
    } finally {
      legacyBusy = false;
      setBusy(false);
      renderLegacy();
    }
  }

  checkLegacy.addEventListener("click", recoverLegacy);
  dismissLegacy.addEventListener("click", () => { forgetLegacy(); legacyMessage = ""; renderLegacy(); });
  renderLegacy();

  function remember() {
    try {
      if (pending) recoveryStorage().setItem(pendingKey, JSON.stringify(pending));
      else recoveryStorage().removeItem(pendingKey);
    } catch { /* The current page still retains the operation identity. */ }
  }

  function setMessage(value, requirementId = editId, providerId = provider?.id) {
    message = value;
    messageContext = {providerId, requirementId};
  }

  function messageMatches(requirementId) {
    return messageContext?.providerId === provider?.id && messageContext?.requirementId === requirementId;
  }

  function showNotice() {
    const sameProvider = pending && provider?.id === pending.providerId;
    notice.textContent = pending && !sameProvider
      ? "A checklist save needs confirmation for " + pending.providerName + ". Select that provider to recover it."
      : pending && provider?.archived_at
        ? "This checklist save is retained. Restore the provider before retrying the same save."
        : message;
    retry.hidden = !pending || !sameProvider || roleSelect.value !== "manager" || Boolean(provider.archived_at);
    retry.disabled = busy;
  }

  function syncControls() {
    if (editorFields) editorFields.disabled = busy;
    body.querySelectorAll(".requirement-history-trigger").forEach(button => { button.disabled = busy; });
    body.querySelectorAll(".requirement-row").forEach(row => { row.classList.toggle("requirement-clickable", !busy); });
    if (syncDraft) syncDraft();
    showNotice();
    renderLegacy();
    onEditorChange();
  }

  function placeEditor() {
    if (!editorFields) return;
    const inHistory = editorHost && editId !== null && hostRequirementId === editId;
    const parent = inHistory ? editorHost : editorCell;
    if (editorFields.parentNode !== parent) parent.append(editorFields);
    editorRow.hidden = Boolean(inHistory);
  }

  function startEdit(requirementId, {preserveFeedback = false} = {}) {
    if (busy || needsRefresh || pending || !provider || provider.archived_at || roleSelect.value !== "manager"
        || (editId !== null && editId !== requirementId)) return;
    if (!canOpenEditor()) return;
    const requirement = provider.requirements.find(item => item.id === requirementId);
    if (!requirement) return;
    if (editId === null) {
      editId = requirementId;
      draft = {status: requirement.status, scheduled_date: requirement.scheduled_date, deadline: requirement.deadline, comment: null};
      if (!preserveFeedback || !messageMatches(requirementId)) setMessage("", requirementId);
      draw();
    }
    editor.focus();
  }

  async function sendAttempt() {
    if (busy || !pending || provider?.id !== pending.providerId || provider.archived_at || roleSelect.value !== "manager") return;
    const attempt = pending;
    setMessage("Saving checklist changes…", attempt.requirementId, attempt.providerId);
    setBusy(true);
    showNotice();
    try {
      await api("/providers/" + attempt.providerId + "/requirements/" + attempt.requirementId + "/edits", {
        method: "POST", headers: {"Content-Type": "application/json", "X-Demo-Role": roleSelect.value}, body: JSON.stringify(attempt.body)
      });
      attempt.confirmed = true;
      remember();
      await onSaved();
      setMessage("Checklist changes saved. The checklist and history are up to date.", attempt.requirementId, attempt.providerId);
    } catch (error) {
      if (attempt.confirmed) setMessage("Checklist changes saved, but the view could not refresh. Use Refresh data or Retry checklist save.", attempt.requirementId, attempt.providerId);
      else if (!uncertain && isDefiniteDemoDenial(error)) {
        pending = null;
        remember();
        setMessage(demoLimitMessage(error), attempt.requirementId, attempt.providerId);
      } else if (!error.status || error.status >= 500 || error.status === 429 || demoLimitMessage(error)) {
        uncertain = true;
        setMessage(demoLimitMessage(error) ? demoLimitMessage(error) + " The earlier save still needs confirmation."
          : "The checklist save could not be confirmed. Retry checklist save to recover the same attempt.", attempt.requirementId, attempt.providerId);
      }
      else {
        pending = null;
        remember();
        setMessage(error.message, attempt.requirementId, attempt.providerId);
        if (error.status === 409) {
          const current = provider.requirements.find(item => item.id === attempt.requirementId);
          if (current && draft?.comment) {
            draft = {status: current.status, scheduled_date: current.scheduled_date, deadline: current.deadline, comment: draft.comment};
          } else { editId = null; draft = null; }
          needsRefresh = true;
          draw();
          try { await onSaved(); } catch {
            setMessage(error.message + (draft?.comment ? " Your comment is retained for reading or copying." : "")
              + " Refresh history or Refresh data before editing again.", attempt.requirementId, attempt.providerId);
          }
        }
      }
    } finally { setBusy(false); }
  }

  function renderEditor(row, requirement, choices) {
    editorRow = text(body, "tr", "", "requirement-editor");
    editorRow.setAttribute("role", "row");
    row.after(editorRow);
    const cell = text(editorRow, "td", "");
    cell.setAttribute("role", "cell");
    cell.colSpan = 5;
    editorCell = cell;
    editor = createChecklistEditor({requirement, choices, draft, onNewStatusChoice,
      onChange: onEditorChange,
      onCancel: () => {
        if (editorHost && onEditorCancel()) return;
        editId = null; draft = null; draw();
      },
      onSave: async () => {
        if (busy || pending) return;
        const valuesChanged = ["status", "scheduled_date", "deadline"].some(field => draft[field] !== requirement[field]);
        if (!valuesChanged) {
          const submittedDraft = draft;
          if (await onCommentSave(requirement.id, draft.comment) && draft === submittedDraft) {
            editId = null; draft = null; draw();
          }
          return;
        }
        uncertain = false;
        pending = {providerId: provider.id, providerName: provider.name, requirementId: requirement.id, confirmed: false,
          body: {operation_id: crypto.randomUUID(), expected_version: requirement.version, ...draft}};
        remember();
        sendAttempt();
      }
    });
    editorFields = editor.element;
    cell.append(editorFields);
    syncDraft = () => editor.sync({busy, pending: Boolean(pending) || commentPending(), archived: Boolean(provider?.archived_at), blocked: needsRefresh});
  }

  function renderRequirementDetails(row, requirement) {
    const details = requirementDetails(requirement);
    const next = row.nextElementSibling;
    const anchor = next?.classList.contains("requirement-editor") ? next : row;
    const adjacent = anchor.nextElementSibling;
    const existing = adjacent?.classList.contains("requirement-suggestions") ? adjacent : null;
    if (!details) {
      existing?.remove();
      return;
    }
    const detailsRow = existing || document.createElement("tr");
    if (!existing) {
      detailsRow.className = "requirement-suggestions";
      detailsRow.setAttribute("role", "row");
      detailsRow.dataset.requirementId = requirement.id;
      anchor.after(detailsRow);
    }
    const cell = detailsRow.firstElementChild || text(detailsRow, "td", "");
    cell.setAttribute("role", "cell");
    cell.colSpan = 5;
    if (cell.firstElementChild !== details) cell.replaceChildren(details);
  }

  function draw(preservedEditor = null) {
    const preservedSync = syncDraft;
    if (!preservedEditor) {
      editorFields?.remove();
      editorRow = null; editorFields = null; editorCell = null; editor = null;
    }
    body.replaceChildren();
    syncDraft = null;
    if (!provider) { showNotice(); return; }
    const indicators = new Map(monitoring.requirements.map(row => [row.requirement_id, row]));
    const catalog = new Map(options.map(row => [row.requirement_id, row]));
    orderChecklist(provider.requirements).forEach((requirement, index) => {
      const row = text(body, "tr", "", "requirement-row " + (index % 2 ? "stripe-even" : "stripe-odd"));
      row.setAttribute("role", "row");
      row.dataset.requirementId = requirement.id;
      row.classList.toggle("editing", editId === requirement.id);
      const name = text(row, "td", "");
      const history = text(name, "button", requirement.name, "requirement-history-trigger");
      history.type = "button";
      history.setAttribute("aria-haspopup", "dialog");
      history.addEventListener("click", event => {
        if (busy || event.defaultPrevented) return;
        if (event.detail > 0 && window.getSelection()?.isCollapsed === false) return;
        onHistory(requirement, history);
      });
      row.addEventListener("click", event => {
        if (busy || event.defaultPrevented || event.button !== 0 || window.getSelection()?.isCollapsed === false) return;
        if (event.target instanceof Element && event.target.closest("button,a,input,select,textarea,[contenteditable]")) return;
        onHistory(requirement, history);
      });
      if (requirement.checklist_template_id === null) text(name, "span", "Additional · this provider only", "provider-additional-label");
      if (editId === requirement.id) text(name, "span", "Editing", "editing-label");
      savedCell(row, "Status", statusBadge(requirement.status, catalog.get(requirement.id)?.status_tone));
      savedCell(row, "Expected completion date", requirement.scheduled_date || "Not set");
      savedCell(row, "Deadline", requirement.deadline || "Not set");
      const indicator = indicators.get(requirement.id);
      const label = savedCell(row, "Monitoring", monitoringLabel(indicator), "indicator " + (indicator.completion === "outstanding" && indicator.deadline_state === "past" ? "overdue" : indicator.completion));
      label.dataset.monitoring = "";
      const columns = ["requirement", "status", "expected-date", "deadline", "monitoring"];
      [...row.cells].forEach((cell, column) => {
        cell.setAttribute("role", "cell");
        cell.setAttribute("headers", "checklist-column-" + columns[column]);
      });
      if (editId === requirement.id) {
        if (preservedEditor) { row.after(preservedEditor); syncDraft = preservedSync; }
        else renderEditor(row, requirement, catalog.get(requirement.id)?.statuses || [requirement.status]);
      }
      renderRequirementDetails(row, requirement);
    });
    placeEditor();
    syncControls();
  }

  retry.addEventListener("click", sendAttempt);
  return {
    recoverLegacy,
    startEdit,
    draftState: () => ({requirementId: editId, dirty: Boolean(editor?.isDirty()), pending: Boolean(pending) || commentPending()}),
    discardDraft() {
      if (pending || commentPending()) return false;
      editId = null; draft = null; draw();
      return true;
    },
    retrySave: sendAttempt,
    setEditorHost(requirementId, host) {
      hostRequirementId = requirementId; editorHost = host;
      placeEditor();
      const canEdit = Boolean(provider && !provider.archived_at && roleSelect.value === "manager"
        && provider.requirements.some(item => item.id === requirementId));
      const other = editId !== null && editId !== requirementId
        ? provider?.requirements.find(item => item.id === editId) : null;
      let feedback = messageMatches(requirementId) || (pending && pending.providerId !== provider?.id) ? notice.textContent : "";
      if (pending && provider && pending.providerId === provider.id && pending.requirementId !== requirementId) {
        const name = provider.requirements.find(item => item.id === pending.requirementId)?.name || "the requirement with the unconfirmed save";
        feedback = "Select " + name + " to recover the checklist save before editing another requirement.";
      } else if (other) {
        feedback = "Save or cancel the edit for " + other.name + " before editing another requirement.";
      }
      return {canEdit, editing: canEdit && editId === requirementId,
        mounted: editId !== null && editId === requirementId && Boolean(editorFields),
        readOnly: Boolean(provider?.archived_at || needsRefresh),
        dirty: editId === requirementId && Boolean(editor?.isDirty()),
        blocked: busy || needsRefresh || Boolean(pending) || Boolean(other),
        message: feedback,
        canRetry: canEdit && !retry.hidden && pending?.requirementId === requirementId};
    },
    refreshRequirementDetails() {
      if (!provider) return;
      const requirements = new Map(provider.requirements.map(requirement => [String(requirement.id), requirement]));
      body.querySelectorAll(".requirement-row").forEach(row => renderRequirementDetails(row, requirements.get(row.dataset.requirementId)));
    },
    render(nextProvider, nextMonitoring, nextOptions) {
      if (nextProvider) needsRefresh = false;
      const previous = provider?.requirements.find(r => r.id === editId);
      const next = nextProvider?.requirements.find(r => r.id === editId);
      const unchanged = provider?.id === nextProvider?.id && previous && next && previous.version === next.version
        && !nextProvider.archived_at && roleSelect.value === "manager";
      const preservedEditor = unchanged ? editorRow : null;
      const retainedComment = !pending?.confirmed && provider?.id === nextProvider?.id && previous && next && draft?.comment;
      if (previous && !unchanged && provider?.id === nextProvider?.id && !pending?.confirmed) {
        setMessage("The checklist changed. Review the current saved values before editing.", previous.id, provider.id);
      }
      if (!preservedEditor) {
        if (retainedComment) {
          draft = {status: next.status, scheduled_date: next.scheduled_date, deadline: next.deadline, comment: retainedComment};
          setMessage(nextProvider.archived_at
            ? "The provider is archived. Your comment is retained for reading or copying; Cancel discards it."
            : "The checklist changed. Your comment is retained; review the refreshed saved values before saving.", next.id, nextProvider.id);
        } else { editId = null; draft = null; }
      }
      provider = nextProvider;
      monitoring = nextMonitoring;
      options = nextOptions;
      if (preservedEditor) {
        const choices = options.find(item => item.requirement_id === editId);
        editor.setChoices(choices?.statuses || [next.status], choices?.status_aliases || {});
      }
      draw(preservedEditor);
    },
    setBusy(value) { busy = value; syncControls(); },
    resetDraft() { editId = null; draft = null; draw(); },
    hasCommentDraft() { return Boolean(draft?.comment); },
    hasEditor() { return editId !== null; },
    resolveComment(attempt) {
      if (attempt.origin === "checklist" && provider?.id === attempt.providerId
          && editId === attempt.requirementId && draft?.comment === attempt.body.comment) {
        editId = null; draft = null; draw();
      }
    },
    commentFeedback(value, requirementId) {
      if (editId === requirementId || editId === null) { setMessage(value, requirementId); syncControls(); }
    },
    syncRole() { editId = null; draft = null; draw(); },
    onSnapshotLoaded(edits = []) {
      if (legacyResult?.kind === "saved" && provider?.id === legacyResult.provider.id
          && edits.some(event => event.id === legacyResult.event.id && event.operation_id === legacyResult.event.operation_id)) {
        forgetLegacy();
        legacyMessage = "This older checklist save was already saved. The current checklist and history are loaded.";
        renderLegacy();
      }
      if (pending?.confirmed && provider?.id === pending.providerId
          && edits.some(event => event.operation_id === pending.body.operation_id && event.requirement_id === pending.requirementId)) {
        const resolvedId = pending.requirementId;
        pending = null;
        remember();
        if (editId === resolvedId) { editId = null; draft = null; }
        setMessage("Checklist changes saved. The checklist and history are up to date.", resolvedId);
        draw();
      }
    }
  };
}
