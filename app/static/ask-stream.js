"use strict";

import {captureSessionValidator, sessionRequest} from "./session.js";

const maxFrameCharacters = 2_000_000;
const maxEvents = 256;
const outcomes = new Set(["supported", "more_information_needed", "conflicting_guidance", "cannot_answer", "service_unavailable"]);

function failure() {
  return new Error("This answer could not be completed. Please ask again.");
}

const text = value => typeof value === "string" && Boolean(value.trim());
const id = value => Number.isSafeInteger(value) && value > 0;
const offset = value => Number.isSafeInteger(value) && value >= 0;

function policyCitation(citation) {
  return citation && id(citation.chunk_id) && id(citation.version_id) && text(citation.quote)
    && offset(citation.char_start) && offset(citation.char_end) && citation.char_end > citation.char_start;
}

function progressCitation(citation) {
  return citation && id(citation.evidence_id) && text(citation.quote)
    && ["provider", "requirement", "update", "review", "edit"].includes(citation.kind)
    && offset(citation.start) && offset(citation.end) && citation.end > citation.start;
}

function citedClaim(claim) {
  return claim && text(claim.text) && Array.isArray(claim.citations) && Array.isArray(claim.progress_citations)
    && claim.citations.length + claim.progress_citations.length > 0
    && claim.citations.every(policyCitation) && claim.progress_citations.every(progressCitation);
}

function validAnswer(answer, body, pending = false) {
  if (!answer || answer.request_id !== body.request_id || answer.provider_id !== body.provider_id
      || answer.question !== body.question || !outcomes.has(answer.outcome) || !Array.isArray(answer.claims)
      || answer.claims.length > 240 || !answer.claims.every(citedClaim)) return false;
  if (pending ? answer.completed_at !== null : !text(answer.completed_at)) return false;
  if (answer.outcome === "service_unavailable") {
    return !pending && answer.state === "failed" && !answer.claims.length && text(answer.failure_message);
  }
  if (answer.state !== "completed") return false;
  if (answer.outcome === "supported" && !answer.claims.length) return false;
  if (answer.outcome === "cannot_answer" && answer.claims.length) return false;
  if (answer.outcome === "more_information_needed" && !text(answer.missing_facts)) return false;
  if (answer.outcome === "conflicting_guidance" && !text(answer.conflict_explanation)) return false;
  return true;
}

async function receive(response, body, onSection, checkSession) {
  if (!response.body) throw failure();
  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8", {fatal: true});
  let buffered = "", terminal = null, count = 0;

  async function frame(line) {
    if (!line.trim()) return;
    if (line.length > maxFrameCharacters || ++count > maxEvents || terminal) throw failure();
    const event = JSON.parse(line);
    if (event.request_id !== body.request_id || event.provider_id !== body.provider_id) throw failure();
    if (!["section", "complete"].includes(event.type) || !validAnswer(event.answer, body, event.type === "section")) throw failure();
    await checkSession();
    if (event.type === "section") {
      onSection(event.answer);
    } else {
      terminal = event.answer;
    }
  }

  try {
    while (true) {
      const {done, value} = await reader.read();
      buffered += decoder.decode(value, {stream: !done});
      let newline;
      while ((newline = buffered.indexOf("\n")) !== -1) {
        await frame(buffered.slice(0, newline));
        buffered = buffered.slice(newline + 1);
      }
      if (buffered.length > maxFrameCharacters) throw failure();
      if (done) break;
    }
    if (buffered.trim() || !terminal) throw failure();
    await checkSession();
    return terminal;
  } finally {
    try { await reader.cancel(); } catch { /* The connection may already have failed. */ }
    reader.releaseLock();
  }
}

export async function askStream(body, {signal, onSection}) {
  const checkSession = captureSessionValidator();
  const response = await sessionRequest("/qa/ask", {
    method: "POST", signal,
    headers: {"Content-Type": "application/json", Accept: "application/x-ndjson"},
    body: JSON.stringify(body)
  });
  if (!response.ok) {
    const data = await response.json();
    const error = new Error(typeof data.detail === "string" ? data.detail : failure().message);
    error.status = response.status;
    error.code = data.code;
    error.responseComplete = response.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() === "application/json"
      && typeof data.detail === "string";
    error.requestMethod = "POST";
    error.retryAfterSeconds = Number(response.headers.get("Retry-After"));
    throw error;
  }
  if (response.headers.get("Content-Type")?.includes("application/x-ndjson")) {
    return receive(response, body, onSection, checkSession);
  }
  const answer = await response.json();
  if (!validAnswer(answer, body)) throw failure();
  await checkSession();
  return answer;
}
