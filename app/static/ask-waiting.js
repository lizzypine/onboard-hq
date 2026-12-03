"use strict";

const longerWaitSeconds = 8;

export function setupAskWaiting({region, status}) {
  const spinner = status.parentElement.querySelector(".ask-spinner");
  const elapsed = status.parentElement.querySelector(".ask-elapsed");
  let active = null;
  let timer = null;
  let hasAnswer = false;

  function stop() {
    if (!active) return;
    clearInterval(timer);
    timer = null;
    active = null;
    spinner.hidden = true;
    elapsed.hidden = true;
    elapsed.textContent = "";
    status.textContent = "";
    region.setAttribute("aria-busy", "false");
  }

  function start(context) {
    stop();
    active = context;
    hasAnswer = false;
    const started = performance.now();
    region.setAttribute("aria-busy", "true");
    spinner.hidden = false;
    status.textContent = "Preparing an AI-generated answer…";
    timer = setInterval(() => {
      if (active !== context) return;
      const seconds = Math.floor((performance.now() - started) / 1000);
      if (!seconds) return;
      elapsed.hidden = false;
      elapsed.textContent = seconds + (seconds === 1 ? " second elapsed" : " seconds elapsed");
      if (!hasAnswer && seconds >= longerWaitSeconds && status.textContent !== "Still working on your answer…") {
        status.textContent = "Still working on your answer…";
      }
    }, 1000);
  }

  return {start, stop, showingAnswer() {
    if (!active) return;
    hasAnswer = true;
    status.textContent = "Completing your answer…";
  }};
}
