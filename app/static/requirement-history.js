"use strict";

import {historyEvents} from "./history-events.js?v=2";
import {renderHistoryEntry} from "./history-render.js?v=4";

export function setupRequirementHistory({dialog, trigger, fallbackFocus, onRefresh, onEdit, onEditorView, onRetry,
  onComment, onCommentView, onCommentRetry, canSelect = () => true, onBeforeClose = () => true}) {
  const filter = dialog.querySelector("#history-requirement");
  const context = dialog.querySelector("#history-context");
  const current = dialog.querySelector("#history-current");
  const entries = dialog.querySelector("#history-entries");
  const notice = dialog.querySelector("#history-status");
  const refresh = dialog.querySelector("#refresh-history");
  const edit = dialog.querySelector("#edit-history");
  const editorHost = dialog.querySelector("#history-editor");
  const editNotice = dialog.querySelector("#history-edit-status");
  const retry = dialog.querySelector("#retry-history-edit");
  const addComment = dialog.querySelector("#add-history-comment");
  const commentRetry = dialog.querySelector("#retry-history-comment");
  const commentNotice = dialog.querySelector("#history-comment-status");
  const commentHost = dialog.querySelector("#history-comment-editor");
  const title = dialog.querySelector("#history-heading");
  const disclosure = dialog.querySelector("#history-disclosure");
  const activityToggle = dialog.querySelector("#toggle-requirement-activity");
  const footer = dialog.querySelector("footer");
  let provider = null, updates = [], edits = [], comments = [], selectedId = null, busy = false;
  let opener = null, openerId = null, openingProvider = null;
  let deferredFocus = null;
  let navigating = false, startingEditor = false;

  function syncEditor() {
    let view = onEditorView(dialog.open ? selectedId : null, dialog.open ? editorHost : null);
    let commentView = onCommentView(dialog.open ? selectedId : null, dialog.open ? commentHost : null);
    if (dialog.open && !navigating && !startingEditor && view.canEdit && !view.mounted
        && !view.blocked && !commentView.editing && !commentView.blocked) {
      startingEditor = true;
      try { onEdit(selectedId, {preserveFeedback: true}); } finally { startingEditor = false; }
      view = onEditorView(selectedId, editorHost);
      commentView = onCommentView(selectedId, commentHost);
    }
    current.hidden = selectedId === null || Boolean(view.mounted && !view.readOnly);
    footer.hidden = Boolean(view.mounted || commentView.editing);
    edit.hidden = !view.canEdit || view.mounted;
    edit.disabled = busy || view.blocked;
    editNotice.textContent = view.message;
    retry.hidden = !view.canRetry;
    retry.disabled = busy;
    addComment.hidden = !commentView.canComment || commentView.editing || view.mounted;
    addComment.disabled = busy || commentView.blocked;
    commentRetry.hidden = !commentView.canRetry;
    commentRetry.disabled = busy;
    commentNotice.textContent = commentView.message;
    if (commentView.editing) edit.disabled = true;
  }

  function focusOpener(source, requirementId) {
    const target = source?.isConnected && !dialog.contains(source) ? source : requirementId === null ? fallbackFocus
      : document.querySelector('.requirement-row[data-requirement-id="' + requirementId + '"] .requirement-history-trigger');
    (target || fallbackFocus).focus();
  }

  function syncControls() {
    trigger.disabled = busy || !provider;
    activityToggle.disabled = busy || !provider || selectedId === null;
    refresh.disabled = busy || !provider;
    filter.disabled = busy || !provider;
    syncEditor();
  }

  function draw() {
    const requirement = provider.requirements.find(item => item.id === selectedId);
    title.textContent = requirement ? "Edit requirement" : "Update history";
    context.textContent = provider.name + (provider.archived_at ? " · Archived" : "");
    current.replaceChildren();
    current.hidden = !requirement;
    if (requirement) {
      for (const [label, value] of [["Status", requirement.status], ["Expected completion date", requirement.scheduled_date], ["Deadline", requirement.deadline]]) {
        const item = document.createElement("label");
        item.textContent = label;
        const input = document.createElement("input");
        input.type = "text";
        input.readOnly = true;
        input.value = value || "Not set";
        item.append(input); current.append(item);
      }
    }
    entries.replaceChildren();
    const events = historyEvents(provider.id, updates, edits, selectedId, comments);
    if (!events.length) {
      const empty = document.createElement("p");
      empty.textContent = selectedId === null ? "No saved updates yet." : "No saved activity for this requirement.";
      entries.append(empty);
    }
    events.forEach(entry => renderHistoryEntry(entries, entry, {showRequirement: selectedId === null}));
  }

  function setActivityExpanded(expanded) {
    disclosure.hidden = !expanded;
    activityToggle.setAttribute("aria-expanded", String(expanded));
    activityToggle.textContent = expanded ? "Hide requirement activity" : "View requirement activity";
  }

  function resetHistoryDisclosure() {
    trigger.hidden = selectedId === null;
    activityToggle.hidden = selectedId === null;
    dialog.querySelector("#history-activity-actions").hidden = selectedId === null;
    dialog.querySelector("#history-section-heading").hidden = selectedId === null;
    dialog.querySelector("#history-global-heading").hidden = selectedId !== null;
    dialog.querySelector("#history-activity-help").textContent = selectedId === null
      ? "Review saved activity across this provider's requirements."
      : "Review saved changes, comments and update decisions.";
    dialog.querySelector("#history-section").setAttribute("aria-labelledby", selectedId === null ? "history-global-heading" : "history-section-heading");
    setActivityExpanded(selectedId === null);
  }

  function open(requirementId = null, source = fallbackFocus) {
    if (!provider || busy || (requirementId !== null && !provider.requirements.some(item => item.id === requirementId))) return;
    navigating = true;
    try { if (!canSelect(provider.id, requirementId)) return; } finally { navigating = false; }
    selectedId = requirementId;
    filter.value = requirementId === null ? "" : String(requirementId);
    opener = source; openerId = requirementId; openingProvider = provider.id;
    deferredFocus = null;
    notice.textContent = "";
    draw();
    resetHistoryDisclosure();
    dialog.showModal();
    syncControls();
    dialog.querySelector(".history-body").scrollTop = 0;
  }

  function requestClose() {
    navigating = true;
    try {
      if (!onBeforeClose()) return;
      dialog.close();
    } finally { navigating = false; }
  }

  trigger.addEventListener("click", () => {
    if (selectRequirement(null)) filter.focus();
  });
  activityToggle.addEventListener("click", () => {
    if (!busy && provider && selectedId !== null) setActivityExpanded(disclosure.hidden);
  });
  dialog.querySelectorAll("[data-close-history]").forEach(button => button.addEventListener("click", requestClose));
  dialog.addEventListener("cancel", event => { event.preventDefault(); requestClose(); });
  let backdropStart = false, backdropClick = false;
  function outside(event) {
    const bounds = dialog.getBoundingClientRect();
    return event.target === dialog && (event.clientX < bounds.left || event.clientX > bounds.right
      || event.clientY < bounds.top || event.clientY > bounds.bottom);
  }
  dialog.addEventListener("pointerdown", event => {
    backdropStart = event.isPrimary && event.button === 0 && outside(event);
    backdropClick = false;
  });
  dialog.addEventListener("pointerup", event => {
    backdropClick = backdropStart && outside(event);
    backdropStart = false;
  });
  dialog.addEventListener("pointercancel", () => { backdropStart = false; backdropClick = false; });
  dialog.addEventListener("click", event => {
    const dismiss = backdropClick && outside(event);
    backdropClick = false;
    if (dismiss) requestClose();
  });
  function availableForTab(node) {
    if (node.matches(":disabled") || !node.getClientRects().length) return false;
    for (let parent = node.parentElement; parent && parent !== dialog; parent = parent.parentElement) {
      if (parent.tagName === "DETAILS" && !parent.open && parent.querySelector(":scope > summary") !== node) return false;
    }
    return true;
  }
  dialog.addEventListener("keydown", event => {
    if (event.key !== "Tab") return;
    const controls = [...dialog.querySelectorAll("button,select,input,textarea,summary")].filter(availableForTab);
    const first = controls[0], last = controls.at(-1);
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });
  dialog.addEventListener("close", () => {
    syncEditor();
    if (provider?.id === openingProvider) {
      if (busy) deferredFocus = {source: opener, requirementId: openerId, providerId: openingProvider};
      else focusOpener(opener, openerId);
    }
    opener = null;
  });
  function selectRequirement(nextId) {
    if (busy || !provider || !dialog.open) return false;
    navigating = true;
    try {
      if (!canSelect(provider.id, nextId)) { filter.value = selectedId === null ? "" : String(selectedId); return false; }
    } finally { navigating = false; }
    selectedId = nextId;
    filter.value = nextId === null ? "" : String(nextId);
    draw();
    resetHistoryDisclosure();
    syncControls();
    return true;
  }
  filter.addEventListener("change", () => selectRequirement(filter.value === "" ? null : Number(filter.value)));
  edit.addEventListener("click", () => onEdit(selectedId));
  retry.addEventListener("click", onRetry);
  addComment.addEventListener("click", () => onComment(selectedId));
  commentRetry.addEventListener("click", onCommentRetry);
  refresh.addEventListener("click", async () => {
    if (busy || !provider) return;
    notice.textContent = "Refreshing history…";
    try {
      await onRefresh();
      notice.textContent = "History is up to date.";
    } catch {
      notice.textContent = "History could not refresh. Showing the last loaded records.";
    }
  });

  return {
    open,
    syncEditor,
    cancelEdit() { if (!dialog.open) return false; requestClose(); return true; },
    setBusy(value) {
      busy = value; syncControls();
      if (!busy && deferredFocus) {
        if (provider?.id === deferredFocus.providerId && document.activeElement === document.body) {
          focusOpener(deferredFocus.source, deferredFocus.requirementId);
        }
        deferredFocus = null;
      }
    },
    render(nextProvider, nextUpdates, nextEdits, nextComments = []) {
      const sameProvider = provider?.id === nextProvider?.id;
      provider = nextProvider; updates = nextUpdates; edits = nextEdits; comments = nextComments;
      if (!sameProvider || !provider) {
        deferredFocus = null;
        openingProvider = null;
        if (dialog.open) dialog.close();
        selectedId = null;
        entries.replaceChildren(); current.replaceChildren(); context.textContent = "";
      }
      filter.replaceChildren();
      for (const [id, name] of [["", "All requirements"], ...(provider?.requirements || []).map(item => [item.id, item.name])]) {
        const option = document.createElement("option");
        option.value = id; option.textContent = name; filter.append(option);
      }
      if (selectedId !== null && !provider?.requirements.some(item => item.id === selectedId)) {
        selectedId = null;
        if (dialog.open) dialog.close();
      }
      filter.value = selectedId === null ? "" : String(selectedId);
      if (dialog.open) draw();
      syncControls();
    }
  };
}
