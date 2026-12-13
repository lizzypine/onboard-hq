"use strict";

import {bindRecovery, clearRecovery} from "./session-storage.js";

let active = null;
let channel = null;
try { channel = new BroadcastChannel("onboard-hq:sessions"); } catch { /* Focus and server checks still enforce the boundary. */ }

function valid(info) {
  return info?.authenticated === true && Number.isInteger(info.workspace_id) && info.workspace_id > 0
    && typeof info.context_id === "string" && /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(info.context_id)
    && ["demo", "permanent"].includes(info.kind) && Number.isFinite(Date.parse(info.expires_at))
    && typeof info.can_manage_sources === "boolean";
}

function messagePage(message, actions = []) {
  const main = document.createElement("main");
  main.className = "login-card";
  const heading = document.createElement("h1");
  heading.textContent = message;
  main.append(heading);
  for (const [label, callback] of actions) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.addEventListener("click", callback);
    main.append(button);
  }
  document.body.replaceChildren(main);
  document.documentElement.style.visibility = "visible";
}

function changed(destination = "/login") {
  active?.dispose();
  clearRecovery();
  document.documentElement.style.visibility = "hidden";
  window.location.replace(destination);
}

export function createSessionClient(info, {onInvalid = changed} = {}) {
  const lifetime = new AbortController();
  let closed = false;
  const context = Object.freeze({...info});
  return {
    context,
    dispose() { closed = true; lifetime.abort(); },
    async request(path, options = {}) {
      if (closed) throw new DOMException("The session view closed.", "AbortError");
      const headers = new Headers(options.headers);
      headers.set("X-Session-Context", context.context_id);
      if (!["GET", "HEAD"].includes((options.method || "GET").toUpperCase())) {
        headers.set("X-Onboard-Request", "1");
        headers.set("Content-Type", "application/json");
      }
      const signal = options.signal ? AbortSignal.any([lifetime.signal, options.signal]) : lifetime.signal;
      const response = await fetch(path, {...options, headers, signal, cache: "no-store"});
      if (closed) throw new DOMException("The session view closed.", "AbortError");
      if (response.status === 401 || response.status === 409) {
        const error = await response.clone().json().catch(() => ({}));
        if (response.status === 401 || error.code === "session_changed") {
          this.dispose();
          onInvalid();
          throw new DOMException("The session view closed.", "AbortError");
        }
      }
      return response;
    },
    async json(path, options) {
      const response = await this.request(path, options);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "The request could not be completed.");
      return data;
    },
    async verify() {
      if (closed) throw new DOMException("The session view closed.", "AbortError");
      if (context.development) return;
      const response = await this.request("/auth/session");
      const current = response.ok ? await response.json() : null;
      if (closed) throw new DOMException("The session view closed.", "AbortError");
      if (!valid(current)) throw new Error("The session could not be checked.");
      if (current.context_id !== context.context_id || current.workspace_id !== context.workspace_id) {
        this.dispose();
        onInvalid("/");
        throw new DOMException("The session view closed.", "AbortError");
      }
    },
    async logout() {
      this.dispose();
      clearRecovery();
      messagePage("Logging out…");
      try {
        const response = await fetch("/auth/logout", {method: "POST", cache: "no-store",
          headers: {"Content-Type": "application/json", "X-Onboard-Request": "1", "X-Session-Context": context.context_id},
          body: "{}"});
        if (!response.ok) throw new Error("Logout unconfirmed");
        channel?.postMessage({contextId: context.context_id, action: "logout"});
        window.location.replace("/login");
      } catch {
        const saved = await fetch("/auth/session", {cache: "no-store"}).catch(() => null);
        const current = saved?.ok ? await saved.json().catch(() => null) : null;
        if (valid(current) && current.context_id !== context.context_id) {
          messagePage("The session changed. This logout attempt cannot affect it.", [["Open current session", () => window.location.replace("/")]]);
        } else {
          messagePage(context.kind === "demo" ? "Logout could not be confirmed. Demo cleanup has not been confirmed." : "Logout could not be confirmed. Your saved data is retained.", [
            ["Try logout again", () => this.logout()], ["Go to login", () => window.location.replace("/login")]
          ]);
        }
      }
    }
  };
}

