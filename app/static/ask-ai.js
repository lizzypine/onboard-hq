"use strict";
import {demoLimitMessage} from "./demo-limits.js";

import {recoveryStorage} from "./session-storage.js";

import {renderAnswer} from "./ask-ai-answer.js?v=4";
import {askStream} from "./ask-stream.js";
import {setupAskHelp} from "./ask-help.js";
import {setupAskWaiting} from "./ask-waiting.js";
import {byId} from "./knowledge-ui.js";

export function setupAskAI({api, getProvider, getRole}) {
  const trigger = byId("open-ask");
  const dialog = byId("ask-dialog");
  const question = byId("ask-question");
  const form = byId("ask-form");
  const status = byId("ask-status");
  const answer = byId("ask-answer");
  const send = byId("ask-submit");
  const hideHelp = setupAskHelp();
  const waiting = setupAskWaiting({region: answer, status});
  // Older clients retained only UUIDs here. They no longer have a recovery endpoint.
  try { recoveryStorage().removeItem("onboard-hq:pending-questions:v1"); } catch { /* Storage may be unavailable. */ }

  let selection = null;
  let view = null;
  let busy = false;
  const current = context => Boolean(context && dialog.open && context === view && getProvider()?.id === context.provider.id);

  function syncControls() {
    trigger.disabled = busy || !selection;
    send.disabled = Boolean(view?.sending) || !question.value.trim();
  }

  function clearQuestion(context = view) {
    context?.controller?.abort();
    waiting.stop();
    question.value = "";
    answer.replaceChildren();
    status.textContent = "";
    syncControls();
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const context = view;
    const wording = question.value.trim();
    if (!current(context) || !wording || context.sending) return;
    const body = {
      request_id: crypto.randomUUID(), provider_id: context.provider.id,
      requirement_id: null, question: wording, mode: "unified"
    };
    context.sending = true;
    context.controller = new AbortController();
    answer.replaceChildren();
    status.textContent = "";
    waiting.start(body);
    syncControls();
    try {
      const result = await askStream(body, {
        signal: context.controller.signal,
        onSection(result) {
          if (!current(context)) return;
          waiting.showingAnswer();
          renderAnswer(answer, result, {api, getRole, pending: true});
        }
      });
      if (!current(context)) return;
      waiting.stop();
      if (result.provider_id !== body.provider_id || result.request_id !== body.request_id) {
        status.textContent = "The response could not be matched to this question. Please ask again.";
        return;
      }
      status.textContent = "";
      renderAnswer(answer, result, {api, getRole});
    } catch (error) {
      if (!current(context)) return;
      waiting.stop();
      answer.replaceChildren();
      status.textContent = demoLimitMessage(error) || (error.status && error.status < 500 ? error.message
        : "Service unavailable. This answer could not be completed. Please ask again.");
    } finally {
      context.sending = false;
      if (current(context)) syncControls();
    }
  });

  function open() {
    const provider = getProvider();
    if (!provider || busy || dialog.open) return;
    // A native close event may still be queued when a dialog is reopened.
    view = {provider, invoker: trigger, sending: false};
    clearQuestion();
    byId("ask-scope").textContent = [provider.name, provider.provider_type, "Hawaii"].filter(Boolean).join(" · ");
    hideHelp();
    dialog.showModal();
    dialog.scrollTop = 0;
    question.focus();
  }

  function close() {
    const context = view;
    view = null;
    clearQuestion(context);
    dialog.close();
    if (context && getProvider()?.id === context.provider.id) trigger.focus();
  }

  trigger.addEventListener("click", open);
  dialog.querySelector(".knowledge-close").addEventListener("click", close);
  dialog.addEventListener("cancel", event => { event.preventDefault(); close(); });
  dialog.addEventListener("close", () => {
    if (dialog.open) return;
    const context = view;
    view = null;
    clearQuestion(context);
  });
  question.addEventListener("input", syncControls);
  question.addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey
        || event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    if (!event.repeat && !send.disabled) form.requestSubmit(send);
  });
  for (const example of dialog.querySelectorAll(".knowledge-examples button")) {
    example.addEventListener("click", () => { question.value = example.textContent; syncControls(); question.focus(); });
  }

  return {
    syncProvider(provider) {
      if (selection?.id === provider?.id) return;
      const context = view;
      view = null;
      if (dialog.open) dialog.close();
      selection = provider;
      clearQuestion(context);
    },
    setBusy(value) { busy = value; syncControls(); },
    open
  };
}
