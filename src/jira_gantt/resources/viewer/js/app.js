// Entry point: tabs, loading, render, status bar, live updates from the server.

import { $, esc, store } from "./util.js";
import { GLOBAL, GLOBAL_TAB, REVIEW_PHASE, TOKEN, activeTab, baselineKey, chosenBaselines, columnsOf, criticalOnly, defaultCollapsed, modeOf, parentIds, openTasks, perFile, reviewOnly, setPerFile, state, tabIndex } from "./state.js";
import { renderToolbar, toggleCriticalOnly, toggleOpenOnly, toggleReviewOnly } from "./toolbar.js";
import { renderTable } from "./table.js";
import { renderChart, scrollToToday } from "./chart.js";
import { collapseTree, filterTree, orderTree, parseFilter } from "./rows.js";
import { renderResources } from "./resources.js";
import { currentShown, saveLayout } from "./layout.js";
import { renderLegend, toggleLegend } from "./legend.js";

function reportError(message) {
  document.body.dataset.error = message;
  const status = document.getElementById("status");
  if (status) status.innerHTML = `<span class="bad">Viewer error: ${String(message).replace(/</g, "&lt;")}</span>`;
}
window.addEventListener("error", (event) => reportError(`${event.message} (line ${event.lineno})`));
window.addEventListener("unhandledrejection", (event) => reportError(event.reason?.stack || event.reason));

export function applyTheme() {
  if (state.theme === "auto") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = state.theme;
}
applyTheme();
$("workspace").style.setProperty("--left", store.get("left", "45%"));

// -- data -------------------------------------------------------------------------------------------------
async function getJSON(url) {
  const response = await fetch(url, { cache: "no-store" });
  const data = await response.json().catch(() => ({ error: response.statusText }));
  if (!response.ok) throw Object.assign(new Error(data.error || response.statusText), { status: response.status, data });
  return data;
}

export async function loadTabs() {
  if (state.folder === undefined) state.folder = (await getJSON("/api/info")).folder;
  const streams = await getJSON("/api/gantts");
  const global = state.folder
    ? { ...GLOBAL_TAB, label: "All files", file: `Every file of ${state.folder}, with all the resources` }
    : GLOBAL_TAB;
  // the global tab last; it pulls only if some tab can
  state.tabs = streams.length ? [...streams, { ...global, can_pull: streams.some((tab) => tab.can_pull) }] : [];
  renderTabs();
}

/** A file changed or a stream was added: the global view is out of date, reloaded when shown. */
export function staleGlobal() {
  if (state.active === GLOBAL) return loadView(GLOBAL);
  if (state.views[GLOBAL]) { delete state.views[GLOBAL]; state.updated.add(GLOBAL); renderTabs(); }
}

export async function loadView(index, attempt = 0) {
  try {
    const fresh = await getJSON(`/api/gantts/${index}`);
    const old = state.views[index];
    if (old?._shown) { fresh._shown = true; fresh._scroll = old === state.views[state.active] && index === state.active ? [$("chartBody").scrollLeft, $("chartBody").scrollTop, $("tableBody").scrollLeft] : old._scroll; }
    state.views[index] = fresh;
    if (index === state.active) render({ keepScroll: true });
    renderTabs();
  } catch (error) {
    if (error.status === 503 && attempt < 10) return setTimeout(() => loadView(index, attempt + 1), 300);
    if (index === state.active) showState(`<div class="box"><span class="bad">${esc(error.message)}</span><button class="btn" id="retry">Retry</button></div>`);
    if (index === state.active) $("retry").onclick = () => loadView(index);
  }
}

export function showState(html) {
  $("tableHead").innerHTML = ""; $("tableBody").innerHTML = ""; $("chartHead").innerHTML = "";
  $("chartBody").innerHTML = `<div class="state">${html}</div>`;
}

