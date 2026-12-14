"use strict";

const statuses = new Map([
  ["demo_ai_allowance", 429], ["demo_ai_rate", 429], ["demo_ai_busy", 429],
  ["demo_storage_limit", 429], ["demo_capacity", 503],
  ["demo_body_limit", 413], ["demo_input_limit", 422]
]);

function knownComplete(error) {
  return error?.responseComplete === true && statuses.has(error.code)
    && error.status === statuses.get(error.code) && typeof error.message === "string"
    && Boolean(error.message.trim()) && error.message.length <= 500;
}

export function demoLimitMessage(error) {
  if (!knownComplete(error)) return null;
  const seconds = error.retryAfterSeconds;
  const timed = ["demo_ai_rate", "demo_ai_busy"].includes(error.code)
    && Number.isInteger(seconds) && seconds >= 1 && seconds <= 120;
  return error.message + (timed ? " Retry after " + seconds + " seconds." : "");
}

export function isDefiniteDemoDenial(error) {
  // The controller's awaited HTTP request correlates the fully received response
  // with its captured attempt. A GET cannot confirm rejection of a prior write.
  return knownComplete(error) && error.requestMethod === "POST";
}
