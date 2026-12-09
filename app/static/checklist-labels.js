"use strict";

import {addDateHelp} from "./date-help.js?v=5";

export function addMobileCellLabel(cell, label, {dateHelp = false} = {}) {
  const heading = document.createElement("span");
  heading.className = "mobile-checklist-label";
  const wording = document.createElement("span");
  wording.textContent = label;
  wording.setAttribute("aria-hidden", "true");
  heading.append(wording);
  if (dateHelp) addDateHelp(heading);
  cell.prepend(heading);
}
