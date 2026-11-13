// The toolbar: PULL, PUSH, edit, the "In progress" filter, zoom, today, baselines and columns menus, theme.

import { $, esc, store } from "./util.js";
import { MAX_BASELINES, ZOOMS, columnsOf, defaultBaselines, layoutInFile, modeOf, openOnly, perFile, reviewOnly, criticalOnly, setPerFile, state } from "./state.js";
import { currentShown, saveLayout } from "./layout.js";
import { applyTheme, render } from "./app.js";
import { scrollToToday } from "./chart.js";
import { editInGanttProject, pull, pushPreview } from "./pull.js";

export function renderToolbar(view) {
  const tab = state.tabs[state.active];
  const chosen = perFile(view, "baselines", defaultBaselines(view));
  const columns = columnsOf(view);
  const zoomButtons = Object.keys(ZOOMS).map((z) =>
    `<button type="button" data-zoom="${z}" aria-pressed="${state.zoom === z}" title="${z === "fit" ? "Fit the whole plan (F)" : "Zoom: " + z}">${z[0].toUpperCase() + z.slice(1)}</button>`).join("");
  const resources = modeOf(view) === "resources";
  const editTitle = tab.editable ? "Open this file in GanttProject to plan (E)" : "An older version: older versions are never changed";
  $("toolbar").innerHTML = `
    ${tab.can_pull ? '<button class="btn primary" id="pull" title="Read Jira and add a new version of this stream">PULL</button>' : '<span class="meta" title="A file given by path: no pull">Read-only file</span>'}
    ${tab.can_push ? '<button class="btn" id="push" title="Write the dates, estimates, assignees and epics of this version to Jira: a preview first, nothing is written without your confirmation">PUSH</button>' : ""}
    <button class="btn" id="edit" title="${editTitle}"${tab.editable ? "" : " disabled"}>✎ Edit in GanttProject</button>
    ${resources ? "" : `<div class="seg" role="group" aria-label="Filters"><button type="button" class="filter-btn" id="inProgress" aria-pressed="${openOnly()}" title="Hide the closed issues: Approved, Done and Released (I)">To do</button><button type="button" class="filter-btn" id="underReview" aria-pressed="${reviewOnly()}" title="Show only the tickets in review: test and validation (U)">Under review</button><button type="button" class="filter-btn" id="criticalOnly" aria-pressed="${criticalOnly()}" title="Show only the critical path: open tasks without float, a delay moves the end of the stream (C)">Critical</button></div>`}
    <div class="seg" role="group" aria-label="Chart"><button type="button" data-mode="tasks" aria-pressed="${!resources}" title="Tasks (R)">Tasks</button><button type="button" data-mode="resources" aria-pressed="${resources}" title="Resources and their load (R)">Resources</button></div>
    <div class="group"><span class="meta">Zoom</span><div class="seg" role="group" aria-label="Zoom">${zoomButtons}</div></div>
    <button class="btn" id="today" title="Scroll to today (T)">Today</button>
    ${resources ? `<label class="group meta"><input type="checkbox" id="allocatedOnly"${perFile(view, "allocatedOnly", true) ? " checked" : ""}> Only allocated people</label>
    <span class="legend" aria-label="Load legend"><span><i style="background:var(--under)"></i>under 100%</span><span><i style="background:var(--normal)"></i>100%</span><span><i style="background:var(--over)"></i>overloaded</span></span>` : `<div class="menu-wrap">
      <button class="btn" id="baselinesButton" aria-haspopup="true" aria-expanded="false">Baselines <span class="meta">${chosen.length}/${view.baselines.length}</span></button>
      <div class="menu" id="baselinesMenu" role="menu">
        ${view.baselines.map((b) => `<label><input type="checkbox" value="${esc(b.name)}"${chosen.includes(b.name) ? " checked" : ""}> ${esc(b.name)}</label>`).join("") || '<div class="hint">No baselines in this file.</div>'}
        <div class="hint">Up to ${MAX_BASELINES} at a time, drawn under each bar.</div>
      </div>
    </div>
    <div class="menu-wrap">
      <button class="btn" id="columnsButton" aria-haspopup="true" aria-expanded="false">Columns <span class="meta">${columns.filter((c) => c.shown).length}/${columns.length}</span></button>
      <div class="menu" id="columnsMenu" role="menu">
        ${columns.map((c) => `<label><input type="checkbox" value="${esc(c.id)}"${c.shown ? " checked" : ""}${c.id === "tpd3" ? " disabled" : ""}> ${esc(c.name)}${c.visible ? "" : ' <span class="meta">(hidden in GanttProject)</span>'}</label>`).join("")}
        ${layoutInFile() ? '<div class="hint">Saved in the .gan: GanttProject shows the same table.</div>' : '<div class="hint">An older version: kept in this browser only. <button class="btn" id="resetColumns">As in the file</button></div>'}
      </div>
    </div>
    <span class="legend" aria-label="Baseline legend"><span><i style="background:var(--later)"></i>ends later</span><span><i style="background:var(--earlier)"></i>ends earlier</span><span><i style="background:var(--same)"></i>same end</span></span>`}
    <span class="spacer"></span>
    <button class="btn" id="theme" title="Theme: ${state.theme}" aria-label="Theme: ${state.theme}">${{ auto: "◐ Auto", light: "☀ Light", dark: "☾ Dark" }[state.theme]}</button>`;

  for (const button of $("toolbar").querySelectorAll("[data-zoom]")) button.onclick = () => setZoom(button.dataset.zoom);
  $("today").onclick = scrollToToday;
  $("theme").onclick = () => { state.theme = { auto: "light", light: "dark", dark: "auto" }[state.theme]; store.set("theme", state.theme); applyTheme(); render({ keepScroll: true }); };
  if (tab.can_pull) $("pull").onclick = () => pull(false);
  if (tab.can_push) $("push").onclick = () => pushPreview();
  $("inProgress")?.addEventListener("click", toggleOpenOnly);
  $("underReview")?.addEventListener("click", toggleReviewOnly);
  $("criticalOnly")?.addEventListener("click", toggleCriticalOnly);
  $("edit").onclick = () => editInGanttProject(false);
  for (const button of $("toolbar").querySelectorAll("[data-mode]")) button.onclick = () => setMode(button.dataset.mode);
  if (resources) {
    $("allocatedOnly").onchange = (event) => { setPerFile(view, "allocatedOnly", event.target.checked); render({ keepScroll: true }); };
    return;
  }
  bindMenu("baselinesButton", "baselinesMenu", (box, menu) => {
    const picked = [...menu.querySelectorAll("input:checked")].map((b) => b.value);
    if (picked.length > MAX_BASELINES) { box.checked = false; return; }
    setPerFile(view, "baselines", picked);
    render({ keepScroll: true, reopen: "baselines" });
  });
  bindMenu("columnsButton", "columnsMenu", (box) => {
    // the order stays: a column shown again goes at the end, a hidden one leaves its place
    const shown = currentShown(view).filter((c) => c.id !== box.value);
    if (box.checked) shown.push({ id: box.value, width: columns.find((c) => c.id === box.value).width });
    saveLayout(view, shown);  // the redraw keeps the menu open
  });
  $("resetColumns")?.addEventListener("click", () => { setPerFile(view, "columns", null); setPerFile(view, "widths", {}); render({ keepScroll: true }); });
}

