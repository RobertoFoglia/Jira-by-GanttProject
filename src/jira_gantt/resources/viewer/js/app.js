// Entry point: tabs, loading, render, status bar, live updates from the server.

import { $, esc, store } from "./util.js";
import { REVIEW_PHASE, columnsOf, criticalOnly, defaultBaselines, modeOf, openTasks, perFile, reviewOnly, setPerFile, state } from "./state.js";
import { renderToolbar, toggleCriticalOnly, toggleOpenOnly, toggleReviewOnly } from "./toolbar.js";
import { renderTable } from "./table.js";
import { renderChart, scrollToToday } from "./chart.js";
import { collapseTree, filterTree, orderTree, parseFilter } from "./rows.js";
import { renderResources } from "./resources.js";
import { currentShown, saveLayout } from "./layout.js";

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
  state.tabs = await getJSON("/api/gantts");
  renderTabs();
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
  $("tabs").innerHTML = state.tabs.map((tab) => {
    const view = state.views[tab.index];
    const selected = tab.index === state.active;
    return `<button class="tab${state.updated.has(tab.index) ? " updated" : ""}" role="tab" id="tab-${tab.index}"
      aria-selected="${selected}" tabindex="${selected ? 0 : -1}" data-index="${tab.index}" title="${esc(tab.file)}">
      <span>${esc(view?.title || tab.slug || tab.label)}</span><span class="version">${esc(tab.version)}</span>
      <span class="dot" aria-label="updated"></span></button>`;
  }).join("");
  for (const button of $("tabs").querySelectorAll(".tab")) button.onclick = () => select(Number(button.dataset.index));
  const view = state.views[state.active];
  document.title = view ? `${view.title} ${view.version} — Gantt viewer` : "Gantt viewer";
}

$("tabs").addEventListener("keydown", (event) => {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const n = state.tabs.length;
  const next = event.key === "Home" ? 0 : event.key === "End" ? n - 1
    : (state.active + (event.key === "ArrowRight" ? 1 : -1) + n) % n;
  select(next);
  $(`tab-${next}`)?.focus();
});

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
  const open = reopen || document.querySelector(".menu.open")?.id?.replace(/Menu$/, "");  // a redraw keeps it open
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
  const collapsed = new Set(perFile(view, "collapsed", []));
  const tasks = openTasks(view.tasks);  // parents come before their children: a hidden parent hides them
  const ordered = orderTree(tasks, sort, kinds);
  const keep = review || critical ? (row) => (!review || row.phase === REVIEW_PHASE) && (!critical || (row.critical && !row.summary)) : null;
  const items = filtering ? filterTree(ordered, parsed, keep) : collapseTree(ordered, collapsed).map((row) => ({ row, context: false }));
  const chosen = perFile(view, "baselines", defaultBaselines(view)).map((n) => view.baselines.find((b) => b.name === n)).filter(Boolean);
  renderTable(items, {
    view, columns, nameColumn: "tpd3", keyColumn: "tpc0", collapsed, filtering, sort, filters, keys: { widths: "widths" },
    empty: review && critical ? "No critical ticket in review." : review ? "No ticket in review." : critical ? "No critical task: no open task, or every one has float." : null,
    onToggle: (id) => {
      const key = Number(id);
      collapsed.has(key) ? collapsed.delete(key) : collapsed.add(key);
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
    (view.schedule && !resources ? `<span class="schedule" title="Schedule index of the stream: % complete over % expected today by the baseline (1 on plan, below 1 late)">${esc(view.schedule)}</span>` : "") +
    (view.read_at ? `<span>Jira read on ${esc(view.read_at)}</span>` : "") +
    `<span class="file" title="${esc(view.file)}">${esc(view.file)}</span><span class="spacer"></span>` +
    `<span id="flash"></span><span><kbd>T</kbd> today · <kbd>F</kbd> fit · <kbd>+</kbd>/<kbd>−</kbd> zoom · <kbd>R</kbd> resources · <kbd>I</kbd> to do · <kbd>U</kbd> under review · <kbd>C</kbd> critical · <kbd>E</kbd> edit</span>`;
  $("flash").className = message[0];
  $("flash").textContent = message[1];
  const clear = (key) => () => { setPerFile(view, key, key.endsWith("filters") ? {} : []); render({ keepScroll: true }); };
  if (counts.review) $("showAll").onclick = toggleReviewOnly;
  if (counts.critical) $("showAllCritical").onclick = toggleCriticalOnly;
  if ($("clearFilters")) $("clearFilters").onclick = clear(resources ? "rfilters" : "filters");
  if (counts.sorting) $("clearSort").onclick = clear(resources ? "rsort" : "sort");
  if (counts.closedHidden) $("showClosed").onclick = toggleOpenOnly;
}

// -- live updates: the server watches the files and tells this page at once --------------------------------
function listen() {
  const events = new EventSource("/api/events");
  events.addEventListener("change", async (event) => {
    const { index } = JSON.parse(event.data);
    await loadTabs();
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
  try { await loadTabs(); } catch (error) { showState(`<span class="bad">${esc(error.message)}</span>`); return; }
  if (!state.tabs.length) { showState("Nothing to show."); return; }
  await loadView(0);
  for (const tab of state.tabs.slice(1)) loadView(tab.index);
  if (!new URLSearchParams(location.search).has("static")) listen();  // ?static: no live updates (screenshots)
})();
