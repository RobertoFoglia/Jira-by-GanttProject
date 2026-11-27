// The toolbar: OPEN, PULL and PUSH, edit, the "In progress" filter, zoom, today, baselines and columns menus, theme.

import { $, esc, store } from "./util.js";
import { MAX_BASELINES, ZOOMS, activeTab, baselineGroup, baselineKey, baselineStreams, chosenBaselines, columnsOf, layoutInFile, modeOf, openOnly, perFile, reviewOnly, criticalOnly, itemWord, setAllCollapsed, setPerFile, state } from "./state.js";
import { currentShown, saveLayout } from "./layout.js";
import { applyTheme, render } from "./app.js";
import { scrollToToday } from "./chart.js";
import { deleteBaseline, editInGanttProject, listStreams, openStream, pull, pullAll, pushPreview } from "./pull.js";

/** Collapse all or expand all, in Tasks or Resources (`<` and `>`). */
export function collapseAll(collapse) {
  const view = state.views[state.active];
  if (!view) return;
  setAllCollapsed(view, collapse);
  render({ keepScroll: true });
}

export function renderToolbar(view) {
  const tab = activeTab();
  const chosen = chosenBaselines(view);
  const columns = columnsOf(view);
  const zoomButtons = Object.keys(ZOOMS).map((z) =>
    `<button type="button" data-zoom="${z}" aria-pressed="${state.zoom === z}" title="${z === "fit" ? "Fit the whole plan (F)" : "Zoom: " + z}">${z[0].toUpperCase() + z.slice(1)}</button>`).join("");
  const resources = modeOf(view) === "resources";
  const editTitle = tab.editable ? "Open this file in GanttProject to plan (E)"
    : tab.global ? "Every stream together: edit each stream from its own tab" : "An older version: older versions are never changed";
  const pullTitle = tab.global ? "Read Jira and add a new version of every stream of this page, one after the other" : "Read Jira and add a new version of this stream";
  $("toolbar").innerHTML = `
    <div class="menu-wrap">
      <div class="seg actions" role="group" aria-label="Streams">
        <button type="button" id="openButton" aria-haspopup="true" aria-expanded="false" title="${state.folder ? "Add a file of this folder" : "Add a stream"} to this page">Open</button>
        ${tab.can_pull ? `<button type="button" id="pull" title="${pullTitle}">PULL</button>` : ""}
        ${tab.can_push ? '<button type="button" id="push" title="Write the dates, estimates, assignees and epics of this version to Jira: a preview first, nothing is written without your confirmation">PUSH</button>' : ""}
      </div>
      <div class="menu" id="openMenu" role="menu"><div class="hint">Loading the ${itemWord()}s…</div></div>
    </div>
    ${tab.can_pull || tab.global ? "" : tab.editable
    ? '<span class="meta" title="A file given by path or in a folder: never pulled from Jira or pushed to it">No pull or push</span>'
    : '<span class="meta" title="An older version: never changed">Read-only file</span>'}
    <button class="btn" id="edit" title="${editTitle}"${tab.editable ? "" : " disabled"}>✎ Edit in GanttProject</button>
    ${resources ? "" : `<div class="seg" role="group" aria-label="Filters"><button type="button" class="filter-btn" id="inProgress" aria-pressed="${openOnly()}" title="Hide the closed issues: Approved, Done and Released (I)">To do</button><button type="button" class="filter-btn" id="underReview" aria-pressed="${reviewOnly()}" title="Show only the tickets in review: test and validation (U)">Under review</button><button type="button" class="filter-btn" id="criticalOnly" aria-pressed="${criticalOnly()}" title="Show only the critical path: open tasks without float, a delay moves the end of the stream (C)">Critical</button></div>`}
    <div class="seg" role="group" aria-label="Tree"><button type="button" id="collapseAll" title="Collapse all (&lt;)" aria-label="Collapse all">⊟</button><button type="button" id="expandAll" title="Expand all (&gt;)" aria-label="Expand all">⊞</button></div>
    <div class="seg" role="group" aria-label="Chart"><button type="button" data-mode="tasks" aria-pressed="${!resources}" title="Tasks (R)">Tasks</button><button type="button" data-mode="resources" aria-pressed="${resources}" title="Resources and their load (R)">Resources</button></div>
    <div class="group"><span class="meta">Zoom</span><div class="seg" role="group" aria-label="Zoom">${zoomButtons}</div></div>
    <button class="btn" id="today" title="Scroll to today (T)">Today</button>
    ${resources ? `<label class="group meta"><input type="checkbox" id="allocatedOnly"${perFile(view, "allocatedOnly", true) ? " checked" : ""}> Only allocated people</label>
    <span class="legend" aria-label="Load legend"><span><i style="background:var(--under)"></i>under 100%</span><span><i style="background:var(--normal)"></i>100%</span><span><i style="background:var(--over)"></i>overloaded</span></span>` : `<div class="menu-wrap">
      <button class="btn" id="baselinesButton" aria-haspopup="true" aria-expanded="false">Baselines <span class="meta">${chosen.length}/${view.baselines.length}</span></button>
      <div class="menu" id="baselinesMenu" role="menu">
        ${baselineMenu(view, chosen)}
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
  $("collapseAll").onclick = () => collapseAll(true);
  $("expandAll").onclick = () => collapseAll(false);
  $("theme").onclick = () => { state.theme = { auto: "light", light: "dark", dark: "auto" }[state.theme]; store.set("theme", state.theme); applyTheme(); render({ keepScroll: true }); };
  if (tab.can_pull) $("pull").onclick = () => (tab.global ? pullAll() : pull(false));
  $("openButton").onclick = (event) => toggleOpenMenu(event);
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
    const picked = [...menu.querySelectorAll("input:checked")];
    const group = box.dataset.group;  // at most MAX_BASELINES per stream in the global view, per file otherwise
    if (picked.filter((b) => b.dataset.group === group).length > MAX_BASELINES) { box.checked = false; return; }
    setPerFile(view, "baselines", picked.map((b) => b.value));
    render({ keepScroll: true, reopen: "baselines" });
  });
  for (const button of $("baselinesMenu").querySelectorAll("[data-delete]")) button.onclick = () => deleteBaseline(button.dataset.delete);
  for (const branch of $("baselinesMenu").querySelectorAll("details.tree")) {
    branch.ontoggle = () => (branch.open ? closedStreams.delete(branch.dataset.group) : closedStreams.add(branch.dataset.group));
  }
  bindMenu("columnsButton", "columnsMenu", (box) => {
    // the order stays: a column shown again goes at the end, a hidden one leaves its place
    const shown = currentShown(view).filter((c) => c.id !== box.value);
    if (box.checked) shown.push({ id: box.value, width: columns.find((c) => c.id === box.value).width });
    saveLayout(view, shown);  // the redraw keeps the menu open
  });
  $("resetColumns")?.addEventListener("click", () => { setPerFile(view, "columns", null); setPerFile(view, "widths", {}); render({ keepScroll: true }); });
}

