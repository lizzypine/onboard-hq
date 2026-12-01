"use strict";

import {action, dateOrUnknown, element, metadata, officialLink, originalLink, versionLabel, versionPath} from "./knowledge-ui.js";

export const outcomes = {
  supported: "Supported answer",
  more_information_needed: "More information needed",
  conflicting_guidance: "Conflicting guidance",
  cannot_answer: "Cannot answer from the available information",
  service_unavailable: "Service unavailable"
};

const hawaiiTimestamp = new Intl.DateTimeFormat("en-US", {
  timeZone: "Pacific/Honolulu", dateStyle: "medium", timeStyle: "short"
});

function timestamp(value) {
  if (!value) return "Unknown";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? "Unknown" : hawaiiTimestamp.format(date) + " Hawaii";
}

function renderProgressCitation(parent, citation, number) {
  const detail = element(parent, "details", "", "knowledge-citation knowledge-progress-citation");
  element(detail, "summary", "[" + number + "] " + citation.label);
  const body = element(detail, "div", "", "knowledge-citation-body");
  element(body, "p", "Saved onboarding record", "knowledge-badge");
  element(body, "blockquote", citation.quote);
  const rows = [
    ["Evidence ID", citation.evidence_id],
    ["Record kind", citation.kind],
    ["Characters", citation.start + "–" + citation.end],
    ["Recorded", timestamp(citation.created_at)]
  ];
  for (const [label, key] of [
    ["Requirement ID", "requirement_id"], ["Update ID", "update_id"],
    ["Suggestion ID", "suggestion_id"], ["Review ID", "review_id"],
    ["Edit ID", "edit_id"], ["Review state", "review_state"]
  ]) {
    if (citation[key] !== null && citation[key] !== undefined) rows.push([label, citation[key]]);
  }
  metadata(body, rows);
}

function retainedSource(parent, citation, {api, getRole}) {
  const view = element(parent, "div", "", "knowledge-retained");
  view.setAttribute("role", "region");
  view.setAttribute("aria-label", "Retained source");
  view.hidden = true;
  let loaded = false;
  const open = action(parent, "View retained source", async () => {
    view.hidden = !view.hidden;
    open.setAttribute("aria-expanded", String(!view.hidden));
    if (view.hidden || loaded) return;
    open.disabled = true;
    view.textContent = "Loading retained source…";
    try {
      const version = await api(versionPath(citation.version_id), {headers: {"X-Demo-Role": getRole()}});
      view.replaceChildren();
      element(view, "h4", "Retained source");
      element(view, "p", [version.document.title, versionLabel(version.id, version.stated_revision), version.status].join(" · "));
      const links = element(view, "div", "", "knowledge-actions");
      originalLink(links, version.id);
      officialLink(links, version.document.original_url);
      element(view, "pre", version.text);
      loaded = true;
    } catch {
      view.textContent = "The retained version could not load. Close and reopen this source view to check again.";
    } finally { open.disabled = false; }
  });
  open.setAttribute("aria-expanded", "false");
  open.after(view);
}

function renderCitation(parent, citation, number, options) {
  const detail = element(parent, "details", "", "knowledge-citation");
  element(detail, "summary", "[" + number + "] " + citation.source_title);
  const body = element(detail, "div", "", "knowledge-citation-body");
  element(body, "p", citation.source_kind === "official" ? "Official guidance" : "Internal procedure", "knowledge-badge");
  element(body, "blockquote", citation.quote);
  const rows = [
    ["Authority", citation.publisher],
    ["Retained version", versionLabel(citation.version_id, citation.stated_revision)],
    ["Section", citation.section],
    ["Page", citation.page],
    ["Characters", citation.char_start + "–" + citation.char_end],
    ["Reviewed", dateOrUnknown(citation.reviewed_at)],
    ["Effective from", dateOrUnknown(citation.effective_from)],
    ["Effective through", dateOrUnknown(citation.effective_to)]
  ];
  metadata(body, rows);
  const links = element(body, "div", "", "knowledge-actions");
  officialLink(links, citation.original_url);
  retainedSource(body, citation, options);
}

export function renderAnswer(parent, answer, options, historical = false) {
  parent.replaceChildren();
  const generated = (answer.generation_model || answer.evidence_scope) && answer.outcome !== "service_unavailable";
  if (historical || generated) {
    const labels = element(parent, "div", "", "ask-answer-labels");
    if (generated) element(labels, "p", "AI-generated answer", "knowledge-badge");
    if (historical) element(labels, "p", "Historical answer", "knowledge-badge");
  }
  if (answer.progress_outdated) {
    const warning = element(parent, "div", "", "knowledge-warning");
    element(warning, "strong", "Earlier onboarding snapshot");
    element(warning, "p", "Saved progress or the monitoring date has changed since this answer. Ask a new question for current onboarding progress.");
  }
  if (answer.outdated) {
    const warning = element(parent, "div", "", "knowledge-warning");
    element(warning, "strong", "Outdated guidance");
    element(warning, "p", answer.historical_source_warning);
  }
  if (answer.guidance_unavailable) {
    const warning = element(parent, "div", "", "knowledge-warning");
    element(warning, "strong", "Licensing guidance unavailable");
    element(warning, "p", "Licensing guidance could not be included in this answer. Saved onboarding progress is shown; this does not establish which licensing requirements apply.");
  }
  if (answer.history_truncated) {
    const warning = element(parent, "div", "", "knowledge-warning");
    element(warning, "strong", "Limited saved history");
    element(warning, "p", "The full checklist was captured, but only a bounded selection of saved history was supplied. Older or omitted events may provide more context.");
  }
  element(parent, "h3", outcomes[answer.outcome], "answer-outcome " + answer.outcome);
  element(parent, "p", answer.question, "knowledge-answer-question");
  if (answer.progress_captured_at) {
    const label = ["onboarding", "mixed"].includes(answer.evidence_scope) ? "Onboarding snapshot captured " : "Question captured ";
    element(parent, "p", label + timestamp(answer.progress_captured_at), "knowledge-muted");
  } else if (answer.created_at) {
    element(parent, "p", "Question saved " + timestamp(answer.created_at), "knowledge-muted");
  }
  if (answer.requirement_name) element(parent, "p", answer.requirement_name, "knowledge-muted");
  for (const value of [answer.explanation, answer.conflict_explanation, answer.failure_message]) {
    if (value) element(parent, "p", value);
  }
  if (answer.missing_facts) {
    element(parent, "h4", "Information needed");
    element(parent, "p", answer.missing_facts);
  }
  let number = 0;
  for (const claim of answer.claims) {
    element(parent, "p", claim.text);
    for (const citation of claim.citations || []) renderCitation(parent, citation, ++number, options);
    for (const citation of claim.progress_citations || []) renderProgressCitation(parent, citation, ++number);
  }
}
