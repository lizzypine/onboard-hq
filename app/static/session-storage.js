"use strict";

const keys = new Set([
  "onboard-hq:provider-creation:v1", "onboard-hq:pending-checklist-edit:v2", "onboard-hq:pending-checklist-edit",
  "onboard-hq:pending-comment:v1", "onboard-hq:pending-review:v1", "onboard-hq:pending-status-choice:v1",
  "onboard-hq:pending-source-operation:v1", "onboard-hq:pending-questions:v1"
]);
let context = null;

export function clearRecovery() {
  context = null;
  try { for (const key of keys) sessionStorage.removeItem(key); } catch { /* Memory state is still cleared by the session owner. */ }
}

export function recoveryStorage() {
  const storage = window.sessionStorage;
  return {
    getItem(key) {
      if (!keys.has(key) || !context) return null;
      const raw = storage.getItem(key);
      if (raw === null || context.development) return raw;
      try {
        const envelope = JSON.parse(raw);
        if (envelope?.workspaceId === context.workspace_id && envelope?.contextId === context.context_id
            && Object.hasOwn(envelope, "payload")) return JSON.stringify(envelope.payload);
      } catch { /* Unbound or unreadable records cannot cross the authentication boundary. */ }
      storage.removeItem(key);
      return null;
    },
    setItem(key, raw) {
      if (!keys.has(key) || !context) throw new Error("The recovery context is unavailable.");
      storage.setItem(key, context.development ? raw : JSON.stringify({
        workspaceId: context.workspace_id, contextId: context.context_id, payload: JSON.parse(raw)
      }));
    },
    removeItem(key) { if (keys.has(key)) storage.removeItem(key); }
  };
}

export function bindRecovery(info) {
  if (context && context.context_id !== info.context_id) clearRecovery();
  context = Object.freeze({...info});
  try { const storage = recoveryStorage(); for (const key of keys) storage.getItem(key); } catch { /* Controllers retain in-memory retry identities. */ }
}
