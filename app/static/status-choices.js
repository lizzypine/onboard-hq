"use strict";

import {action, element} from "./knowledge-ui.js";
import {readStatusChoice, rememberStatusChoice, sameStatusChoice, validChoiceLabel} from "./status-choice-recovery.js";
import {demoLimitMessage, isDefiniteDemoDenial} from "./demo-limits.js";

export function setupStatusChoices({api, getProvider, getRole, onChoicesChanged}) {
  const stylesheet = document.createElement("link");
  stylesheet.rel = "stylesheet";
  stylesheet.href = "/static/status-choices.css";
  document.head.append(stylesheet);
  const region = element(document.getElementById("checklist-status").parentNode, "section", "", "status-choice-recovery");
  region.setAttribute("aria-label", "Status choice save");
  const feedback = element(region, "p");
  feedback.id = "status-choice-feedback";
  feedback.setAttribute("role", "status");
  const retainedDetails = element(region, "div");
  const recoveryActions = element(region, "div", "", "actions");
  const retry = action(recoveryActions, "Retry saved status choice", () => send(true));
  const dismiss = action(recoveryActions, "Dismiss retained status choice", () => {
    if (sending || checking) return;
    pending = null;
    rememberStatusChoice(null);
    message = "Retained attempt dismissed. Check the status lists before creating another choice.";
    if (dialog.open) dialog.close();
    sync();
  });
  const dialog = element(document.body, "dialog", "", "knowledge-dialog");
  dialog.id = "status-choice-dialog";
  dialog.setAttribute("aria-labelledby", "status-choice-heading");
  const header = element(dialog, "header", "", "knowledge-dialog-header");
  element(header, "h2", "Make a new status choice").id = "status-choice-heading";
  const close = action(header, "×", () => dialog.close(), "knowledge-close");
  close.setAttribute("aria-label", "Close status choice");
  const form = element(dialog, "form", "", "knowledge-dialog-body");
  const contextLabel = element(form, "p", "", "knowledge-context");
  element(form, "p", "Manager acts as the super user for this prototype. New choices mean in progress and do not mark a requirement finished.");
  const fields = element(form, "fieldset");
  element(fields, "legend", "New choice");
  const label = element(fields, "label", "Status name");
  const input = element(label, "input");
  input.type = "text"; input.required = true;
  input.placeholder = "For example, Waiting for candidate reply";
  input.setAttribute("autocomplete", "off");
  const scopeFields = element(fields, "fieldset");
  element(scopeFields, "legend", "Apply this choice to");
  const scopes = {};
  for (const [value, title] of [["requirement", "This requirement only"], ["global", "All status lists"]]) {
    const wrapper = element(scopeFields, "label", "", "status-choice-scope");
    const radio = element(wrapper, "input");
    radio.type = "radio"; radio.name = "status-choice-scope"; radio.value = value;
    radio.checked = value === "requirement";
    wrapper.append(document.createTextNode(title));
    scopes[value] = radio;
  }
  element(fields, "p", "This requirement only applies to this candidate's selected requirement. All status lists includes current and future candidates and creation previews.");
  const notice = element(form, "p", "", "knowledge-status");
  notice.setAttribute("role", "status");
  const actions = element(form, "div", "", "actions");
  const save = element(actions, "button", "Save choice", "primary");
  save.type = "submit";
  const cancel = action(actions, "Cancel", () => dialog.close());
  const dialogRetry = action(actions, "Retry saved status choice", () => send(true));

  let pending = readStatusChoice(), context = null, sending = false, checking = false, message = "";
  let uncertain = Boolean(pending);

  function allowed(attempt) {
    const provider = getProvider();
    return getRole() === "manager" && (attempt.body.scope === "global"
      || provider?.id === attempt.body.provider_id && !provider.archived_at);
  }

  function sync() {
    fields.disabled = sending || checking || Boolean(pending);
    save.hidden = Boolean(pending);
    save.disabled = sending || checking;
    cancel.disabled = false;
    close.disabled = false;
    const retained = Boolean(pending);
    retry.hidden = dismiss.hidden = !retained || getRole() !== "manager";
    retry.disabled = sending || checking || !pending || !allowed(pending);
    dismiss.disabled = sending || checking;
    dialogRetry.hidden = !retained;
    dialogRetry.disabled = retry.disabled;
    notice.textContent = message;
    feedback.textContent = message || (pending ? "A status choice save needs confirmation. In Manager mode, check the retained choice before creating another." : "");
    retainedDetails.replaceChildren();
    if (pending) {
      element(retainedDetails, "p", "Retained status: " + pending.body.label);
      element(retainedDetails, "p", "Scope: " + (pending.body.scope === "global" ? "All status lists" : "This requirement only"));
      element(retainedDetails, "p", "Candidate: " + (typeof pending.providerContextName === "string" ? pending.providerContextName : "Provider")
        + " (#" + pending.providerContextId + ") · Requirement: "
        + (typeof pending.requirementContextName === "string" ? pending.requirementContextName : "Requirement")
        + " (#" + pending.requirementContextId + ")");
    }
    region.hidden = !feedback.textContent && !retained;
  }

  function openFields(attempt) {
    input.value = attempt?.body.label || "";
    scopes.requirement.checked = !attempt || attempt.body.scope === "requirement";
    scopes.global.checked = Boolean(attempt && attempt.body.scope === "global");
  }

  function activeOrigin(origin) {
    return origin && origin === context && dialog.open && origin.select.isConnected
      && getProvider()?.id === origin.providerId && !getProvider().archived_at && getRole() === "manager";
  }

  async function complete(receipt, attempt, origin = null) {
    if (!sameStatusChoice(receipt, attempt)) {
      message = "The saved choice differs from the retained request. The original request is retained; inspect the lists before dismissing it.";
      sync();
      return;
    }
    attempt.confirmed = true;
    rememberStatusChoice(attempt);
    const options = await onChoicesChanged(receipt);
    if (activeOrigin(origin)) {
      const select = origin.select;
      const applicable = options.find(item => item.requirement_id === origin.requirementId);
      const label = applicable?.status_aliases?.[receipt.label] || receipt.label;
      if (!applicable?.statuses.includes(label)) throw new Error("The saved choice could not be matched to the current status list.");
      select.value = label;
      select.dispatchEvent(new Event("input", {bubbles: true}));
      select.dispatchEvent(new Event("change", {bubbles: true}));
      message = "Status choice saved and selected in your draft. Save the checklist or review decision to apply it.";
    } else message = "Status choice saved. Reopen the status list to use it; saved checklist values were unchanged.";
    pending = null;
    rememberStatusChoice(null);
    if (dialog.open) dialog.close();
    sync();
  }

  async function send(checkFirst = false) {
    if (!pending || sending || checking || !allowed(pending)) return;
    const attempt = pending, origin = context;
    sending = true;
    message = checkFirst ? "Checking saved status choice…" : "Saving status choice…";
    sync();
    let receipt = null;
    try {
      if (checkFirst) {
        try { receipt = await api("/status-choices/" + attempt.body.operation_id); }
        catch (error) { if (error.status !== 404) throw error; }
      }
      if (!receipt) receipt = await api("/status-choices", {
        method: "POST", headers: {"Content-Type": "application/json", "X-Demo-Role": "manager"},
        body: JSON.stringify(attempt.body)
      });
      await complete(receipt, attempt, origin);
    } catch (error) {
      if (attempt.confirmed) message = "Status choice saved, but the lists could not refresh. Retry the saved status choice.";
      else if (!uncertain && isDefiniteDemoDenial(error)) {
        pending = null; rememberStatusChoice(null); message = demoLimitMessage(error);
      } else if (!error.status || error.status >= 500 || error.status === 429 || demoLimitMessage(error)) {
        uncertain = true;
        message = demoLimitMessage(error) ? demoLimitMessage(error) + " The earlier save still needs confirmation."
          : "The status choice could not be confirmed. Retry the retained request to recover the same choice.";
      }
      else { pending = null; rememberStatusChoice(null); message = error.message; }
    } finally { sending = false; sync(); }
  }

  async function reconcile() {
    if (!pending || sending || checking) return;
    const attempt = pending;
    checking = true; sync();
    try {
      const receipt = await api("/status-choices/" + attempt.body.operation_id);
      if (pending !== attempt) return;
      await complete(receipt, attempt);
    } catch (error) {
      message = error.status === 404 ? "No saved choice is visible yet. In Manager mode, retry the retained request or dismiss it."
        : "The saved status choice could not be checked. Retry when data is available.";
    } finally { checking = false; sync(); }
  }

  input.addEventListener("input", () => input.setCustomValidity(validChoiceLabel(input.value) ? "" : "Enter a single-line status name of 1–80 characters."));
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (pending || sending || checking || !activeOrigin(context) || !validChoiceLabel(input.value)) return;
    const scope = scopes.global.checked ? "global" : "requirement";
    uncertain = false;
    pending = {providerContextId: context.providerId, requirementContextId: context.requirementId,
      providerContextName: context.providerName, requirementContextName: context.requirementName,
      body: {operation_id: crypto.randomUUID(), label: input.value.trim(), scope,
        provider_id: scope === "requirement" ? context.providerId : null,
        requirement_id: scope === "requirement" ? context.requirementId : null}};
    rememberStatusChoice(pending);
    send();
  });
  dialog.addEventListener("close", () => {
    if (dialog.open) return;
    const origin = context;
    context = null;
    if (origin?.select.isConnected && getProvider()?.id === origin.providerId) origin.select.focus();
  });
  dialog.addEventListener("keydown", event => {
    if (event.key !== "Tab") return;
    const controls = [...dialog.querySelectorAll("button,input,select,textarea,[tabindex]")]
      .filter(node => !node.matches(":disabled") && node.tabIndex >= 0 && node.getClientRects().length);
    const first = controls[0], last = controls.at(-1);
    if (!first) { event.preventDefault(); return; }
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });
  sync();
  return {
    choose({select, requirementId}) {
      const provider = getProvider();
      if (!provider || provider.archived_at || getRole() !== "manager" || sending || checking) return;
      if (pending) { message = "Check or dismiss the retained status choice before creating another."; sync(); return; }
      const requirement = provider.requirements.find(item => item.id === requirementId);
      if (!requirement || !select.isConnected) return;
      context = {providerId: provider.id, requirementId, select, providerName: provider.name, requirementName: requirement.name};
      contextLabel.textContent = provider.name + " · " + requirement.name;
      openFields();
      message = "";
      input.setCustomValidity("");
      sync();
      dialog.showModal();
      input.focus();
    },
    syncContext() {
      if (context && (getProvider()?.id !== context.providerId || getRole() !== "manager" || getProvider()?.archived_at)) {
        context = null;
        if (dialog.open) dialog.close();
      }
      sync();
      if (pending && !sending && !checking) reconcile();
    }
  };
}
