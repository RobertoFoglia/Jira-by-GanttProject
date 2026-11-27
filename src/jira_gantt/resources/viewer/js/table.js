// The table on the left, for tasks or resources: columns, collapsible tree, sorting on the headers (Shift+click for
// more columns), a filter field per column, resizable columns.

import { $, esc } from "./util.js";
import { MIN_COL, perFile, setPerFile, state } from "./state.js";
import { parseFilter } from "./rows.js";

let dragged = null;  // the column being moved

const NUMERIC_KINDS = new Set(["int", "double", "percent"]);
let filterTimer;

/**
 * `items`: `[{ row, context }]` in display order; a row has `id`, `level`, `summary`, `values`, `name`.
 * `options`: `view`, `columns`, `nameColumn`, `keyColumn`, `collapsed` (Set), `filtering`, `sort` ([{id, dir}]),
 * `filters` ({id: text}), `empty` (text without rows, optional), `keys` (per-file storage keys: widths), `onToggle(id)`, `onSort(keys)`, `onFilter(filters)`,
 * and optionally `onReorder(ids)` (headers can be dragged, or moved with Alt+←/→) and `onResize(id, width)`.
 */
export function renderTable(items, options) {
  const { columns, nameColumn, keyColumn, collapsed, sort, filters } = options;
  const active = document.activeElement;
  const focus = active?.closest?.("#tableHead .filter") ? { col: active.dataset.col, at: active.selectionStart } : null;
  const header = active?.closest?.("#tableHead .th")?.dataset.col;  // a redraw keeps the keyboard where it was

  const head = columns.map((c) => {
    const position = sort.findIndex((key) => key.id === c.id);
    const key = sort[position];
    const arrow = key ? `<span class="sort" aria-hidden="true">${key.dir > 0 ? "▲" : "▼"}${sort.length > 1 ? position + 1 : ""}</span>` : "";
    const aria = key ? (key.dir > 0 ? "ascending" : "descending") : "none";
    const move = options.onReorder ? " · drag (or Alt+←/→) to move it" : "";
    return `<div class="th${key ? " sorted" : ""}" role="columnheader" aria-sort="${aria}" tabindex="0" data-col="${esc(c.id)}"${options.onReorder ? ' draggable="true"' : ""} style="width:${c.width}px" title="${esc(c.name)} — click to sort, Shift+click to add a column${move}">` +
      `<span class="th-label">${esc(c.name)}</span>${arrow}<span class="resize" data-col="${esc(c.id)}" aria-hidden="true"></span></div>`;
  }).join("");
  const inputs = columns.map((c) => {
    const text = filters[c.id] || "";
    const parsed = parseFilter(c.kind, text);
    const hint = c.kind === "date" ? "2026-10, >=2026-10-26, a..b" : NUMERIC_KINDS.has(c.kind) ? ">5, <=3, 2..5" : "contains, =exact, !not";
    return `<div class="tf" style="width:${c.width}px"><input class="filter${parsed?.invalid ? " invalid" : ""}" data-col="${esc(c.id)}" value="${esc(text)}" placeholder="Filter" title="${esc(hint)}" aria-label="Filter ${esc(c.name)}" aria-invalid="${Boolean(parsed?.invalid)}" spellcheck="false" autocomplete="off"></div>`;
  }).join("");
  $("tableHead").innerHTML = `<div class="thead">${head}</div><div class="tfilters">${inputs}</div>`;

  const body = items.map(({ row, context }, i) => {
    const cells = columns.map((c) => {
      const value = row.values[c.id] ?? "";
      if (c.id === nameColumn) {
        const open = !collapsed.has(row.id);
        const caret = row.summary && !options.filtering
          ? `<button class="caret" data-toggle="${esc(row.id)}" aria-expanded="${open}" aria-label="${open ? "Collapse" : "Expand"} ${esc(row.name)}" title="Alt+click: the whole branch">${open ? "▾" : "▸"}</button>`
          : '<span class="caret none"></span>';
        // flagged on Jira: a red flag before the name, the row and the bar keep their status color
        const flag = row.flag ? `<span class="flag" role="img" aria-label="Flagged" title="${esc(row.flag)}">⚑</span>` : "";
        return `<div class="td name" style="width:${c.width}px;padding-left:${4 + row.level * 16}px">${caret}${typeIcon(row)}${flag}<div class="scroll" title="${esc(row.schedule ? `${value} — ${row.schedule}` : value)}"><span class="label">${esc(value)}</span></div></div>`;
      }
      if (c.id === "tpd14" && value) return `<div class="td" style="width:${c.width}px"><span class="swatch" style="background:${esc(value)}"></span><span class="text">${esc(value)}</span></div>`;
      const text = c.id === "tpd15" ? value.split("\n")[0] : value;
      if (c.id === keyColumn) {  // the Jira ID shows the bar color: red or orange when blocked, late or behind
        const bar = hexOf(row.color ?? row.task?.color);
        const alert = bar && bar.toLowerCase() !== (toneOf(row) || "").toLowerCase();
        return `<div class="td key${alert ? " alert" : ""}" style="width:${c.width}px${alert ? `;--alert:${bar}` : ""}" title="${esc(value)}"><span class="text">${esc(text)}</span></div>`;
      }
      const kind = NUMERIC_KINDS.has(c.kind) ? " num" : "";
      return `<div class="td${kind}" style="width:${c.width}px" title="${esc(value)}"><span class="text">${esc(text)}</span></div>`;
    }).join("");
    const tone = toneOf(row);
    const classes = ["trow", row.summary ? "summary" : "", context ? "context" : "", tone ? "toned" : "", String(state.selected) === String(row.id) ? "selected" : ""];
    return `<div class="${classes.filter(Boolean).join(" ")}" data-row="${i}" data-id="${esc(row.id)}"${tone ? ` style="--tone:${tone}"` : ""}>${cells}</div>`;
  }).join("");
  $("tableBody").innerHTML = items.length
    ? `<div class="tbody">${body}<div style="height:24px"></div></div>`
    : `<div class="state">${options.empty || (options.filtering ? "No row matches the filters." : "Nothing to show.")}</div>`;

  for (const caret of $("tableBody").querySelectorAll("[data-toggle]")) {
    // Alt+click: the whole branch below it too
    caret.onclick = (event) => { event.stopPropagation(); options.onToggle(caret.dataset.toggle, event.altKey); };
  }
  for (const th of $("tableHead").querySelectorAll(".th")) {
    const sortBy = (event) => {
      if (event.target.classList.contains("resize")) return;
      options.onSort(nextSort(sort, th.dataset.col, event.shiftKey));
    };
    th.addEventListener("click", sortBy);
    th.addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); sortBy(event); } });
  }
  // every field at once: two filters changed within the debounce are both kept
  const current = () => ({ ...filters, ...Object.fromEntries([...$("tableHead").querySelectorAll(".filter")].map((i) => [i.dataset.col, i.value])) });
  for (const input of $("tableHead").querySelectorAll(".filter")) {
    input.addEventListener("input", () => {
      clearTimeout(filterTimer);
      filterTimer = setTimeout(() => options.onFilter(current()), 150);
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && input.value) { event.stopPropagation(); clearTimeout(filterTimer); input.value = ""; options.onFilter(current()); }
    });
    input.addEventListener("click", (event) => event.stopPropagation());
  }
  for (const handle of $("tableHead").querySelectorAll(".resize")) bindColumnResize(options, handle);
  if (options.onReorder) bindReorder(columns.map((c) => c.id), options.onReorder);
  if (header) $("tableHead").querySelector(`.th[data-col="${CSS.escape(header)}"]`)?.focus({ preventScroll: true });
  if (focus) {  // typing in a filter re-renders the table: keep the cursor where it was
    const input = $("tableHead").querySelector(`.filter[data-col="${CSS.escape(focus.col)}"]`);
    if (input) { input.focus(); input.setSelectionRange(focus.at, focus.at); }
  }
}

