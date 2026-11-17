// The OPEN, PULL, PUSH and EDIT buttons: a stream added to the page, the same pull and push as the CLI, and a
// GanttProject instance, run by the server.

import { $, esc } from "./util.js";
import { GLOBAL, SHOWN, TOKEN, activeTab, perFile, setPerFile, state } from "./state.js";
import { loadTabs, loadView, select, staleGlobal } from "./app.js";

// Both answer with what the CLI prints: it is shown as it is, in the outcome panel, with a button to copy it.

/** Reads Jira and adds a new version of the stream; changes not yet pushed stop it, the merge is offered. */
export async function pull(merge, index = state.active) {
  busy("pull", "Pulling…");
  showOutcome('<span class="meta"><span class="spinner" aria-hidden="true"></span> Reading Jira and building the new version…</span>');
  try {
    const { response, data } = await post(`/api/gantts/${index}/pull`, { merge });
    if (response.ok) showOutput("Pull done", "ok", data.output, "Reopen the file in GanttProject (Project → Open) to plan on the new version.");
    else if (data.can_merge) showUnpushed(data);
    else showError("Pull not done", data.error);
  } catch (error) {
    showError("Pull not done", error.message);
  }
  await loadTabs();
  await loadView(index);
  staleGlobal();
}

/** The global tab: every stream of the page pulled, one after the other; one that stops does not stop the others. */
export async function pullAll() {
  const streams = state.tabs.filter((tab) => !tab.global && tab.can_pull);
  const done = [], stopped = [];
  let output = "";
  for (const [n, tab] of streams.entries()) {
    busy("pull", `Pulling ${n + 1}/${streams.length}…`);
    showOutcome(`<span class="meta"><span class="spinner" aria-hidden="true"></span> Reading Jira for ${esc(tab.slug)} (${n + 1} of ${streams.length})…</span>`);
    let text;
    try {
      const { response, data } = await post(`/api/gantts/${tab.index}/pull`, { merge: false });
      if (response.ok) { done.push(tab); text = data.output; }
      else { stopped.push(tab); text = `Pull not done: ${data.error}` + (data.changes?.length ? `\n  ${data.changes.join("\n  ")}` : ""); }
    } catch (error) {
      stopped.push(tab);
      text = `Pull not done: ${error.message}`;
    }
    output += `=== ${tab.slug} ===\n${text.trimEnd()}\n\n`;
    delete state.views[tab.index];
  }
  idle();
  await loadTabs();
  const title = `Pull of ${streams.length} stream${streams.length === 1 ? "" : "s"}: ${done.length} done${stopped.length ? `, ${stopped.length} not done` : ""}`;
  const extra = stopped.length ? `<div class="warn">Not done: ${stopped.map((tab) => `<button class="link" data-tab="${tab.index}">${esc(tab.slug)}</button>`).join(", ")}. Open its tab to push or merge.</div>` : "";
  showOutput(title, stopped.length ? "warn" : "ok", output, "Reopen the files in GanttProject (Project → Open) to plan on the new versions.", extra);
  for (const link of $("outcome").querySelectorAll("[data-tab]")) link.onclick = () => select(Number(link.dataset.tab));
  await loadView(GLOBAL);
}

/** The streams of the streams folder, and whether each is already in the page. */
export async function listStreams() {
  const response = await fetch("/api/streams", { cache: "no-store" });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || response.statusText);
  return data;
}

/** Adds a stream to the page as a new tab (or shows its tab, if it is already there), and to the global view. */
export async function openStream(slug) {
  try {
    const { response, data } = await post("/api/open", { slug });
    if (!response.ok && data.index === undefined) return showError("Stream not opened", data.error);
    await loadTabs();
    staleGlobal();
    select(data.index);
  } catch (error) {
    showError("Stream not opened", error.message);
  }
}

/** The × of a baseline: deleted from the latest version of the stream, after a confirmation. */
export async function deleteBaseline(name) {
  const index = state.active, view = state.views[index];
  if (!confirm(`Delete the baseline "${name}" from the latest version of ${view.title}? The older versions keep it.`)) return;
  try {
    state.quietUntil = Date.now() + 3000;
    const { response, data } = await post(`/api/gantts/${index}/delete-baseline`, { revision: view.revision, name });
    if (!response.ok) return showError("Baseline not deleted", data.error);
    view.revision = data.revision;
    setPerFile(view, "baselines", perFile(view, "baselines", null)?.filter((key) => key !== name) ?? null);
    const flash = $("flash");
    if (flash) {
      flash.className = "ok";
      flash.textContent = data.open_in_ganttproject
        ? `Baseline "${name}" deleted: reopen the file in GanttProject (Project → Open), or its next save puts it back`
        : `Baseline "${name}" deleted from the .gan`;
    }
  } catch (error) {
    showError("Baseline not deleted", error.message);
  }
  await loadView(index);
}

