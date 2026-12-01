"use strict";

export function statusSelect({label, choices, value, onCreate, preserved = []}) {
  const select = document.createElement("select");
  select.setAttribute("aria-label", label);
  for (const status of new Set([...choices, value])) {
    const option = document.createElement("option");
    option.value = status;
    option.textContent = status;
    select.append(option);
  }
  select.value = value;
  select.required = true;
  select.dataset.preservedStatuses = JSON.stringify([...new Set([value, ...preserved])].filter(Boolean));
  if (onCreate) {
    const create = document.createElement("option");
    create.value = "";
    create.textContent = "Make a new choice…";
    select.append(create);
    let previous = value;
    select.addEventListener("change", () => {
      if (select.value) { previous = select.value; return; }
      select.value = previous;
      onCreate(select);
    });
  }
  return select;
}

export function updateStatusChoices(select, choices, aliases = {}) {
  const value = select.value;
  const canonical = aliases[value] || value;
  const create = select.querySelector('option[value=""]');
  let preserved = [];
  try { preserved = JSON.parse(select.dataset.preservedStatuses || "[]"); } catch { /* Controller values remain available. */ }
  const labels = new Set([...choices, ...preserved]);
  if (canonical && !Object.hasOwn(aliases, value)) labels.add(canonical);
  select.replaceChildren();
  for (const label of labels) {
    if (!label) continue;
    const option = document.createElement("option");
    option.value = option.textContent = label;
    select.append(option);
  }
  if (create) select.append(create);
  select.value = canonical;
  if (value !== canonical) {
    select.dispatchEvent(new Event("input", {bubbles: true}));
    select.dispatchEvent(new Event("change", {bubbles: true}));
  }
}

export function statusBadge(value, tone) {
  const badge = document.createElement("span");
  badge.className = "status-badge status-" + (tone || "unknown");
  badge.textContent = value;
  return badge;
}