// Jira issue types: own simple glyphs in the usual Jira colors (16px, a white sign on a rounded square)
const TYPE_ICONS = {
  epic: ["#904EE2", '<path d="M9 3 5 9h3l-1 4 4-6H8l1-4Z" fill="#fff"/>'],  // lightning
  story: ["#63BA3C", '<path d="M5.5 4h5v8L8 10l-2.5 2Z" fill="#fff"/>'],  // bookmark
  task: ["#4BADE8", '<path d="m5 8.2 2 2 4-4.4" fill="none" stroke="#fff" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>'],  // check
  subtask: ["#4BADE8", '<rect x="4.5" y="4.5" width="4" height="4" fill="none" stroke="#fff" stroke-width="1.3"/><rect x="7.5" y="7.5" width="4" height="4" fill="#fff"/>'],
  bug: ["#E5493A", '<circle cx="8" cy="8" r="3" fill="#fff"/>'],
  stream: ["#546E7A", '<path d="M4 5h6M6 8h6M4 11h5" stroke="#fff" stroke-width="1.6" stroke-linecap="round"/>'],  // a stream in the global view
};

function typeIcon(row) {
  const icon = TYPE_ICONS[row.kind];
  if (!icon) return '<span class="type-icon none"></span>';
  const type = row.type_name || row.kind;
  return `<svg class="type-icon" viewBox="0 0 16 16" width="16" height="16" role="img" aria-label="${esc(type)}"><title>${esc(type)}</title><rect width="16" height="16" rx="3" fill="${icon[0]}"/>${icon[1]}</svg>`;
}

/** The status color of a row: the color of its bar without the alerts (red and orange stay on the bar and the
 * Jira ID), so the status always shows. Only a plain hex color is used. */
