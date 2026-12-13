"use strict";

const form = document.getElementById("login-form");
const status = document.getElementById("login-status");
const submit = document.getElementById("login-submit");
let expected = null;

const password = form.elements.password;
const toggle = document.getElementById("toggle-password");
toggle.addEventListener("click", () => {
  const visible = password.type === "password";
  password.type = visible ? "text" : "password";
  toggle.setAttribute("aria-label", visible ? "Hide password" : "Show password");
  toggle.setAttribute("aria-pressed", String(visible));
});
document.getElementById("use-demo-credentials").addEventListener("click", () => {
  form.elements.username.value = "demo";
  password.focus();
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
    submit.disabled = false;
  } catch {
    status.textContent = "The session could not be checked. Reload to try again.";
  }
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (!expected || submit.disabled) return;
  submit.disabled = true;
  status.textContent = "Logging in…";
  try {
    const response = await fetch("/auth/login", {method: "POST", cache: "no-store",
      headers: {"Content-Type": "application/json", "X-Onboard-Request": "1", "X-Session-Context": expected},
      body: JSON.stringify({username: form.elements.username.value, password: form.elements.password.value})});
    if (!response.ok) {
      const data = await response.json();
      if (response.status === 409) expected = null;
      throw new Error(data.detail || "Login failed. Please try again.");
    }
    const info = await response.json();
    try { const channel = new BroadcastChannel("onboard-hq:sessions"); channel.postMessage({contextId: info.context_id, action: "login"}); channel.close(); } catch { /* Other tabs also check on focus and before data operations. */ }
    form.elements.password.value = "";
    window.location.replace("/");
  } catch (error) {
    status.textContent = error.message;
    form.elements.password.value = "";
    submit.disabled = !expected;
  }
});
bootstrap();
