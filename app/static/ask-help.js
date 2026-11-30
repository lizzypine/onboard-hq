"use strict";

import {byId} from "./knowledge-ui.js";

export function setupAskHelp() {
  const host = byId("ask-launcher");
  const button = byId("ask-help-button");
  const help = byId("ask-help");
  let pinned = false;

  function show() {
    help.hidden = false;
    button.setAttribute("aria-expanded", "true");
  }

  function hide() {
    pinned = false;
    help.hidden = true;
    button.setAttribute("aria-expanded", "false");
  }

  button.addEventListener("pointerenter", show);
  button.addEventListener("focus", show);
  button.addEventListener("click", () => {
    if (pinned) hide();
    else { pinned = true; show(); }
  });
  host.addEventListener("pointerleave", () => {
    if (!pinned && !host.contains(document.activeElement)) hide();
  });
  host.addEventListener("focusout", event => {
    if (!pinned && !host.contains(event.relatedTarget) && !host.matches(":hover")) hide();
  });
  host.addEventListener("keydown", event => {
    if (event.key !== "Escape" || help.hidden) return;
    event.preventDefault();
    button.focus();
    hide();
  });
  byId("dismiss-ask-help").addEventListener("click", () => { button.focus(); hide(); });
  document.addEventListener("pointerdown", event => {
    if (!host.contains(event.target)) hide();
  });
  return hide;
}