function bindMenu(buttonId, menuId, onChange) {
  const button = $(buttonId), menu = $(menuId);
  button.onclick = (event) => {
    event.stopPropagation();
    const open = !menu.classList.contains("open");
    document.querySelectorAll(".menu.open").forEach((m) => m.classList.remove("open"));
    menu.classList.toggle("open", open);
    button.setAttribute("aria-expanded", String(open));
  };
  menu.onclick = (event) => event.stopPropagation();
  for (const box of menu.querySelectorAll("input")) box.onchange = () => onChange(box, menu);
}
document.addEventListener("click", () => document.querySelectorAll(".menu.open").forEach((m) => m.classList.remove("open")));

/** "In progress": closed issues (ready and released phases: Approved, Done, Released…) hidden, with what is below. */
export function toggleOpenOnly() {
  store.set("openOnly", !openOnly());
  state.selected = null;
  render({ keepScroll: true });
}

/** "Under review": only the tickets in the in-review phase, with their ancestors as context. */
export function toggleReviewOnly() {
  store.set("reviewOnly", !reviewOnly());
  state.selected = null;
  render({ keepScroll: true });
}

/** "Critical": only the tasks of the critical path, with their ancestors as context. */
export function toggleCriticalOnly() {
  store.set("criticalOnly", !criticalOnly());
  state.selected = null;
  render({ keepScroll: true });
}

export function setMode(mode) {
  const view = state.views[state.active];
  if (!view) return;
  setPerFile(view, "mode", mode || (modeOf(view) === "resources" ? "tasks" : "resources"));
  state.selected = null;
  render({ keepScroll: true });
}

export function setZoom(zoom) {
  state.zoom = zoom;
  store.set("zoom", zoom);
  render({ keepScroll: false });
  if (zoom !== "fit") scrollToToday();
}
