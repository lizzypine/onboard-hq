"use strict";

import {statusSelect} from "./statuses.js?v=2";
import {addDateHelp} from "./date-help.js?v=5";
import {addMobileCellLabel} from "./checklist-labels.js?v=1";

function text(parent, tag, value, className = "") {
  const element = document.createElement(tag);
  element.textContent = value;
  element.className = className;
  parent.append(element);
  return element;
}

function editableCell(row, name, type, saved, initial, proposed, field, choices = [], onCreate) {
  const cell = text(row, "td", "");
  cell.setAttribute("role", "cell");
  addMobileCellLabel(cell, field === "status" ? "Status" : "Expected completion date", {dateHelp: field === "date"});
  cell.dataset.reviewField = field;
  const savedLabel = saved === null ? "Not available" : saved || "Not set";
  text(cell, "span", "Saved: " + savedLabel, "review-saved");
  const input = type === "text" ? statusSelect({label: name, choices: [...choices, ...(saved === null ? [] : [saved]), proposed], value: initial,
    preserved: [...(saved === null ? [] : [saved]), proposed], onCreate}) : document.createElement("input");
  if (type !== "text") input.type = type;
  input.setAttribute("aria-label", name);
  input.value = initial;
  input.required = type === "text";
  cell.append(input);
  const marker = text(cell, "span", "", "review-change-label");
  text(cell, "span", proposed ? "Originally proposed: " + proposed : "No date proposed", "review-original");
  return {cell, input, marker, saved, proposed};
}

function compare(field, isDate = false) {
  const value = field.input.value;
  const invalidDate = isDate && !field.input.checkValidity();
  field.cell.classList.toggle("review-invalid", invalidDate);
  if (isDate) field.input.setAttribute("aria-invalid", String(invalidDate));
  if (invalidDate) {
    field.cell.classList.remove("review-change");
    field.marker.textContent = field.input.validity.valueMissing
      ? "A date is required for this inferred suggestion." : "Enter a complete valid date.";
    return;
  }
  const changed = value !== field.saved;
  field.cell.classList.toggle("review-change", changed);
  if (isDate && !value && field.saved) {
    field.marker.textContent = "Date will be cleared";
  } else if (isDate && !value && field.proposed) {
    field.marker.textContent = "Proposed date removed";
  } else if (!changed) {
    field.marker.textContent = "Unchanged";
  } else {
    field.marker.textContent = value === field.proposed ? "Proposed change" : "Your correction";
  }
}

export function renderReviewControls(card, suggestion, current, {busy, onDecide, onNewStatusChoice, statusChoices, commentDraft = ""}) {
  const fields = text(card, "fieldset", "", "review-fields");
  fields.disabled = busy;
  text(fields, "legend", "Manager decision");
  const scroll = text(fields, "div", "", "table-scroll");
  scroll.tabIndex = 0;
  scroll.setAttribute("role", "region");
  scroll.setAttribute("aria-label", "Scrollable manager decision");
  const table = text(scroll, "table", "", "review-table");
  table.setAttribute("role", "table");
  table.setAttribute("aria-label", "Review " + suggestion.requirement);
  const head = text(table, "thead", "");
  head.setAttribute("role", "rowgroup");
  const header = text(head, "tr", "");
  header.setAttribute("role", "row");
  for (const label of ["Requirement", "Status", "Expected completion date", "Deadline"]) {
    const heading = text(header, "th", label);
    heading.setAttribute("role", "columnheader");
    heading.scope = "col";
    if (label === "Expected completion date") addDateHelp(heading);
  }
  const body = text(table, "tbody", "");
  body.setAttribute("role", "rowgroup");
  const row = text(body, "tr", "");
  row.setAttribute("role", "row");
  text(row, "td", suggestion.requirement).setAttribute("role", "cell");
  const status = editableCell(row, "Reviewed status", "text", current?.status ?? null,
    suggestion.proposed_status, suggestion.proposed_status, "status", statusChoices,
    onNewStatusChoice ? select => onNewStatusChoice({select, requirementId: suggestion.requirement_id}) : undefined);
  status.input.dataset.requirementId = suggestion.requirement_id;
  const initialDate = suggestion.proposed_date || current?.scheduled_date || "";
  const date = editableCell(row, "Reviewed date", "date", current ? current.scheduled_date || "" : null,
    initialDate, suggestion.proposed_date || "", "date");
  date.input.required = suggestion.date_requires_confirmation;
  const deadline = text(row, "td", "");
  deadline.setAttribute("role", "cell");
  addMobileCellLabel(deadline, "Deadline");
  text(deadline, "span", current ? current.deadline || "Not set" : "Not available", "review-deadline-value");

  let confirmation = null;
  if (suggestion.date_requires_confirmation) {
    const label = text(fields, "label", "", "confirmation");
    confirmation = document.createElement("input");
    confirmation.type = "checkbox";
    label.append(confirmation, document.createTextNode("Confirm inferred date"));
  }
  const stale = !current || current.version !== suggestion.requirement_version;
  if (stale) text(fields, "p", "The checklist changed after this proposal. Reanalyze before approving; you can still reject it.");
  const commentLabel = text(fields, "label", "Comment (optional)", "review-comment");
  const comment = document.createElement("textarea");
  comment.rows = 3;
  comment.placeholder = "Sent out to candidate";
  comment.value = commentDraft;
  commentLabel.append(comment);
  const actions = text(fields, "div", "", "actions");
  const approve = text(actions, "button", "Approve", "review-approve");
  const correct = text(actions, "button", "Approve with corrections", "review-correct");
  const reject = text(actions, "button", "Reject", "review-reject");
  [approve, correct, reject].forEach(button => { button.type = "button"; });

  function dateAction() {
    if (date.input.value === initialDate) return "preserve";
    return date.input.value ? "set" : "clear";
  }
  function sync() {
    compare(status);
    compare(date, true);
    const edited = status.input.value !== suggestion.proposed_status || dateAction() !== "preserve";
    const confirmed = !confirmation || (confirmation.checked && date.input.value);
    const invalidComment = [...comment.value.trim()].length > 2000;
    comment.setCustomValidity(invalidComment ? "Use 2,000 characters or fewer." : "");
    const invalid = stale || !status.input.value.trim() || !date.input.checkValidity() || !confirmed || invalidComment;
    approve.disabled = Boolean(invalid || edited);
    correct.disabled = Boolean(invalid || !edited);
    reject.disabled = invalidComment;
  }
  comment.addEventListener("input", sync);
  function withComment(body) {
    const value = comment.value.trim();
    return value ? {...body, comment: value} : body;
  }
  status.input.addEventListener("input", sync);
  status.input.addEventListener("change", sync);
  date.input.addEventListener("input", () => {
    if (confirmation) confirmation.checked = false;
    sync();
  });
  if (confirmation) confirmation.addEventListener("change", sync);
  approve.addEventListener("click", () => onDecide(suggestion, withComment({action: "approve", date_confirmed: Boolean(confirmation?.checked)})));
  correct.addEventListener("click", () => {
    const body = {action: "correct", date_confirmed: Boolean(confirmation?.checked)};
    if (status.input.value !== suggestion.proposed_status) body.corrected_status = status.input.value;
    const action = dateAction();
    if (action !== "preserve") body.date_action = action;
    if (action === "set") body.corrected_date = date.input.value;
    onDecide(suggestion, withComment(body));
  });
  reject.addEventListener("click", () => onDecide(suggestion, withComment({action: "reject"})));
  sync();
}
