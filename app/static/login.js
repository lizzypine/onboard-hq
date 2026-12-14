"use strict";

const form = document.getElementById("login-form");
const status = document.getElementById("login-status");
const submit = document.getElementById("login-submit");
let expected = null;
let submitting = false, challengeToken = "", widget = null, epoch = 0, script = null, scriptFailed = false;
let selectedUsername = null;
let loadTimer = null;
const challenge = document.getElementById("demo-challenge");
const challengeStatus = document.getElementById("challenge-status");
const challengeRetry = document.getElementById("challenge-retry");
const widgetHost = document.getElementById("challenge-widget");
const siteKey = challenge.dataset.siteKey;
const needsChallenge = () => form.elements.username.value === "demo" && Boolean(siteKey);

function syncSubmit() {
  submit.disabled = !expected || submitting || (needsChallenge() && !challengeToken);
  challengeRetry.disabled = submitting;
}

function clearChallenge() {
  challengeToken = "";
  epoch += 1;
  if (widget !== null) {
    try { window.turnstile?.remove(widget); } catch { /* A fresh render is available through explicit retry. */ }
  }
  widget = null;
  widgetHost.replaceChildren();
  syncSubmit();
}

function challengeFailed(message) {
  challengeToken = "";
  challengeStatus.textContent = message;
  challengeRetry.hidden = false;
  syncSubmit();
}

function renderChallenge() {
  if (!needsChallenge() || widget !== null) return;
  const lifetime = epoch;
  const current = () => lifetime === epoch && needsChallenge();
  try {
    widget = window.turnstile.render(widgetHost, {
      sitekey: siteKey, action: "demo_login", "response-field": false,
      size: widgetHost.clientWidth < 300 ? "compact" : "flexible",
      "refresh-expired": "manual", retry: "never",
      callback(value) {
        if (!current()) return;
        if (typeof value !== "string" || !value || value.length > 2048) {
          challengeFailed("Verification failed. Retry verification to continue."); return;
        }
        challengeToken = value;
        challengeStatus.textContent = "Verification complete.";
        challengeRetry.hidden = true;
        syncSubmit();
      },
      "expired-callback"() { if (current()) challengeFailed("Verification expired. Retry verification to continue."); },
      "error-callback"() { if (current()) challengeFailed("Verification is unavailable. Retry verification to continue."); }
    });
  } catch { challengeFailed("Verification is unavailable. Retry verification to continue."); }
}

window.onDemoChallengeLoaded = () => {
  clearTimeout(loadTimer);
  scriptFailed = false;
  renderChallenge();
};

function loadChallenge() {
  if (window.turnstile) { renderChallenge(); return; }
  if (scriptFailed) { challengeFailed("Verification is unavailable. Retry verification to continue."); return; }
  if (script?.isConnected) return;
  script = document.createElement("script");
  const loading = script;
  script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=onDemoChallengeLoaded";
  script.async = true;
  function unavailable() {
    if (script !== loading || window.turnstile) return;
    clearTimeout(loadTimer);
    scriptFailed = true;
    if (needsChallenge()) challengeFailed("Verification is unavailable. Retry verification to continue.");
  }
  script.addEventListener("error", unavailable);
  clearTimeout(loadTimer);
  loadTimer = setTimeout(unavailable, 10000);
  document.head.append(script);
}

function updateChallenge() {
  if (selectedUsername === form.elements.username.value) { syncSubmit(); return; }
  selectedUsername = form.elements.username.value;
  clearChallenge();
  challenge.hidden = !needsChallenge();
  if (needsChallenge()) {
    challengeStatus.textContent = "Checking verification…";
    challengeRetry.hidden = true;
    loadChallenge();
  }
}
form.elements.username.addEventListener("input", updateChallenge);
form.elements.username.addEventListener("change", updateChallenge);
challengeRetry.addEventListener("click", () => {
  if (submitting || !needsChallenge()) return;
  clearChallenge();
  challengeStatus.textContent = "Checking verification…";
  challengeRetry.hidden = true;
  if (scriptFailed) { script?.remove(); script = null; scriptFailed = false; }
  loadChallenge();
});

const password = form.elements.password;
const toggle = document.getElementById("toggle-password");
toggle.addEventListener("click", () => {
  const visible = password.type === "password";
  password.type = visible ? "text" : "password";
  toggle.setAttribute("aria-label", visible ? "Hide password" : "Show password");
  toggle.setAttribute("aria-pressed", String(visible));
});

async function bootstrap() {
  try {
    const response = await fetch("/auth/session", {cache: "no-store"});
    if (response.status === 401) expected = "anonymous";
    else if (response.ok) {
      const info = await response.json();
      expected = info.context_id;
      if (info.kind === "permanent") document.getElementById("login-context").textContent = "Logging in again will replace this browser's current session. Your saved data will remain.";
      document.getElementById("login-context").hidden = false;
    } else throw new Error("Session unavailable");
    status.textContent = "";
    if (needsChallenge() && challenge.hidden) updateChallenge();
    syncSubmit();
  } catch {
    status.textContent = "The session could not be checked. Reload to try again.";
  }
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (!expected || submit.disabled) return;
  if (needsChallenge() && !challengeToken) { updateChallenge(); return; }
  submitting = true;
  const token = challengeToken;
  challengeToken = "";
  syncSubmit();
  status.textContent = "Logging in…";
  try {
    const response = await fetch("/auth/login", {method: "POST", cache: "no-store",
      headers: {"Content-Type": "application/json", "X-Onboard-Request": "1", "X-Session-Context": expected},
      body: JSON.stringify({username: form.elements.username.value, password: form.elements.password.value,
        ...(token ? {turnstile_token: token} : {})})});
    if (!response.ok) {
      const data = await response.json();
      if (response.status === 409) expected = null;
      throw new Error(data.detail || "Login failed. Please try again.");
    }
    const info = await response.json();
    try { const channel = new BroadcastChannel("onboard-hq:sessions"); channel.postMessage({contextId: info.context_id, action: "login"}); channel.close(); } catch { /* Other tabs also check on focus and before data operations. */ }
    form.elements.password.value = "";
    clearChallenge();
    window.location.replace("/");
  } catch (error) {
    status.textContent = error.message;
    form.elements.password.value = "";
    clearChallenge();
    if (needsChallenge()) challengeFailed("Complete a new verification to try again.");
  } finally {
    submitting = false;
    syncSubmit();
  }
});
bootstrap();
