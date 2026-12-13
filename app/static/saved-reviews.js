"use strict";

import {recoveryStorage} from "./session-storage.js";

const key = "onboard-hq:pending-review:v1";

function restore() {
  try {
    const value = JSON.parse(recoveryStorage().getItem(key));
    if (value && [value.providerId, value.updateId, value.suggestionId].every(id => Number.isSafeInteger(id) && id > 0)
        && value.role === "manager" && ["approve", "correct", "reject"].includes(value.body?.action)
        && (value.body.comment === undefined || value.body.comment === null
          || typeof value.body.comment === "string" && [...value.body.comment.trim()].length <= 2000)
        && ["approved", "corrected", "rejected"].includes(value.expected?.outcome)
        && (value.expected.status === null || typeof value.expected.status === "string")
        && (value.expected.date === null || /^\d{4}-\d{2}-\d{2}$/.test(value.expected.date))) return value;
  } catch { /* Invalid drafts cannot authorize a review request. */ }
  return null;
}

function matches(decision, attempt) {
  return decision.suggestion_id === attempt.suggestionId && decision.outcome === attempt.expected.outcome
    && decision.applied_status === attempt.expected.status && decision.applied_scheduled_date === attempt.expected.date
    && (decision.comment || null) === (attempt.body.comment?.trim() || null);
}

export function setupSavedReviews({api, getProvider, getRole, getHistory, setBusy, onSaved, onStatus}) {
  let pending = restore(), busy = false, conflict = false;
  const retry = document.getElementById("retry-review");
  const dismiss = document.getElementById("dismiss-review");
  const notice = document.getElementById("review-recovery-status");

  function remember() {
    try {
      if (pending) recoveryStorage().setItem(key, JSON.stringify(pending));
      else recoveryStorage().removeItem(key);
    } catch { /* Retain the current in-memory decision. */ }
  }

  function syncControls() {
    const provider = getProvider();
    retry.hidden = !pending;
    retry.disabled = busy || conflict || getRole() !== "manager" || provider?.id !== pending?.providerId || Boolean(provider?.archived_at);
    dismiss.hidden = !pending || !conflict;
    dismiss.disabled = busy;
    notice.textContent = !pending ? "" : conflict
      ? "The saved decision differs from this retained attempt. No comment or checklist values were overwritten."
      : "A Manager decision needs confirmation. Select its provider in Manager mode and retry the retained decision.";
    document.querySelectorAll(".review-fields").forEach(fields => {
      fields.disabled = busy || Boolean(pending) || !provider || Boolean(provider.archived_at);
    });
  }

  function reconcile(history) {
    if (!pending || getProvider()?.id !== pending.providerId) { syncControls(); return; }
    const update = history.find(item => item.id === pending.updateId);
    const decision = update?.suggestions.find(item => item.id === pending.suggestionId)?.decision;
    if (decision) {
      if (matches(decision, pending)) { pending = null; conflict = false; remember(); }
      else conflict = true;
    }
    syncControls();
  }

  async function resolveConflict(attempt) {
    try {
      const update = await api("/updates/" + attempt.updateId);
      const suggestion = update.suggestions.find(item => item.id === attempt.suggestionId);
      if (suggestion?.decision) {
        if (!matches(suggestion.decision, attempt)) {
          conflict = true;
          onStatus("The saved decision differs from this retained attempt. Its original comment is retained for comparison.");
          try { await onSaved(); } catch { /* Keep the frozen conflict and terminal comparison. */ }
          return;
        }
        await onSaved();
        pending = null;
        remember();
        onStatus("Manager decision saved. The checklist and history are up to date.");
        return;
      }
      const current = await api("/providers/" + attempt.providerId);
      const requirement = current.requirements.find(item => item.id === suggestion?.requirement_id);
      if (requirement && suggestion && requirement.version !== suggestion.requirement_version) {
        await onSaved();
        pending = null;
        remember();
        onStatus("The checklist changed after extraction. The comment draft is retained; reanalyze before approving or reject the old suggestion.");
      } else {
        onStatus("The decision could not be confirmed. The original attempt is retained; retry to check saved history.");
      }
    } catch {
      onStatus("The decision could not be confirmed from saved history. The original attempt is retained; retry when saved data is available.");
    }
  }

  async function send(checkFirst = false) {
    const provider = getProvider();
    if (busy || !pending || conflict || provider?.id !== pending.providerId || provider.archived_at || getRole() !== "manager") return;
    const attempt = pending;
    let saved = false;
    setBusy(true);
    try {
      let decision = null;
      if (checkFirst) {
        const update = await api("/updates/" + attempt.updateId);
        decision = update.suggestions.find(item => item.id === attempt.suggestionId)?.decision;
      }
      if (!decision) decision = await api("/suggestions/" + attempt.suggestionId + "/review", {
        method: "POST", headers: {"Content-Type": "application/json", "X-Demo-Role": attempt.role}, body: JSON.stringify(attempt.body)
      });
      if (!matches(decision, attempt)) {
        conflict = true;
        onStatus("The saved decision differs from this retained attempt. Refresh history to inspect it.");
        return;
      }
      saved = true;
      await onSaved();
      pending = null;
      remember();
      onStatus("Manager decision saved. The checklist and history are up to date.");
    } catch (error) {
      if (error.status === 409) {
        await resolveConflict(attempt);
      } else if (!error.status || error.status >= 500 || saved) {
        onStatus(saved ? "Decision saved, but the view could not refresh. Retry the retained decision."
          : "The Manager decision could not be confirmed. Retry the retained decision to check saved history.");
      } else {
        pending = null;
        remember();
        onStatus(error.message);
      }
    } finally { setBusy(false); syncControls(); }
  }

  retry.addEventListener("click", () => send(true));
  dismiss.addEventListener("click", () => { if (!busy && conflict) { pending = null; conflict = false; remember(); syncControls(); } });
  return {
    async decide(suggestion, body) {
      const provider = getProvider();
      if (busy || pending || !provider || provider.archived_at || getRole() !== "manager") return;
      const update = getHistory().find(item => item.suggestions.some(item => item.id === suggestion.id));
      const current = provider.requirements.find(item => item.id === suggestion.requirement_id);
      if (!update || !current) return;
      const rejected = body.action === "reject";
      const date = body.date_action === "set" ? body.corrected_date : body.date_action === "clear" ? null
        : suggestion.proposed_date || current.scheduled_date || null;
      pending = {providerId: provider.id, updateId: update.id, suggestionId: suggestion.id, role: "manager", body: {...body},
        expected: {outcome: {approve: "approved", correct: "corrected", reject: "rejected"}[body.action],
          status: rejected ? null : body.corrected_status ?? suggestion.proposed_status, date: rejected ? null : date}};
      remember();
      await send();
    },
    reconcile,
    setBusy(value) { busy = value; syncControls(); }
  };
}
