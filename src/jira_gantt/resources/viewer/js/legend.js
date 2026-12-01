// The legend of the colors and signs, opened from the Legend button of the status bar (or L): what every color of the
// bars, the rows and the Jira ID means, the testing phase, the critical path, the baselines and the resource load.

import { $, store } from "./util.js";

// the bar colors written by the application (`gan/colors.py`, PALETTE)
const GREEN = "#43A047", RED = "#E53935", ORANGE = "#FB8C00", PURPLE = "#8E24AA", BLUE = "#1E88E5", GREY = "#9E9E9E";
const LIGHT_GREY = "#CFD8DC";

const bar = (color) => `<svg width="34" height="14" aria-hidden="true"><rect x="1" y="2" width="32" height="10" rx="3" fill="${color}"/></svg>`;
const line = (color) => `<svg width="34" height="14" aria-hidden="true"><rect x="1" y="6" width="32" height="2" rx="1" fill="${color}"/></svg>`;
const item = (sign, title, text) => `<li><span class="sign">${sign}</span><span><strong>${title}</strong> ${text}</span></li>`;

const SECTIONS = [
  ["Status: bars and rows", "The color of the status of the issue, from the workflow of the stream; for a file outside the streams, from the Status column when it holds a known status, otherwise from its dates and % complete (green at 100%, red past its end, blue started, grey not yet). The rows of the table always show it, as a light tint and an accent at their start.", [
    item(bar(GREEN), "Green", "closed: ready or released (Approved, Done, Released…)."),
    item(bar(PURPLE), "Purple", "in review: test and validation."),
    item(bar(BLUE), "Blue", "in progress."),
    item(bar(GREY), "Grey", "to do, or suspended."),
    item(bar(LIGHT_GREY), "Light grey", "a group without an issue, a discarded issue or one no longer in Jira."),
  ]],
  ["Alerts: bars and Jira ID only", "They need action. The bar and the Jira ID cell take the alert color; the rest of the row keeps the status color.", [
    item(bar(RED), "Red", "blocked (a blocked status, or in progress with an open \"is blocked by\" in the stream) or late (it ends after the Jira due date, or it should already be over)."),
    item(bar(ORANGE), "Orange", "behind schedule: started, not in review, it ends within 5 working days and its % complete is more than 15 points below the share of its days already gone."),
    item('<span class="key-alert">PROJ-1</span>', "Jira ID tinted", "the issue is blocked, late or behind schedule: the same alert as its bar."),
  ]],
  ["Signs", "", [
    item('<span class="flag-sign">⚑</span>', "Red flag", "flagged on Jira (an impediment): the flag comment is in its tooltip. The issue keeps its status color."),
    item(`<svg width="34" height="14" aria-hidden="true"><rect x="1" y="2" width="14" height="10" rx="3" fill="${GREEN}"/><line x1="17" y1="7" x2="23" y2="7" stroke="var(--arrow)" stroke-width="1.5" stroke-dasharray="3 2"/><rect x="25" y="2" width="8" height="10" rx="3" fill="${PURPLE}"/></svg>`, "In review", "development (green), the wait for the test (dashed, set in \"Test planned on\") and the test (purple, \"Test days\"); red or orange if the issue is late or behind."),
    item('<svg width="34" height="14" aria-hidden="true"><rect x="2" y="2" width="30" height="10" rx="3" fill="var(--bar)" stroke="var(--critical)" stroke-width="2"/></svg>', "Outlined bar", "critical path: an open task without float, its delay moves the end of the stream; its links are thicker."),
    item('<svg width="34" height="14" aria-hidden="true"><path d="M1 2 H33 V13 L28 9 H6 L1 13 Z" fill="var(--summary)"/></svg>', "Summary", "an epic, a story with sub-tasks or a group: it spans the tasks below it."),
    item('<svg width="34" height="14" aria-hidden="true"><path d="M17 1 L23 7 L17 13 L11 7 Z" fill="var(--summary)"/></svg>', "Diamond", "a milestone."),
    item('<svg width="34" height="14" aria-hidden="true"><rect x="1" y="2" width="32" height="10" rx="3" fill="var(--bar)"/><rect x="3" y="9" width="18" height="2" rx="1" fill="#1b2230"/></svg>', "Strip in the bar", "% complete; the bar shows the Jira ID and the %."),
    item('<svg width="34" height="14" aria-hidden="true"><line x1="17" y1="0" x2="17" y2="14" stroke="var(--today)" stroke-width="1.5" stroke-dasharray="3 2"/></svg>', "Dashed red line", "today."),
    item('<span class="dimmed">Row</span>', "Dimmed row", "an ancestor kept as context of the rows a filter shows."),
  ]],
  ["Baselines", "Thin lines under each bar: the plan of an earlier week, compared on the end date.", [
    item(line("var(--later)"), "Red", "the task now ends later than in the baseline."),
    item(line("var(--earlier)"), "Green", "it now ends earlier."),
    item(line("var(--same)"), "Grey", "same end."),
  ]],
  ["Resources", "Load of a person per working day, over every task (in All streams over every stream).", [
    item(bar("var(--under)"), "Light green", "under 100%."),
    item(bar("var(--normal)"), "Green", "100%."),
    item(bar("var(--over)"), "Red", "overloaded."),
  ]],
  ["At risk", "", [
    item("", "", "The reasons are in the note of the task, after \"At risk (computed on …)\": to estimate, Jira due date within 5 working days, behind schedule, in test for more than 5 working days. Only behind schedule has a color."),
  ]],
];

/** Draws the legend panel, open as it was left. */
export function renderLegend() {
  $("legend").innerHTML = `<button class="btn close" id="closeLegend" aria-label="Close the legend">✕</button><h2>Legend</h2>` +
    `<div class="legend-sections">${SECTIONS.map(([title, intro, items]) => `<section><h3>${title}</h3>${intro ? `<p>${intro}</p>` : ""}<ul>${items.join("")}</ul></section>`).join("")}</div>`;
  $("closeLegend").onclick = () => toggleLegend(false);
  showLegend(store.get("legend", false));
}

export function toggleLegend(open = !store.get("legend", false)) {
  store.set("legend", open);
  showLegend(open);
}

function showLegend(open) {
  $("legend").hidden = !open;
  $("legendButton")?.setAttribute("aria-expanded", String(open));
}
