"use strict";

import {statusSelect, updateStatusChoices} from "./statuses.js?v=2";
import {addDateHelp} from "./date-help.js?v=5";

function text(parent, tag, value, className = "") {
  const node = document.createElement(tag);
  node.textContent = value;
  node.className = className;
  parent.append(node);
  return node;
}

export function createChecklistEditor({requirement, choices, draft, onChange, onSave, onCancel, onNewStatusChoice}) {
  const element = document.createElement("fieldset");
  element.className = "checklist-fields";
  text(element, "legend", "Edit " + requirement.name);
  const grid = text(element, "div", "", "checklist-edit-grid");
  const inputs = {};
  let state = {busy: false, pending: false, archived: false, blocked: false};

  for (const [field, label] of [["status", "Status"], ["scheduled_date", "Expected completion date"], ["deadline", "Deadline"]]) {
    const wrapper = text(grid, "div", "", "checklist-field");
    const heading = text(wrapper, "div", "", "checklist-field-heading" + (field === "scheduled_date" ? " date-field-heading" : ""));
    const caption = text(heading, "label", label);
    const input = field === "status" ? statusSelect({label: "Checklist status", choices, value: draft[field],
      onCreate: onNewStatusChoice ? select => onNewStatusChoice({select, requirementId: requirement.id}) : undefined}) : document.createElement("input");
    input.id = field === "scheduled_date" ? "checklist-scheduled-date" : "checklist-" + field + "-input";
    caption.htmlFor = input.id;
    if (field === "scheduled_date") addDateHelp(heading);
    if (field === "status") input.dataset.requirementId = requirement.id;
    else { input.type = "date"; input.value = draft[field] || ""; }
    wrapper.append(input);
    const previous = text(wrapper, "span", "", "manual-change-label");
    previous.id = input.id + "-previous";
    const error = text(wrapper, "span", "", "checklist-field-error");
    error.id = input.id + "-error";
    input.setAttribute("aria-describedby", previous.id + " " + error.id);
    inputs[field] = {input, wrapper, previous, error};
    for (const event of ["input", "change", "keyup", "blur"]) input.addEventListener(event, event => {
      draft[field] = input.value || null;
      sync();
      if (event.type === "input" || event.type === "change") onChange();
    });
  }

  const commentBlock = text(element, "div", "", "checklist-comment-block");
  const commentLabel = text(commentBlock, "label", "Add a comment (optional)", "checklist-comment");
  const comment = document.createElement("textarea");
  comment.id = "checklist-comment";
  comment.rows = 3;
  comment.placeholder = "Add context about this update…";
  comment.value = draft.comment || "";
  commentLabel.htmlFor = comment.id;
  commentBlock.append(comment);
  const help = text(commentBlock, "p", "Your comment will be included in the update history.", "checklist-comment-help");
  help.id = "checklist-comment-help";
  const commentError = text(commentBlock, "p", "", "checklist-field-error");
  commentError.id = "checklist-comment-error";
  comment.setAttribute("aria-describedby", help.id + " " + commentError.id);
  comment.addEventListener("input", () => { draft.comment = comment.value.trim() || null; sync(); onChange(); });

  const actions = text(element, "div", "", "checklist-actions");
  const unsaved = text(actions, "span", "", "checklist-unsaved");
  unsaved.setAttribute("role", "status");
  unsaved.setAttribute("aria-live", "polite");
  const buttons = text(actions, "div", "", "checklist-buttons");
  const cancel = text(buttons, "button", "Cancel", "checklist-cancel");
  cancel.type = "button";
  cancel.addEventListener("click", onCancel);
  const save = text(buttons, "button", "Save changes", "primary");
  save.type = "button";
  save.addEventListener("click", () => {
    sync();
    if (save.disabled) return;
    for (const [field, {input}] of Object.entries(inputs)) draft[field] = input.value || null;
    draft.comment = comment.value.trim() || null;
    onSave();
  });

  function isDirty() {
    return Object.entries(inputs).some(([field, {input}]) => input.validity.badInput
      || (input.value || null) !== (requirement[field] || null)) || Boolean(comment.value.trim());
  }

  function sync(nextState = state) {
    state = nextState;
    element.disabled = state.busy;
    grid.hidden = state.archived || state.blocked;
    let changed = false, valid = true;
    for (const [field, {input, wrapper, previous, error}] of Object.entries(inputs)) {
      input.disabled = state.pending || state.archived || state.blocked;
      const edited = input.validity.badInput || (input.value || null) !== (requirement[field] || null);
      const fieldValid = input.checkValidity();
      changed ||= edited;
      valid &&= fieldValid;
      wrapper.classList.toggle("manual-change", edited);
      previous.textContent = edited ? "Previously: " + (requirement[field] || "Not set") : "";
      previous.hidden = !edited;
      error.textContent = fieldValid ? "" : field === "status" ? "Choose a valid status." : "Enter a complete valid date.";
      error.hidden = fieldValid;
      input.setAttribute("aria-invalid", String(!fieldValid));
    }
    const count = [...comment.value.trim()].length;
    comment.setCustomValidity(count > 2000 ? "Use 2,000 characters or fewer." : "");
    comment.disabled = state.pending;
    comment.readOnly = state.archived || state.blocked;
    commentError.textContent = comment.validationMessage;
    commentError.hidden = count <= 2000;
    comment.setAttribute("aria-invalid", String(count > 2000));
    cancel.disabled = state.pending;
    save.textContent = !changed && count ? "Save comment" : "Save changes";
    save.disabled = state.busy || state.pending || state.archived || state.blocked || !valid || count > 2000 || (!changed && !count);
    unsaved.textContent = isDirty() ? "Unsaved changes" : "";
    unsaved.hidden = !isDirty() || state.pending;
  }

  return {element, sync, isDirty, focus: () => inputs.status.input.focus(),
    setChoices: (choices, aliases = {}) => updateStatusChoices(inputs.status.input, choices, aliases)};
}
