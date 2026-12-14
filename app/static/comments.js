"use strict";

import {recoveryStorage} from "./session-storage.js";

import {restoreComment, rememberComment, sameComment} from "./comment-recovery.js";
import {demoLimitMessage, isDefiniteDemoDenial} from "./demo-limits.js";

function text(parent, tag, value) {
  const node = document.createElement(tag);
  node.textContent = value;
  parent.append(node);
  return node;
}

export function setupComments({api, getProvider, getRole, setBusy, onSaved, canCompose = () => true,
  onResolved = () => {}, onEditorFeedback = () => {}, onStatus = () => {}, onChange = () => {}, onCancel = () => false}) {
  let storage = null;
  try { storage = recoveryStorage(); } catch { /* Saving still works using the in-memory identity. */ }
  let pending = restoreComment(storage), draft = null, busy = false;
  let uncertain = Boolean(pending);
  let message = pending ? "A comment save needs confirmation. Retry the saved comment." : "";
  let messageContext = pending ? {providerId: pending.providerId, requirementId: pending.requirementId} : null;
  let selectedId = null, host = null;
  const fields = document.createElement("fieldset");
  fields.className = "comment-fields";
  text(fields, "legend", "Add a comment");
  const label = text(fields, "label", "Add a comment (optional)");
  const input = document.createElement("textarea");
  input.id = "requirement-comment";
  input.rows = 3;
  input.placeholder = "Add context about this update…";
  label.htmlFor = input.id;
  fields.append(input);
  const help = text(fields, "p", "Your comment will be included in the update history.");
  help.id = "requirement-comment-help";
  input.setAttribute("aria-describedby", help.id);
  const actions = text(fields, "div", "");
  actions.className = "checklist-actions";
  const unsaved = text(actions, "span", "");
  unsaved.className = "checklist-unsaved";
  unsaved.setAttribute("role", "status");
  const buttons = text(actions, "div", "");
  buttons.className = "checklist-buttons";
  const saveButton = text(buttons, "button", "Save comment");
  saveButton.type = "button";
  saveButton.className = "primary";
  const cancel = text(buttons, "button", "Cancel");
  cancel.className = "checklist-cancel";
  cancel.type = "button";
  buttons.prepend(cancel);

  function sync() {
    const count = [...input.value.trim()].length;
    input.setCustomValidity(count > 2000 ? "Use 2,000 characters or fewer." : "");
    fields.disabled = busy || Boolean(pending);
    input.readOnly = Boolean(getProvider()?.archived_at);
    saveButton.disabled = busy || Boolean(pending) || input.readOnly || count === 0 || count > 2000;
    unsaved.textContent = count ? "Unsaved changes" : "";
    unsaved.hidden = !count || Boolean(pending);
    onChange();
  }

  function clear() {
    pending = null;
    uncertain = false;
    draft = null;
    input.value = "";
    rememberComment(storage, null);
    fields.remove();
  }

  function discardDraft() {
    if (pending) return false;
    draft = null;
    input.value = "";
    fields.remove();
    message = "";
    messageContext = null;
    sync();
    return true;
  }

  function canSelect(providerId, requirementId = undefined) {
    if (draft?.text.trim() && (draft.providerId !== providerId
        || (requirementId !== undefined && draft.requirementId !== requirementId))) {
      message = "Save or cancel the comment before selecting another provider or requirement.";
      onStatus(message);
      onChange();
      return false;
    }
    return true;
  }

  function start(requirementId) {
    const provider = getProvider();
    if (busy || pending || !provider || provider.archived_at || !canSelect(provider.id, requirementId)) return;
    if (!canCompose()) {
      message = "Save or cancel the checklist edit before starting a separate comment.";
      onStatus(message);
      onChange();
      return;
    }
    const requirement = provider.requirements.find(item => item.id === requirementId);
    if (!requirement) return;
    if (!draft || draft.requirementId !== requirementId || draft.providerId !== provider.id) {
      draft = {providerId: provider.id, requirementId, text: "", origin: "composer"};
      input.value = "";
    }
    message = "";
    messageContext = {providerId: provider.id, requirementId};
    sync();
    input.focus();
  }

  async function send(retry = false) {
    const provider = getProvider();
    if (busy || !pending || !provider || provider.id !== pending.providerId
        || provider.archived_at || getRole() !== pending.role) return false;
    const attempt = pending;
    message = retry ? "Checking the saved comment…" : "Saving comment…";
    if (attempt.origin === "checklist") onEditorFeedback(message, attempt.requirementId);
    setBusy(true);
    sync();
    try {
      let event = null;
      if (retry) {
        try { event = await api("/providers/" + attempt.providerId + "/comments/" + attempt.body.operation_id); }
        catch (error) { if (error.status !== 404) throw error; }
      }
      if (!event) event = await api("/providers/" + attempt.providerId + "/requirements/" + attempt.requirementId + "/comments", {
        method: "POST", headers: {"Content-Type": "application/json", "X-Demo-Role": attempt.role}, body: JSON.stringify(attempt.body)
      });
      if (!sameComment(event, attempt)) throw new Error("The saved comment has different input. The original attempt is retained.");
      attempt.confirmed = true;
      rememberComment(storage, attempt);
      await onSaved();
      if (pending === attempt) resolve(attempt);
      return true;
    } catch (error) {
      if (attempt.confirmed) message = "Comment saved, but the view could not refresh. Refresh data or retry the saved comment.";
      else if (!uncertain && isDefiniteDemoDenial(error)) {
        pending = null;
        rememberComment(storage, null);
        message = demoLimitMessage(error);
      } else if (!error.status || error.status >= 500 || error.status === 429 || demoLimitMessage(error)) {
        uncertain = true;
        message = demoLimitMessage(error) ? demoLimitMessage(error) + " The earlier save still needs confirmation."
          : "The comment could not be confirmed. Retry the saved comment to recover the same attempt.";
      }
      else {
        pending = null;
        rememberComment(storage, null);
        message = error.message;
      }
      if (attempt.origin === "checklist") onEditorFeedback(message, attempt.requirementId);
      return false;
    } finally { setBusy(false); sync(); }
  }

  async function save(requirementId, comment, origin = "checklist") {
    const provider = getProvider();
    const value = comment.trim();
    if (!provider || provider.archived_at || busy || pending || !value || [...value].length > 2000) return false;
    const requirement = provider.requirements.find(item => item.id === requirementId);
    if (!requirement || !canSelect(provider.id, requirementId)) return false;
    if (origin === "checklist" && draft?.text.trim()) {
      message = "Save or cancel the separate comment before saving a checklist comment.";
      onStatus(message);
      onChange();
      return false;
    }
    pending = {providerId: provider.id, providerName: provider.name, requirementId,
      requirementName: requirement.name, role: getRole(), origin, body: {operation_id: crypto.randomUUID(), comment: value}};
    uncertain = false;
    messageContext = {providerId: provider.id, requirementId};
    rememberComment(storage, pending);
    return send();
  }

  function resolve(attempt) {
    clear();
    messageContext = {providerId: attempt.providerId, requirementId: attempt.requirementId};
    message = "Comment saved. The checklist and history are up to date.";
    onResolved(attempt);
    if (attempt.origin === "checklist") onEditorFeedback(message, attempt.requirementId);
  }

  input.addEventListener("input", () => { if (draft) draft.text = input.value; sync(); });
  saveButton.addEventListener("click", () => { if (draft && !saveButton.disabled) save(draft.requirementId, input.value, "composer"); });
  cancel.addEventListener("click", () => { if (!onCancel()) discardDraft(); });

  return {
    start, save, canSelect,
    discardDraft,
    draftState: () => ({requirementId: draft?.requirementId ?? pending?.requirementId ?? null,
      dirty: Boolean(draft?.text.trim()), pending: Boolean(pending)}),
    retry: () => send(true),
    hasDraft: () => Boolean(draft?.text.trim()),
    allowEditor() {
      if (draft?.text.trim() || pending) {
        onStatus("Save or cancel the comment before opening a checklist editor.");
        return false;
      }
      draft = null;
      fields.remove();
      return true;
    },
    isPending: () => Boolean(pending),
    setBusy(value) { busy = value; sync(); },
    reconcile(events) {
      const saved = pending && events.find(event => sameComment(event, pending));
      if (saved && getProvider()?.id === pending.providerId) {
        resolve(pending);
      }
      sync();
    },
    view(requirementId, editorHost) {
      selectedId = requirementId; host = editorHost;
      const provider = getProvider();
      const sameDraft = draft && provider?.id === draft.providerId && selectedId === draft.requirementId;
      if (sameDraft && draft.origin === "composer" && host) { if (fields.parentNode !== host) host.append(fields); }
      else fields.remove();
      const canComment = Boolean(provider && !provider.archived_at && provider.requirements.some(item => item.id === selectedId));
      const samePending = pending && provider?.id === pending.providerId && selectedId === pending.requirementId;
      const currentMessage = messageContext?.providerId === provider?.id && messageContext?.requirementId === selectedId ? message : "";
      const feedback = pending && !samePending
        ? "A comment save needs confirmation for " + pending.providerName + " · " + pending.requirementName + ". Select that requirement to recover it."
        : pending && getRole() !== pending.role
          ? "Switch to simulated " + (pending.role === "manager" ? "Manager" : "Non-manager") + " to retry this comment."
          : currentMessage;
      return {canComment, editing: Boolean(sameDraft && draft.origin === "composer"), blocked: busy || Boolean(pending),
        message: feedback, canRetry: canComment && samePending && getRole() === pending.role};
    }
  };
}
