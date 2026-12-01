"use strict";

export const commentKey = "onboard-hq:pending-comment:v1";
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function restoreComment(storage) {
  try {
    const value = JSON.parse(storage.getItem(commentKey));
    if (value && [value.providerId, value.requirementId].every(id => Number.isSafeInteger(id) && id > 0)
        && ["manager", "proposer"].includes(value.role) && uuid.test(value.body?.operation_id)
        && typeof value.providerName === "string" && typeof value.requirementName === "string"
        && typeof value.body.comment === "string" && value.body.comment.trim()
        && [...value.body.comment.trim()].length <= 2000) {
      return {...value, body: {operation_id: value.body.operation_id, comment: value.body.comment.trim()}};
    }
  } catch { /* An invalid retained request must never be replayed. */ }
  return null;
}

export function sameComment(event, attempt) {
  return event.operation_id === attempt.body.operation_id && event.provider_id === attempt.providerId
    && event.requirement_id === attempt.requirementId && event.author_role === attempt.role
    && event.comment === attempt.body.comment;
}

export function rememberComment(storage, attempt) {
  try {
    if (attempt) storage.setItem(commentKey, JSON.stringify(attempt));
    else storage.removeItem(commentKey);
  } catch { /* Keep the frozen in-memory request available. */ }
}