export async function sessionRequest(path, options) {
  if (!active) throw new Error("The session has not been checked.");
  return active.request(path, options);
}

export function captureSessionValidator() {
  if (!active) throw new Error("The session has not been checked.");
  const captured = active;
  return () => captured.verify();
}

export async function bootstrapSession() {
  try {
    const response = await fetch("/auth/session", {cache: "no-store"});
    if (response.status === 401) { changed(); throw new Error("Authentication required."); }
    const info = response.ok ? await response.json() : null;
    if (!valid(info)) throw new Error("Session unavailable");
    bindRecovery(info);
    active = createSessionClient(info);
    let checking = false;
    let generation = 0;
    let returnFocus = null;
    const hide = () => {
      if (document.documentElement.style.visibility !== "hidden") returnFocus = document.activeElement;
      document.documentElement.style.visibility = "hidden";
    };
    const check = async () => {
      if (checking || document.visibilityState === "hidden") return;
      checking = true;
      const checkedGeneration = generation;
      try {
        const result = await fetch("/auth/session", {cache: "no-store"});
        if (checkedGeneration !== generation) return;
        if (result.status === 401) { changed(); return; }
        const current = result.ok ? await result.json() : null;
        if (!valid(current)) throw new Error("Session unavailable");
        if (checkedGeneration !== generation) return;
        if (current.context_id !== info.context_id || current.workspace_id !== info.workspace_id) { changed("/"); return; }
        document.documentElement.style.visibility = "visible";
        if (returnFocus?.isConnected && returnFocus.getClientRects().length) returnFocus.focus({preventScroll: true});
        returnFocus = null;
      } catch {
        if (checkedGeneration !== generation) return;
        active.dispose();
        messagePage("The session could not be checked.", [["Reload", () => window.location.reload()]]);
      } finally {
        checking = false;
        if (checkedGeneration !== generation && document.visibilityState !== "hidden") void check();
      }
    };
    const invalidate = () => { generation++; hide(); void check(); };
    window.addEventListener("focus", check);
    document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") check(); else { generation++; hide(); } });
    window.addEventListener("pagehide", () => { generation++; document.documentElement.style.visibility = "hidden"; active.dispose(); });
    window.addEventListener("pageshow", event => { if (event.persisted) window.location.reload(); });
    if (channel) channel.onmessage = invalidate;
    if (!info.development) setTimeout(invalidate, Math.max(0, Date.parse(info.expires_at) - Date.now()) + 100);
    document.getElementById("demo-session-banner").hidden = info.kind !== "demo";
    document.getElementById("account-kind").textContent = info.development ? "Local development · authentication disabled" : info.kind === "demo" ? "Demo session" : "Personal account";
    const logout = document.getElementById("log-out");
    logout.hidden = info.development;
    logout.addEventListener("click", () => active.logout());
    document.getElementById("session-loading").hidden = true;
    document.body.removeAttribute("data-session-pending");
    document.documentElement.style.visibility = "visible";
    return Object.freeze(info);
  } catch (error) {
    const loading = document.getElementById("session-loading");
    if (loading && document.body.hasAttribute("data-session-pending")) {
      loading.textContent = "Saved data is unavailable. The session could not be checked. Select Refresh data to try again.";
      const status = document.getElementById("request-status");
      if (status) status.textContent = loading.textContent;
      document.querySelectorAll("main input, main select, main textarea, main button").forEach(node => { node.disabled = true; });
      const refresh = document.getElementById("refresh-data");
      if (refresh) { refresh.disabled = false; refresh.addEventListener("click", () => window.location.reload()); }
      document.body.removeAttribute("data-session-pending");
      document.documentElement.style.visibility = "visible";
    }
    throw error;
  }
}
