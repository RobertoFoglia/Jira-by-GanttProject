// The PULL and EDIT buttons: the same pull as the CLI and a GanttProject instance, run by the server.

import { $, esc } from "./util.js";
import { SHOWN, TOKEN, state } from "./state.js";
import { loadTabs, loadView } from "./app.js";

export async function pull(merge) {
  const index = state.active, outcome = $("outcome");
  const button = $("pull");
  if (button) { button.disabled = true; button.innerHTML = '<span class="spinner" aria-hidden="true"></span> Pulling…'; }
  outcome.className = "outcome show";
  outcome.innerHTML = '<span class="meta">Reading Jira and building the new version…</span>';
  try {
    const response = await fetch(`/api/gantts/${index}/pull`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Viewer-Token": TOKEN },
      body: JSON.stringify({ merge }),
    });
    const data = await response.json();
    if (response.ok) showPulled(data);
    else if (data.can_merge) showUnpushed(data);
    else outcome.innerHTML = closeButton() + `<h2 class="bad">Pull not done</h2>${esc(data.error)}`;
  } catch (error) {
    outcome.innerHTML = closeButton() + `<h2 class="bad">Pull not done</h2>${esc(error.message)}`;
  }
  bindClose();
  await loadTabs();
  await loadView(index);
}

const closeButton = () => '<button class="btn close" id="closeOutcome" aria-label="Close">✕</button>';
function bindClose() { const b = $("closeOutcome"); if (b) b.onclick = () => { $("outcome").className = "outcome"; }; }

function list(rows, format) {
  if (!rows.length) return "";
  const shown = rows.slice(0, SHOWN).map((row) => `<li>${format(row)}</li>`).join("");
  return `<ul>${shown}${rows.length > SHOWN ? `<li>… and ${rows.length - SHOWN} more, listed in the report</li>` : ""}</ul>`;
}

function showPulled(data) {
  const s = data.summary;
  let html = closeButton() + `<h2 class="ok">${esc(s.version)} built on ${esc(s.previous)}</h2>` +
    `<div>New: <strong>${s.added.length}</strong> · dates moved: <strong>${s.moved.length}</strong> · status changes: <strong>${s.status_changes.length}</strong> · renamed: <strong>${s.renamed.length}</strong> · gone: <strong>${s.gone.length}</strong> · Jira values not applied: <strong>${s.divergences.length}</strong> · baseline “${esc(s.baseline)}”</div>`;
  if (s.kept_changes.length) html += `<div class="warn">Kept in the .gan, not yet pushed: ${s.kept_changes.length}</div>`;
  if (s.red.length) html += `<div class="bad" style="margin-top:8px"><strong>To check: blocked or late (${s.red.length})</strong></div>` + list(s.red, ([status, key, name]) => `<strong>${esc(status)}</strong> ${esc(key)} — ${esc(name)}`);
  if (s.at_risk.length) html += `<div class="warn" style="margin-top:8px"><strong>At risk (${s.at_risk.length})</strong></div>` + list(s.at_risk, ([key, name, reasons]) => `${esc(key)} — ${esc(name)}: <span class="warn">${esc(reasons.join("; "))}</span>`);
  if (!s.red.length && !s.at_risk.length) html += '<div class="ok" style="margin-top:6px">No issue blocked, late or at risk.</div>';
  if (data.warning) html += `<div class="warn">${esc(data.warning)}</div>`;
  html += `<div style="margin-top:8px"><strong>Check the report:</strong> <code>${esc(data.report)}</code></div>` +
    '<div class="meta">Reopen the file in GanttProject (Project → Open) to plan on the new version.</div>';
  $("outcome").innerHTML = html;
}

function showUnpushed(data) {
  $("outcome").innerHTML = closeButton() + '<h2 class="warn">The latest .gan has planning changes not yet pushed to Jira</h2>' +
    list(data.changes, (change) => esc(change)) +
    '<div>Push them first from the terminal (<code>jira-gantt push</code>), or pull keeping them in the new version.</div>' +
    '<div style="margin-top:8px"><button class="btn" id="merge">Pull keeping my changes (merge)</button></div>';
  $("merge").onclick = () => { if (confirm("Pull from Jira and keep the changes not yet pushed in the new version?")) pull(true); };
}

/** Opens the file of the tab in a new GanttProject instance; asks before opening a second one on the same file. */
export async function editInGanttProject(again) {
  const tab = state.tabs[state.active];
  if (!tab?.editable) return;
  const flash = $("flash");
  if (flash) { flash.className = "meta"; flash.textContent = "Opening GanttProject…"; }
  try {
    const response = await fetch(`/api/gantts/${state.active}/edit`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Viewer-Token": TOKEN },
      body: JSON.stringify({ again }),
    });
    const data = await response.json();
    if (response.ok) {
      if (flash) { flash.className = "ok"; flash.textContent = "Opened in GanttProject: save there, this page follows"; }
      return;
    }
    if (flash) flash.textContent = "";
    if (data.can_repeat) {
      if (confirm(`${data.error}: open another window on the same file? Two windows on one file overwrite each other's saves.`)) editInGanttProject(true);
      return;
    }
    showError("GanttProject not opened", data.error);
  } catch (error) {
    showError("GanttProject not opened", error.message);
  }
}

function showError(title, message) {
  const outcome = $("outcome");
  outcome.className = "outcome show";
  outcome.innerHTML = closeButton() + `<h2 class="bad">${esc(title)}</h2>${esc(message)}`;
  bindClose();
}
