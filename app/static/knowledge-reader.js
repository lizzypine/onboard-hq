"use strict";

import {dateOrUnknown, element, markdownPreview, metadata, officialLink, originalLink, versionLabel} from "./knowledge-ui.js";

export function renderPublishedSource(parent, version) {
  if (version.status !== "published") throw new Error("Published guidance is required.");
  parent.replaceChildren();
  const links = element(parent, "div", "", "knowledge-actions");
  officialLink(links, version.document.original_url);
  originalLink(links, version.id);
  const text = element(parent, "div", "", "knowledge-preview");
  markdownPreview(text, version.text);
  const provenance = element(parent, "details", "", "knowledge-citation");
  element(provenance, "summary", "Provenance and passage locations");
  const body = element(provenance, "div", "", "knowledge-citation-body");
  metadata(body, [
    ["Retained version", versionLabel(version.id, version.stated_revision)],
    ["Publisher", version.document.publisher], ["Retrieved", dateOrUnknown(version.retrieved_at)],
    ["Reviewed", dateOrUnknown(version.reviewed_at)],
    ["Effective from", dateOrUnknown(version.effective_from)],
    ["Effective through", dateOrUnknown(version.effective_to)], ["SHA-256", version.checksum]
  ]);
  element(body, "h3", "Applicability");
  const scopes = element(body, "ul");
  for (const scope of version.scopes) element(scopes, "li", [scope.provider_type, scope.jurisdiction, scope.topic].join(" · "));
  const passages = element(body, "ul");
  for (const chunk of version.chunks) element(passages, "li", [chunk.section,
    chunk.page ? "Page " + chunk.page : null, "Characters " + chunk.char_start + "–" + chunk.char_end
  ].filter(Boolean).join(" · "));
}
