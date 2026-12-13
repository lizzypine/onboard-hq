"use strict";

import {recoveryStorage} from "./session-storage.js";

export const statusChoiceKey = "onboard-hq:pending-status-choice:v1";
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const id = value => Number.isSafeInteger(value) && value > 0;

export function validChoiceLabel(value) {
  return typeof value === "string" && Boolean(value.trim()) && [...value.trim()].length <= 80
    && !/[\p{Cc}\p{Zl}\p{Zp}]/u.test(value);
}

export function readStatusChoice() {
  try {
    const value = JSON.parse(recoveryStorage().getItem(statusChoiceKey));
    const body = value?.body;
    const scoped = body?.scope === "requirement" && id(body.provider_id) && id(body.requirement_id);
    const global = body?.scope === "global" && body.provider_id === null && body.requirement_id === null;
    if (!value || !id(value.providerContextId) || !id(value.requirementContextId)
        || !uuid.test(body?.operation_id) || !validChoiceLabel(body.label) || (!scoped && !global)) return null;
    if (scoped && (body.provider_id !== value.providerContextId || body.requirement_id !== value.requirementContextId)) return null;
    return {...value, body: {operation_id: body.operation_id, label: body.label.trim(), scope: body.scope,
      provider_id: body.provider_id, requirement_id: body.requirement_id}};
  } catch { return null; }
}

export function rememberStatusChoice(attempt) {
  try {
    if (attempt) recoveryStorage().setItem(statusChoiceKey, JSON.stringify(attempt));
    else recoveryStorage().removeItem(statusChoiceKey);
  } catch { /* Retain the immutable request in memory. */ }
}

export function sameStatusChoice(receipt, attempt) {
  return ["operation_id", "label", "scope", "provider_id", "requirement_id"]
    .every(key => receipt[key] === attempt.body[key]) && receipt.reviewer_role === "manager";
}
