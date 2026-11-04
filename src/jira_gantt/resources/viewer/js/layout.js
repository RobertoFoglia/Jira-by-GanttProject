// The column layout of the task table: order, widths and visible columns. For the latest version of a stream it is
// saved into the `.gan` by the server (as GanttProject does when it saves); for an older version it stays a browser
// preference, because history is never changed.

import { $, esc } from "./util.js";
import { TOKEN, columnsOf, layoutInFile, setPerFile, state } from "./state.js";
import { loadView, render } from "./app.js";

/** `shown`: the visible columns `[{id, width}]` in their new order. */
export async function saveLayout(view, shown) {
  const index = state.active;
  if (!layoutInFile()) {
    setPerFile(view, "columns", shown.map((c) => c.id));
    setPerFile(view, "widths", Object.fromEntries(shown.map((c) => [c.id, c.width])));
    render({ keepScroll: true });
    return;
  }
  const previous = view.columns;
  state.quietUntil = Date.now() + 3000;
  view.columns = arrange(view.columns, shown);  // drawn at once, saved behind
  render({ keepScroll: true });
  flash("meta", "Saving the columns in the .gan…");
  try {
    const response = await fetch(`/api/gantts/${index}/columns`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Viewer-Token": TOKEN },
      body: JSON.stringify({ revision: view.revision, columns: shown }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || response.statusText);
    view.revision = data.revision;  // a following change, before the refresh, is not taken for a stale page
    flash("ok", data.open_in_ganttproject
      ? "Columns saved in the .gan: reopen it in GanttProject (Project → Open), or its next save puts the old ones back"
      : "Columns saved in the .gan");
  } catch (error) {
    view.columns = previous;
    render({ keepScroll: true });
    flash("", "");
    const outcome = $("outcome");
    outcome.className = "outcome show";
    outcome.innerHTML = `<button class="btn close" id="closeOutcome" aria-label="Close">✕</button><h2 class="bad">Columns not saved</h2>${esc(error.message)}`;
    $("closeOutcome").onclick = () => { outcome.className = "outcome"; };
    loadView(index);
  }
}

/** The visible columns of the current layout with one change applied. */
export function currentShown(view) {
  return columnsOf(view).filter((c) => c.shown).map((c) => ({ id: c.id, width: c.width }));
}

function arrange(columns, shown) {
  const byId = new Map(columns.map((c) => [c.id, c]));
  const visible = shown.map((s) => ({ ...byId.get(s.id), width: s.width, visible: true }));
  const ids = new Set(shown.map((s) => s.id));
  return [...visible, ...columns.filter((c) => !ids.has(c.id)).map((c) => ({ ...c, visible: false }))];
}

function flash(kind, text) {
  const element = $("flash");
  if (element) { element.className = kind; element.textContent = text; }
}