function toneOf(row) {
  const task = row.task ?? row;
  return hexOf(task.status_color || task.color);
}

const hexOf = (color) => (/^#[0-9a-f]{6}$/i.test(color ?? "") ? color : null);

/** Click: ascending → descending → none on that column only; Shift+click: the same, keeping the other columns. */
export function nextSort(sort, id, add) {
  const current = sort.find((key) => key.id === id);
  const next = !current ? 1 : current.dir > 0 ? -1 : 0;
  const others = add ? sort.filter((key) => key.id !== id) : [];
  if (!next) return others;
  return add && current ? sort.map((key) => (key.id === id ? { id, dir: next } : key)) : [...others, { id, dir: next }];
}

/** Drag a header onto another one (before or after it, by the half it is dropped on); Alt+←/→ on a focused one. */
function bindReorder(ids, onReorder) {
  const clear = () => document.querySelectorAll(".th.drop-before, .th.drop-after").forEach((e) => e.classList.remove("drop-before", "drop-after"));
  const moved = (id, target, after) => {
    const rest = ids.filter((i) => i !== id);
    const at = rest.indexOf(target) + (after ? 1 : 0);
    return [...rest.slice(0, at), id, ...rest.slice(at)];
  };
  for (const th of $("tableHead").querySelectorAll(".th")) {
    const id = th.dataset.col;
    th.addEventListener("dragstart", (event) => {
      if (th.dataset.resizing) { event.preventDefault(); return; }  // the border was grabbed: resize, do not move
      dragged = id;
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", id);
      th.classList.add("moving");
    });
    th.addEventListener("dragend", () => { dragged = null; th.classList.remove("moving"); clear(); });
    th.addEventListener("dragover", (event) => {
      if (!dragged || dragged === id) return;
      event.preventDefault();
      const box = th.getBoundingClientRect(), after = event.clientX > box.left + box.width / 2;
      clear();
      th.classList.add(after ? "drop-after" : "drop-before");
    });
    th.addEventListener("dragleave", () => th.classList.remove("drop-before", "drop-after"));
    th.addEventListener("drop", (event) => {
      event.preventDefault();
      const source = dragged || event.dataTransfer.getData("text/plain");
      const after = th.classList.contains("drop-after");
      clear();
      const next = source && source !== id ? moved(source, id, after) : ids;
      if (next.join() !== ids.join()) onReorder(next);  // dropped where it was: nothing to save
    });
    th.addEventListener("keydown", (event) => {
      if (!event.altKey || (event.key !== "ArrowLeft" && event.key !== "ArrowRight")) return;
      event.preventDefault();
      const at = ids.indexOf(id), to = at + (event.key === "ArrowRight" ? 1 : -1);
      if (to < 0 || to >= ids.length) return;
      const next = [...ids];
      [next[at], next[to]] = [next[to], next[at]];
      onReorder(next);
      requestAnimationFrame(() => $("tableHead").querySelector(`.th[data-col="${CSS.escape(id)}"]`)?.focus());
    });
  }
}

function bindColumnResize(options, handle) {
  const { view } = options, storageKey = options.keys.widths, header = handle.parentElement;
  // over the border the header is not draggable, so grabbing it never starts moving the column
  const movable = (on) => { if (options.onReorder && !header.dataset.resizing) header.draggable = on; };
  handle.addEventListener("pointerenter", () => movable(false));
  handle.addEventListener("pointerleave", () => movable(true));
  handle.onpointerdown = (event) => {
    event.preventDefault();
    event.stopPropagation();
    const th = handle.parentElement, start = event.clientX, width = th.offsetWidth, id = handle.dataset.col;
    th.dataset.resizing = "1";  // resizing is not moving
    const position = [...th.parentElement.children].indexOf(th) + 1;
    handle.classList.add("dragging");
    handle.setPointerCapture(event.pointerId);
    const cells = [th, $("tableHead").querySelector(`.tfilters > .tf:nth-child(${position})`),
      ...$("tableBody").querySelectorAll(`.trow > .td:nth-child(${position})`)].filter(Boolean);
    handle.onpointermove = (move) => { const w = Math.max(MIN_COL, width + move.clientX - start); for (const cell of cells) cell.style.width = w + "px"; };
    handle.onpointerup = (up) => {
      handle.onpointermove = handle.onpointerup = null;
      handle.classList.remove("dragging");
      delete th.dataset.resizing;
      movable(true);
      const newWidth = Math.max(MIN_COL, width + up.clientX - start);
      if (newWidth === width) return;
      if (options.onResize) { options.onResize(id, newWidth); return; }
      const widths = perFile(view, storageKey, {});
      widths[id] = newWidth;
      setPerFile(view, storageKey, widths);
    };
  };
  handle.onclick = (event) => event.stopPropagation();  // resizing never sorts
}
