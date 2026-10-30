// The table on the left, for tasks or resources: columns, collapsible tree, sorting on the headers (Shift+click for
// more columns), a filter field per column, resizable columns.

import { $, esc } from "./util.js";
import { MIN_COL, perFile, setPerFile, state } from "./state.js";
import { parseFilter } from "./rows.js";

const NUMERIC_KINDS = new Set(["int", "double", "percent"]);
let filterTimer;

/**
 * `items`: `[{ row, context }]` in display order; a row has `id`, `level`, `summary`, `values`, `name`.
 * `options`: `view`, `columns`, `nameColumn`, `keyColumn`, `collapsed` (Set), `filtering`, `sort` ([{id, dir}]),
 * `filters` ({id: text}), `keys` (per-file storage keys: widths), `onToggle(id)`, `onSort(keys)`, `onFilter(filters)`.
 */
export function renderTable(items, options) {
  const { columns, nameColumn, keyColumn, collapsed, sort, filters } = options;
  const focus = document.activeElement?.closest?.("#tableHead .filter") ? {
    col: document.activeElement.dataset.col, at: document.activeElement.selectionStart,
  } : null;

  const head = columns.map((c) => {
    const position = sort.findIndex((key) => key.id === c.id);
    const key = sort[position];
    const arrow = key ? `<span class="sort" aria-hidden="true">${key.dir > 0 ? "▲" : "▼"}${sort.length > 1 ? position + 1 : ""}</span>` : "";
    const aria = key ? (key.dir > 0 ? "ascending" : "descending") : "none";
    return `<div class="th${key ? " sorted" : ""}" role="columnheader" aria-sort="${aria}" tabindex="0" data-col="${esc(c.id)}" style="width:${c.width}px" title="${esc(c.name)} — click to sort, Shift+click to add a column">` +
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
          ? `<button class="caret" data-toggle="${esc(row.id)}" aria-expanded="${open}" aria-label="${open ? "Collapse" : "Expand"} ${esc(row.name)}">${open ? "▾" : "▸"}</button>`
          : '<span class="caret none"></span>';
        return `<div class="td name" style="width:${c.width}px;padding-left:${4 + row.level * 16}px">${caret}<div class="scroll" title="${esc(value)}"><span class="label">${esc(value)}</span></div></div>`;
      }
      if (c.id === "tpd14" && value) return `<div class="td" style="width:${c.width}px"><span class="swatch" style="background:${esc(value)}"></span><span class="text">${esc(value)}</span></div>`;
      const kind = c.id === keyColumn ? " key" : NUMERIC_KINDS.has(c.kind) ? " num" : "";
      const text = c.id === "tpd15" ? value.split("\n")[0] : value;
      return `<div class="td${kind}" style="width:${c.width}px" title="${esc(value)}"><span class="text">${esc(text)}</span></div>`;
    }).join("");
    const classes = ["trow", row.summary ? "summary" : "", context ? "context" : "", String(state.selected) === String(row.id) ? "selected" : ""];
    return `<div class="${classes.filter(Boolean).join(" ")}" data-row="${i}" data-id="${esc(row.id)}">${cells}</div>`;
  }).join("");
  $("tableBody").innerHTML = items.length
    ? `<div class="tbody">${body}<div style="height:24px"></div></div>`
    : `<div class="state">${options.filtering ? "No row matches the filters." : "Nothing to show."}</div>`;

  for (const caret of $("tableBody").querySelectorAll("[data-toggle]")) {
    caret.onclick = (event) => { event.stopPropagation(); options.onToggle(caret.dataset.toggle); };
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
  for (const handle of $("tableHead").querySelectorAll(".resize")) bindColumnResize(options.view, options.keys.widths, handle);
  if (focus) {  // typing in a filter re-renders the table: keep the cursor where it was
    const input = $("tableHead").querySelector(`.filter[data-col="${CSS.escape(focus.col)}"]`);
    if (input) { input.focus(); input.setSelectionRange(focus.at, focus.at); }
  }
}

/** Click: ascending → descending → none on that column only; Shift+click: the same, keeping the other columns. */
export function nextSort(sort, id, add) {
  const current = sort.find((key) => key.id === id);
  const next = !current ? 1 : current.dir > 0 ? -1 : 0;
  const others = add ? sort.filter((key) => key.id !== id) : [];
  if (!next) return others;
  return add && current ? sort.map((key) => (key.id === id ? { id, dir: next } : key)) : [...others, { id, dir: next }];
}

function bindColumnResize(view, storageKey, handle) {
  handle.onpointerdown = (event) => {
    event.preventDefault();
    event.stopPropagation();
    const th = handle.parentElement, start = event.clientX, width = th.offsetWidth, id = handle.dataset.col;
    const position = [...th.parentElement.children].indexOf(th) + 1;
    handle.classList.add("dragging");
    handle.setPointerCapture(event.pointerId);
    const cells = [th, $("tableHead").querySelector(`.tfilters > .tf:nth-child(${position})`),
      ...$("tableBody").querySelectorAll(`.trow > .td:nth-child(${position})`)].filter(Boolean);
    handle.onpointermove = (move) => { const w = Math.max(MIN_COL, width + move.clientX - start); for (const cell of cells) cell.style.width = w + "px"; };
    handle.onpointerup = (up) => {
      handle.onpointermove = handle.onpointerup = null;
      handle.classList.remove("dragging");
      const widths = perFile(view, storageKey, {});
      widths[id] = Math.max(MIN_COL, width + up.clientX - start);
      setPerFile(view, storageKey, widths);
    };
  };
  handle.onclick = (event) => event.stopPropagation();  // resizing never sorts
}
