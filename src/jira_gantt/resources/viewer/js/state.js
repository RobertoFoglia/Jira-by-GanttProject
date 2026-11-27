// The state of the page and what is derived from a view: columns, baselines, visible tasks.

import { store } from "./util.js";

export const TOKEN = document.querySelector('meta[name="viewer-token"]').content;
export const SHOWN = 15, MAX_BASELINES = 4, MIN_COL = 40;
export const ZOOMS = { fit: null, day: 30, week: 12, month: 4 };
export const state = {
  tabs: [], active: 0, views: {}, updated: new Set(), selected: null, quietUntil: 0,
  folder: undefined,  // the folder whose .gan files are the tabs (no pull or push), null for streams; from /api/info
  zoom: store.get("zoom", "day"), theme: store.get("theme", "auto"),
};
export const perFile = (view, key, fallback) => store.get(`${key}:${view.title}`, fallback);
export const setPerFile = (view, key, value) => store.set(`${key}:${view.title}`, value);

/** A baseline in the choices: its name, or in the global view its key (the same name exists in every stream). */
export const baselineKey = (baseline) => baseline.key || baseline.name;

/** The stream of a baseline in the global view ("0", "1"…, two streams may have the same name), "" otherwise. */
export const baselineGroup = (baseline) => (baseline.key ? baseline.key.slice(0, baseline.key.indexOf(":")) : "");

/** The groups of the baselines in their order: [""] outside the global view. */
export const baselineStreams = (view) => [...new Set(view.baselines.map(baselineGroup))];

/** The latest weekly baseline (otherwise the latest one) of the file, or of each stream in the global view. */
export function defaultBaselines(view) {
  return baselineStreams(view).flatMap((group) => {
    const own = view.baselines.filter((b) => baselineGroup(b) === group);
    const weekly = own.filter((b) => b.name.startsWith("Week ")).slice(-1);
    return (weekly.length ? weekly : own.slice(-1)).map(baselineKey);
  });
}

/** The baselines chosen for the file (keys), the default ones if none of those saved exists any more. */
export function chosenBaselines(view) {
  const saved = perFile(view, "baselines", null);
  const keys = new Set(view.baselines.map(baselineKey));
  const found = (saved || []).filter((key) => keys.has(key));
  return saved === null || (saved.length && !found.length) ? defaultBaselines(view) : found;
}

/** The chosen baselines a task is compared with: in the global view those of its stream (they hold its tasks). */
export const baselinesOf = (task, chosen) => chosen.filter((b) => !b.key || b.tasks[task.id] !== undefined);

/** The index of the global tab, every stream of the page together (`services/global_view.py`): the last tab. */
export const GLOBAL = "all";
export const GLOBAL_TAB = {
  index: GLOBAL, label: "All streams", slug: null, version: "", file: "Every stream of this page, with all the resources",
  global: true, can_pull: true, can_push: false, editable: false,
};
/** What a tab holds: a file of the folder, or a stream. */
export const itemWord = () => (state.folder ? "file" : "stream");
export const activeTab = () => state.tabs.find((tab) => tab.index === state.active);
export const tabIndex = (text) => (text === GLOBAL ? GLOBAL : Number(text));

/** Whether the tab shows the latest version of a stream: its column layout is the one of the `.gan`. */
export const layoutInFile = () => Boolean(activeTab()?.editable);

/** Collapsed at first in the global view: the tasks with sub-tasks, so only epics, stories and tasks show. */
export function defaultCollapsed(view) {
  if (!activeTab()?.global) return [];
  const parents = new Set(view.tasks.filter((task) => task.kind === "subtask" && task.parent !== null).map((task) => task.parent));
  return [...parents];
}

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

/** The tasks with tasks below them: the branches of the task tree. */
export const parentIds = (tasks) => [...new Set(tasks.filter((task) => task.parent !== null).map((task) => task.parent))];

/** Collapses or expands every branch of the tree shown: the tasks with children, or every person in Resources. */
export function setAllCollapsed(view, collapse) {
  if (modeOf(view) === "resources") setPerFile(view, "rexpanded", collapse ? [] : view.resources.map((r) => `r:${r.id}`));
  else setPerFile(view, "collapsed", collapse ? parentIds(view.tasks) : []);
}