// -- tabs -------------------------------------------------------------------------------------------------
export function renderTabs() {
  const closable = state.tabs.filter((tab) => !tab.global).length > 1;  // the last stream stays, All streams always
  $("tabs").innerHTML = state.tabs.map((tab) => {
    const view = state.views[tab.index];
    const selected = tab.index === state.active;
    const name = state.folder ? tab.label : view?.title || tab.slug || tab.label;  // a folder: the file names
    return `<button class="tab${state.updated.has(tab.index) ? " updated" : ""}${tab.global ? " global" : ""}" role="tab" id="tab-${tab.index}"
      aria-selected="${selected}" tabindex="${selected ? 0 : -1}" data-index="${tab.index}" title="${esc(tab.file)}">
      <span>${esc(name)}</span><span class="version">${esc(tab.version)}</span>
      <span class="dot" aria-label="updated"></span>${closable && !tab.global
        ? `<span class="tab-close" role="button" aria-label="Close ${esc(name)}" title="Close this tab (Delete): Open shows it again">×</span>` : ""}</button>`;
  }).join("");
  for (const button of $("tabs").querySelectorAll(".tab")) button.onclick = () => select(tabIndex(button.dataset.index));
  for (const close of $("tabs").querySelectorAll(".tab-close")) {
    close.onclick = (event) => { event.stopPropagation(); closeTab(tabIndex(close.parentElement.dataset.index)); };
  }
  const view = state.views[state.active];
  document.title = view ? `${view.title}${view.version ? " " + view.version : ""} — Gantt viewer` : "Gantt viewer";
}

$("tabs").addEventListener("keydown", (event) => {
  if (event.key === "Delete" && event.target.querySelector?.(".tab-close")) { event.preventDefault(); closeTab(tabIndex(event.target.dataset.index)); return; }
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const n = state.tabs.length, at = state.tabs.indexOf(activeTab());
  const next = state.tabs[event.key === "Home" ? 0 : event.key === "End" ? n - 1
    : (at + (event.key === "ArrowRight" ? 1 : -1) + n) % n].index;
  select(next);
  $(`tab-${next}`)?.focus();
});

/** Closes a stream tab (never All streams, nor the last stream): the page moves to the tab before it. */
export async function closeTab(index) {
  const at = state.tabs.findIndex((tab) => tab.index === index);
  const response = await fetch(`/api/gantts/${index}/close`, {
    method: "POST", headers: { "Content-Type": "application/json", "X-Viewer-Token": TOKEN }, body: "{}",
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({ error: response.statusText }));
    const flash = $("flash");
    if (flash) { flash.className = "bad"; flash.textContent = `Tab not closed: ${data.error}`; }
    return;
  }
  forget(index);
  await loadTabs();
  if (!activeTab()) select(state.tabs[Math.max(at - 1, 0)].index);
  staleGlobal();
}

function forget(index) {
  delete state.views[index];
  state.updated.delete(index);
}

export function select(index) {
  if (index === state.active && state.views[index]) return;
  saveScroll();
  state.active = index;
  state.selected = null;
  state.updated.delete(index);
  $("outcome").className = "outcome";
  renderTabs();
  if (state.views[index]) render({ keepScroll: true });
  else { showState('<div class="box"><span class="spinner"></span>Loading…</div>'); loadView(index); }
}

function saveScroll() {
  const view = state.views[state.active];
  if (view && view._shown) view._scroll = [$("chartBody").scrollLeft, $("chartBody").scrollTop, $("tableBody").scrollLeft];
}

export function render({ keepScroll = true, reopen = null } = {}) {
  const view = state.views[state.active];
  if (!view) return;
  if (keepScroll) saveScroll();
  renderTabs();
  let open = reopen || document.querySelector(".menu.open")?.id?.replace(/Menu$/, "");  // a redraw keeps it open
  if (open === "open") open = null;  // the streams are read when the menu opens
  renderToolbar(view);
  if (open && $(`${open}Menu`)) { $(`${open}Menu`).classList.add("open"); $(`${open}Button`).setAttribute("aria-expanded", "true"); }

  const counts = modeOf(view) === "resources" ? renderResources(view) : renderTasks(view);
  renderStatus(view, counts);

  const [left, top, tableLeft] = keepScroll && view._scroll ? view._scroll : [null, 0, 0];
  view._shown = true;
  $("chartBody").scrollTop = top; $("tableBody").scrollTop = top; $("tableBody").scrollLeft = tableLeft;
  $("tableHead").scrollLeft = tableLeft;
  if (left === null) state.zoom === "fit" ? ($("chartBody").scrollLeft = 0) : scrollToToday();
  else { $("chartBody").scrollLeft = left; $("chartHead").scrollLeft = left; }
}

