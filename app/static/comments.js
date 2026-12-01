"use strict";

import {restoreComment, rememberComment, sameComment} from "./comment-recovery.js";

function text(parent, tag, value) {
  const node = document.createElement(tag);
  node.textContent = value;
  parent.append(node);
  return node;
}

export function setupComments({api, getProvider, getRole, setBusy, onSaved, canCompose = () => true,
  onResolved = () => {}, onEditorFeedback = () => {}, onStatus = () => {}, onChange = () => {}}) {
  let storage = null;
  try { storage = sessionStorage; } catch { /* Saving still works using the in-memory identity. */ }
  let pending = restoreComment(storage), draft = null, busy = false;
  let message = pending ? "A comment save needs confirmation. Retry the saved comment." : "";
  let selectedId = null, host = null;
  const fields = document.createElement("fieldset");
  fields.className = "comment-fields";
  text(fields, "legend", "Add a comment");
  const label = text(fields, "label", "Comment");
  const input = document.createElement("textarea");
  input.id = "requirement-comment";
  input.rows = 3;
  input.placeholder = "Sent out to candidate";
  label.htmlFor = input.id;
  fields.append(input);
  text(fields, "p", "Comments record reported activity. They do not change saved status or dates.");
  const actions = text(fields, "div", "");
  actions.className = "actions";
  const saveButton = text(actions, "button", "Save comment");
  saveButton.type = "button";
  saveButton.className = "primary";
  const cancel = text(actions, "button", "Cancel");
  cancel.type = "button";

  function sync() {
    const count = [...input.value.trim()].length;
    input.setCustomValidity(count > 2000 ? "Use 2,000 characters or fewer." : "");
    fields.disabled = busy || Boolean(pending);
    input.readOnly = Boolean(getProvider()?.archived_at);
    saveButton.disabled = busy || Boolean(pending) || input.readOnly || count === 0 || count > 2000;
    onChange();
  }

  function clear() {
    pending = null;
    draft = null;
    input.value = "";
    rememberComment(storage, null);
    fields.remove();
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
      else if (!error.status || error.status >= 500) message = "The comment could not be confirmed. Retry the saved comment to recover the same attempt.";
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
    rememberComment(storage, pending);
    return send();
  }

  function resolve(attempt) {
    clear();
    message = "Comment saved. The checklist and history are up to date.";
    onResolved(attempt);
    if (attempt.origin === "checklist") onEditorFeedback(message, attempt.requirementId);
  }

  input.addEventListener("input", () => { if (draft) draft.text = input.value; sync(); });
  saveButton.addEventListener("click", () => { if (draft && !saveButton.disabled) save(draft.requirementId, input.value, "composer"); });
  cancel.addEventListener("click", () => { if (!pending) { draft = null; input.value = ""; fields.remove(); message = ""; sync(); } });

  return {
    start, save, canSelect,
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
      const feedback = pending && !samePending
        ? "A comment save needs confirmation for " + pending.providerName + " · " + pending.requirementName + ". Select that requirement to recover it."
        : pending && getRole() !== pending.role
          ? "Switch to simulated " + (pending.role === "manager" ? "Manager" : "Non-manager") + " to retry this comment."
          : message;
      return {canComment, editing: Boolean(sameDraft && draft.origin === "composer"), blocked: busy || Boolean(pending),
        message: feedback, canRetry: canComment && samePending && getRole() === pending.role};
    }
  };
}