/** The OPEN menu: the streams of the streams folder, or the files of the folder; those already in the page are checked. */
async function toggleOpenMenu(event) {
  event.stopPropagation();
  const button = $("openButton"), menu = $("openMenu");
  const open = !menu.classList.contains("open");
  document.querySelectorAll(".menu.open").forEach((m) => m.classList.remove("open"));
  menu.classList.toggle("open", open);
  button.setAttribute("aria-expanded", String(open));
  if (!open) return;
  menu.onclick = (e) => e.stopPropagation();
  try {
    const streams = await listStreams();
    menu.innerHTML = streams.map((s) => s.open
      ? `<div class="item done" title="Already in this page">✓ ${esc(s.name)} <span class="meta">${esc(s.version)}</span></div>`
      : `<button type="button" class="item" role="menuitem" data-slug="${esc(s.slug)}">${esc(s.name)} <span class="meta">${esc(s.version)}</span></button>`).join("") +
      `<div class="hint">${streams.some((s) => !s.open)
        ? `A ${itemWord()} opens in a new tab, and joins ${state.folder ? "All files" : "All streams"}.`
        : `Every ${itemWord()} is already in this page.`}</div>`;
    for (const item of menu.querySelectorAll("[data-slug]")) item.onclick = () => { menu.classList.remove("open"); openStream(item.dataset.slug); };
  } catch (error) {
    menu.innerHTML = `<div class="hint bad">${esc(error.message)}</div>`;
  }
}

const CREATION_BASELINE = "Stream created";  // the starting reference of the stream: never deleted
const closedStreams = new Set();  // branches of the baseline tree closed by the user, kept across redraws

/** The baselines menu: a flat list for a file; in the global view a tree, one branch per stream with its baselines.
 * In the latest version of a stream every baseline but "Stream created" has a × deleting it from the `.gan`. */
function baselineMenu(view, chosen) {
  if (!view.baselines.length) return '<div class="hint">No baselines in this file.</div>';
  const deletable = (b) => activeTab().editable && !b.key && b.name !== CREATION_BASELINE;
  const remove = (b) => `<button type="button" class="baseline-delete" data-delete="${esc(b.name)}" title="Delete this baseline from the .gan (the older versions keep it)" aria-label="Delete the baseline ${esc(b.name)}">×</button>`;
  const option = (b) => `<div class="baseline-row"><label><input type="checkbox" value="${esc(baselineKey(b))}" data-group="${esc(baselineGroup(b))}"${chosen.includes(baselineKey(b)) ? " checked" : ""}> ${esc(b.name)}</label>${deletable(b) ? remove(b) : ""}</div>`;
  const streams = baselineStreams(view);
  if (streams.length === 1 && !streams[0]) {
    return view.baselines.map(option).join("") + `<div class="hint">Up to ${MAX_BASELINES} at a time, drawn under each bar.</div>`;
  }
  return streams.map((group) => {
    const own = view.baselines.filter((b) => baselineGroup(b) === group);
    const picked = own.filter((b) => chosen.includes(baselineKey(b))).length;
    return `<details class="tree" data-group="${esc(group)}"${closedStreams.has(group) ? "" : " open"}>` +
      `<summary><span class="tree-name">${esc(own[0].stream)}</span><span class="meta">${picked}/${own.length}</span></summary>` +
      `<div class="tree-items">${own.map(option).join("")}</div></details>`;
  }).join("") + `<div class="hint">Up to ${MAX_BASELINES} per stream, drawn under the bars of that stream.</div>`;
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