/** The ids of every task below a task, at any depth. */
function descendants(tasks, id) {
  const below = [];
  for (const task of tasks) if (task.parent === id || below.includes(task.parent)) below.push(task.id);  // parents first
  return below;
}

/** The task table and chart: sorted inside the hierarchy, filtered by column (ancestors kept, dimmed). */
function renderTasks(view) {
  const columns = columnsOf(view).filter((c) => c.shown);
  const shownIds = new Set(columns.map((c) => c.id));
  const kinds = Object.fromEntries(view.columns.map((c) => [c.id, c.kind]));
  const sort = perFile(view, "sort", []).filter((key) => shownIds.has(key.id));
  const filters = perFile(view, "filters", {});
  const parsed = Object.fromEntries(columns.map((c) => [c.id, parseFilter(c.kind, filters[c.id])]));
  const review = reviewOnly(), critical = criticalOnly();
  const filtering = review || critical || Object.values(parsed).some((f) => f && f.test);
  const collapsed = new Set(perFile(view, "collapsed", defaultCollapsed(view)));
  const parents = new Set(parentIds(view.tasks));
  const tasks = openTasks(view.tasks);  // parents come before their children: a hidden parent hides them
  const ordered = orderTree(tasks, sort, kinds);
  const keep = review || critical ? (row) => (!review || row.phase === REVIEW_PHASE) && (!critical || (row.critical && !row.summary)) : null;
  const items = filtering ? filterTree(ordered, parsed, keep) : collapseTree(ordered, collapsed).map((row) => ({ row, context: false }));
  const chosen = chosenBaselines(view).map((key) => view.baselines.find((b) => baselineKey(b) === key));
  renderTable(items, {
    view, columns, nameColumn: "tpd3", keyColumn: "tpc0", collapsed, filtering, sort, filters, keys: { widths: "widths" },
    empty: review && critical ? "No critical ticket in review." : review ? "No ticket in review." : critical ? "No critical task: no open task, or every one has float." : null,
    onToggle: (id, branch) => {
      const key = Number(id);
      const keys = branch ? [key, ...descendants(view.tasks, key)].filter((k) => parents.has(k)) : [key];
      const collapse = !collapsed.has(key);
      for (const k of keys) collapse ? collapsed.add(k) : collapsed.delete(k);
      setPerFile(view, "collapsed", [...collapsed]);
      render({ keepScroll: true });
    },
    onSort: (keys) => { setPerFile(view, "sort", keys); render({ keepScroll: true }); },
    onFilter: (next) => { setPerFile(view, "filters", next); render({ keepScroll: true }); },
    onReorder: (ids) => {
      const widths = Object.fromEntries(currentShown(view).map((c) => [c.id, c.width]));
      saveLayout(view, ids.map((id) => ({ id, width: widths[id] })));
    },
    onResize: (id, width) => saveLayout(view, currentShown(view).map((c) => (c.id === id ? { id, width } : c))),
  });
  renderChart(view, items.map((item) => item.row), chosen, null, new Set(items.filter((i) => i.context).map((i) => i.row.id)));
  const issues = view.tasks.filter((t) => t.key && !t.summary);
  return {
    shown: items.filter((item) => !item.context).length, total: view.tasks.length, noun: "tasks", filtering, sorting: sort.length > 0,
    closedHidden: tasks.length < view.tasks.length, review, critical,
    extra: `${issues.filter((t) => t.complete >= 100).length}/${issues.length} issues complete`,
  };
}

