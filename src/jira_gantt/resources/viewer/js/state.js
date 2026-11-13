// The state of the page and what is derived from a view: columns, baselines, visible tasks.

import { store } from "./util.js";

export const TOKEN = document.querySelector('meta[name="viewer-token"]').content;
export const SHOWN = 15, MAX_BASELINES = 4, MIN_COL = 40;
export const ZOOMS = { fit: null, day: 30, week: 12, month: 4 };
export const state = {
  tabs: [], active: 0, views: {}, updated: new Set(), selected: null, quietUntil: 0,
  zoom: store.get("zoom", "day"), theme: store.get("theme", "auto"),
};
export const perFile = (view, key, fallback) => store.get(`${key}:${view.title}`, fallback);
export const setPerFile = (view, key, value) => store.set(`${key}:${view.title}`, value);

export function defaultBaselines(view) {
  const names = view.baselines.map((b) => b.name);
  const weekly = names.filter((n) => n.startsWith("Week ")).slice(-1);
  return weekly.length ? weekly : names.slice(-1);
}

/** Whether the tab shows the latest version of a stream: its column layout is the one of the `.gan`. */
export const layoutInFile = () => Boolean(state.tabs[state.active]?.editable);

/**
 * The columns in display order with `shown` and `width`: those of the `.gan` (order, widths and visible columns of
 * the GanttProject table) for the latest version; for an older version, the browser preferences on top of them.
 */
export function columnsOf(view) {
  if (layoutInFile()) return view.columns.map((c) => ({ ...c, shown: c.visible }));
  const chosen = perFile(view, "columns", null);
  const widths = perFile(view, "widths", {});
  const columns = view.columns.map((c) => ({ ...c, width: widths[c.id] || c.width, shown: chosen ? chosen.includes(c.id) : c.visible }));
  if (!chosen) return columns;
  const position = (c) => (chosen.includes(c.id) ? chosen.indexOf(c.id) : chosen.length + view.columns.indexOf(c));
  return columns.sort((a, b) => position(a) - position(b));
}
export const NUMERIC = new Set(["tpd6", "tpd7", "tpd10"]);

export const barText = (task) => `${task.key || task.name.slice(0, 16)}  ${task.complete}%`;

/** Phases of a closed issue, hidden by the "In progress" button (Approved, Done, Released…: the stream workflow). */
export const CLOSED_PHASES = new Set(["ready", "released"]);
export const openOnly = () => Boolean(store.get("openOnly", false));

export const REVIEW_PHASE = "in review";
export const reviewOnly = () => Boolean(store.get("reviewOnly", false));
export const criticalOnly = () => Boolean(store.get("criticalOnly", false));

/** The tasks without the closed issues and everything below them, when "In progress" is on. */
export function openTasks(tasks) {
  if (!openOnly()) return tasks;
  const hidden = new Set();
  return tasks.filter((task) => {
    if (CLOSED_PHASES.has(task.phase) || (task.parent !== null && hidden.has(task.parent))) { hidden.add(task.id); return false; }
    return true;
  });
}

/** "tasks" or "resources": the chart shown for this file. */
export const modeOf = (view) => perFile(view, "mode", "tasks");