/** The push in two steps: the preview (nothing written), then, confirmed, the writing of that same preview. */
export async function pushPreview() {
  const index = state.active;
  busy("push", "Preview…");
  showOutcome('<span class="meta"><span class="spinner" aria-hidden="true"></span> Reading Jira for the preview of the push: nothing is written…</span>');
  try {
    const { response, data } = await post(`/api/gantts/${index}/push`, { apply: false });
    if (!response.ok) showError("Push preview not done", data.error);
    else if (!data.issues) showOutput("Push preview: nothing to write", "ok", data.output);
    else {
      const attention = data.points ? `<div class="warn"><strong>${data.points} points of attention</strong> listed below: check them before writing.</div>` : "";
      showOutput(`Push preview: ${data.issues} issues to write`, data.points ? "warn" : "ok", data.output,
        "Nothing written yet: check the preview below.", attention + `<div class="actions"><button class="btn danger" id="applyPush">Write ${data.issues} issues to Jira…</button></div>`);
      $("applyPush").onclick = () => applyPush(index, data);
    }
  } catch (error) {
    showError("Push preview not done", error.message);
  }
  idle();
}

async function applyPush(index, preview) {
  const question = `Write ${preview.issues} issues to Jira?`;
  if (!confirm(preview.points ? `${preview.points} points of attention listed in the preview. Push anyway? ${question}` : question)) return;
  busy("push", "Pushing…");
  showOutcome('<span class="meta"><span class="spinner" aria-hidden="true"></span> Writing to Jira…</span>');
  try {
    const { response, data } = await post(`/api/gantts/${index}/push`, { apply: true });
    if (!response.ok) showError("Push not done", data.error);
    else showOutput(data.ok ? "Push done" : "Push done with errors", data.ok ? "ok" : "bad", data.output);
  } catch (error) {
    showError("Push not done", error.message);
  }
  idle();
}

async function post(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Viewer-Token": TOKEN },
    body: JSON.stringify(body),
  });
  return { response, data: await response.json() };
}

/** While a pull or a push runs, both buttons wait: the server runs one at a time. */
function busy(id, label) {
  for (const other of ["openButton", "pull", "push"]) { const b = $(other); if (b) b.disabled = true; }
  const button = $(id);
  if (button) button.innerHTML = `<span class="spinner" aria-hidden="true"></span> ${label}`;
}
function idle() {
  const pullButton = $("pull"), pushButton = $("push");
  if ($("openButton")) $("openButton").disabled = false;
  if (pullButton) { pullButton.disabled = false; pullButton.textContent = "PULL"; }
  if (pushButton) { pushButton.disabled = false; pushButton.textContent = "PUSH"; }
}

const closeButton = () => '<button class="btn close" id="closeOutcome" aria-label="Close">✕</button>';

function showOutcome(html) {
  const outcome = $("outcome");
  outcome.className = "outcome show";
  outcome.innerHTML = html;
  const close = $("closeOutcome");
  if (close) close.onclick = () => { outcome.className = "outcome"; };
}

/** The output of a command, as the terminal shows it. */
function showOutput(title, tone, output, note = "", extra = "") {
  showOutcome(closeButton() +
    `<div class="outcome-head"><h2 class="${tone}">${esc(title)}</h2><button class="btn small" id="copyOutput">Copy</button></div>` +
    (note ? `<div class="meta">${esc(note)}</div>` : "") + extra +  // the decision first, the output below it
    `<pre class="console" tabindex="0" aria-label="Output of the command">${esc(output.trimEnd())}</pre>`);
  $("copyOutput").onclick = async () => {
    try { await navigator.clipboard.writeText(output); $("copyOutput").textContent = "Copied"; } catch { $("copyOutput").textContent = "Copy failed"; }
  };
}

function list(rows, format) {
  if (!rows.length) return "";
  const shown = rows.slice(0, SHOWN).map((row) => `<li>${format(row)}</li>`).join("");
  return `<ul>${shown}${rows.length > SHOWN ? `<li>… and ${rows.length - SHOWN} more</li>` : ""}</ul>`;
}

function showUnpushed(data) {
  const canPush = activeTab()?.can_push;
  showOutcome(closeButton() + '<h2 class="warn">The latest .gan has planning changes not yet pushed to Jira</h2>' +
    list(data.changes, (change) => esc(change)) +
    "<div>Push them first, or pull keeping them in the new version.</div>" +
    `<div class="actions">${canPush ? '<button class="btn" id="pushFirst">Push them first (preview)</button>' : ""}<button class="btn" id="merge">Pull keeping my changes (merge)</button></div>`);
  $("merge").onclick = () => { if (confirm("Pull from Jira and keep the changes not yet pushed in the new version?")) pull(true); };
  $("pushFirst")?.addEventListener("click", () => pushPreview());
}

/** Opens the file of the tab in a new GanttProject instance; asks before opening a second one on the same file. */
export async function editInGanttProject(again) {
  const tab = activeTab();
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
  showOutcome(closeButton() + `<h2 class="bad">${esc(title)}</h2>${esc(message)}`);
}
