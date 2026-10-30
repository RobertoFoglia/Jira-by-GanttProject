// The state of the page and what is derived from a view: columns, baselines, visible tasks.

import { store } from "./util.js";

export const TOKEN = document.querySelector('meta[name="viewer-token"]').content;
export const SHOWN = 15, MAX_BASELINES = 4, MIN_COL = 40;
export const ZOOMS = { fit: null, day: 30, week: 12, month: 4 };
export const state = {
  tabs: [], active: 0, views: {}, updated: new Set(), selected: null,
  zoom: store.get("zoom", "day"), theme: store.get("theme", "auto"),
};
export const perFile = (view, key, fallback) => store.get(`${key}:${view.title}`, fallback);
export const setPerFile = (view, key, value) => store.set(`${key}:${view.title}`, value);

export function defaultBaselines(view) {
  const names = view.baselines.map((b) => b.name);
  const weekly = names.filter((n) => n.startsWith("Week ")).slice(-1);
  return weekly.length ? weekly : names.slice(-1);
}

export function columnsOf(view) {
  const chosen = perFile(view, "columns", null);
  const widths = perFile(view, "widths", {});
  return view.columns.map((c) => ({ ...c, width: widths[c.id] || c.width, shown: chosen ? chosen.includes(c.id) : c.visible }));
}
export const NUMERIC = new Set(["tpd6", "tpd7", "tpd10"]);

export const barText = (task) => `${task.key || task.name.slice(0, 16)}  ${task.complete}%`;

/** "tasks" or "resources": the chart shown for this file. */
export const modeOf = (view) => perFile(view, "mode", "tasks");