function renderStatus(view, counts) {
  const resources = modeOf(view) === "resources";
  const message = $("flash") ? [$("flash").className, $("flash").textContent] : ["", ""];  // survives the redraw
  const partial = counts.filtering || counts.closedHidden;  // "Under review" counts as filtering
  const shown = partial ? `<strong>${counts.shown}</strong> of ${counts.total} ${counts.noun} shown` : `<strong>${counts.total}</strong> ${counts.noun}`;
  $("status").innerHTML = `<span>${shown} · ${counts.extra}</span>` +
    (counts.closedHidden ? '<button class="link" id="showClosed" title="Turn off In progress (I)">Show closed issues</button>' : "") +
    (counts.review ? '<button class="link" id="showAll" title="Turn off Under review (U)">Show all, not only in review</button>' : "") +
    (counts.critical ? '<button class="link" id="showAllCritical" title="Turn off Critical (C)">Show all, not only critical</button>' : "") +
    (counts.filtering && !counts.review && !counts.critical ? '<button class="link" id="clearFilters">Clear filters</button>' : "") +
    (counts.sorting ? '<button class="link" id="clearSort">Clear sorting</button>' : "") +
    (view.schedule && !resources ? `<span class="schedule" title="${activeTab()?.global ? "Streams in this view: the SPI of each is in the tooltip of its name" : "Schedule index of the stream: % complete over % expected today by the baseline (1 on plan, below 1 late)"}">${esc(view.schedule)}</span>` : "") +
    (view.read_at ? `<span>Jira read on ${esc(view.read_at)}</span>` : "") +
    `<span class="file" title="${esc(view.file)}">${esc(view.file)}</span><span class="spacer"></span>` +
    `<span id="flash"></span><button class="link" id="legendButton" aria-controls="legend" aria-expanded="${!$("legend").hidden}" title="What the colors and signs mean (L)">Legend</button><span><kbd>T</kbd> today · <kbd>F</kbd> fit · <kbd>+</kbd>/<kbd>−</kbd> zoom · <kbd>&lt;</kbd>/<kbd>&gt;</kbd> collapse/expand all · <kbd>R</kbd> resources · <kbd>I</kbd> to do · <kbd>U</kbd> under review · <kbd>C</kbd> critical · <kbd>E</kbd> edit · <kbd>L</kbd> legend</span>`;
  $("flash").className = message[0];
  $("flash").textContent = message[1];
  const clear = (key) => () => { setPerFile(view, key, key.endsWith("filters") ? {} : []); render({ keepScroll: true }); };
  if (counts.review) $("showAll").onclick = toggleReviewOnly;
  if (counts.critical) $("showAllCritical").onclick = toggleCriticalOnly;
  if ($("clearFilters")) $("clearFilters").onclick = clear(resources ? "rfilters" : "filters");
  if (counts.sorting) $("clearSort").onclick = clear(resources ? "rsort" : "sort");
  if (counts.closedHidden) $("showClosed").onclick = toggleOpenOnly;
  $("legendButton").onclick = () => toggleLegend();
}

// -- live updates: the server watches the files and tells this page at once --------------------------------
function listen() {
  const events = new EventSource("/api/events");
  events.addEventListener("change", async (event) => {
    const { index } = JSON.parse(event.data);
    await loadTabs();
    staleGlobal();
    if (!state.tabs.some((tab) => tab.index === index)) {  // closed, here or in another page
      forget(index);
      if (!activeTab()) select(state.tabs[0].index);
      return;
    }
    if (index === state.active) {
      await loadView(index);
      const flash = $("flash");
      // a refresh caused by our own save (columns) keeps the message of that save
      if (flash && Date.now() > state.quietUntil) { flash.className = "ok"; flash.textContent = `Updated ${new Date().toLocaleTimeString()}`; }
    } else {
      delete state.views[index];
      state.updated.add(index);
      renderTabs();
    }
  });
}

(async () => {
  renderLegend();
  try { await loadTabs(); } catch (error) { showState(`<span class="bad">${esc(error.message)}</span>`); return; }
  if (!state.tabs.length) { showState("Nothing to show."); return; }
  await loadView(0);
  for (const tab of state.tabs.slice(1)) loadView(tab.index);
  if (!new URLSearchParams(location.search).has("static")) listen();  // ?static: no live updates (screenshots)
})();
