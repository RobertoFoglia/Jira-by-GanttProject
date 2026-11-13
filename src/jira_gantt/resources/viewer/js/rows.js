// Sorting and filtering of tree rows (tasks or resources), by column kind. Pure functions: no DOM here.
//
// A row has `id`, `parent` (id or null) and `values` (column id → text). Sorting orders the siblings under each
// parent, so the tree stays; filtering keeps the rows matching every filter, with their ancestors as context.

const fold = (text) => String(text ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
const NUMERIC = new Set(["int", "double", "percent"]);
const DATE = /^\d{4}(-\d{2}(-\d{2})?)?$/;

function toNumber(text) {
  const value = parseFloat(String(text ?? "").replace("%", "").replace(",", ".").trim());
  return Number.isFinite(value) ? value : null;
}

/** The value used to sort a cell; null for an empty cell (always last). */
export function sortValue(kind, text) {
  if (text === undefined || text === null || String(text).trim() === "") return null;
  if (NUMERIC.has(kind)) return toNumber(text);
  return kind === "date" ? String(text) : fold(text);
}

export function compareCells(kind, a, b) {
  const x = sortValue(kind, a), y = sortValue(kind, b);
  if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1;
  if (typeof x === "number" && typeof y === "number") return x - y;
  return String(x).localeCompare(String(y), undefined, { numeric: true });
}

/**
 * A filter typed by the user → `{ test(text) }`, `{ invalid: true }` or null (empty).
 * - text: contains (case and accents ignored); `=x` exactly x; `!x` does not contain x;
 * - numbers and %: `5`, `>5`, `>=5`, `<5`, `<=5`, `=5`, `2..5`;
 * - dates: `2026-10` (that month), `>=2026-10-26`, `2026-10-01..2026-10-31` (partial dates allowed).
 */
export function parseFilter(kind, raw) {
  const text = String(raw ?? "").trim();
  if (!text) return null;
  if (NUMERIC.has(kind)) return numberFilter(text);
  if (kind === "date") return dateFilter(text);
  if (text.startsWith("=")) { const wanted = fold(text.slice(1)); return { test: (v) => fold(v) === wanted }; }
  if (text.startsWith("!")) { const unwanted = fold(text.slice(1)); return { test: (v) => !fold(v).includes(unwanted) }; }
  const wanted = fold(text);
  return { test: (v) => fold(v).includes(wanted) };
}

function numberFilter(text) {
  const range = /^(-?[\d.,]*)\s*\.\.\s*(-?[\d.,]*)$/.exec(text);
  if (range) {
    const low = range[1] ? toNumber(range[1]) : -Infinity, high = range[2] ? toNumber(range[2]) : Infinity;
    if (low === null || high === null) return { invalid: true };
    return { test: (v) => { const n = toNumber(v); return n !== null && n >= low && n <= high; } };
  }
  const op = /^(>=|<=|>|<|=)?\s*(-?[\d.,]+%?)$/.exec(text);
  if (!op) return { invalid: true };
  const target = toNumber(op[2]);
  if (target === null) return { invalid: true };
  const check = { ">": (n) => n > target, ">=": (n) => n >= target, "<": (n) => n < target, "<=": (n) => n <= target }[op[1]] || ((n) => n === target);
  return { test: (v) => { const n = toNumber(v); return n !== null && check(n); } };
}

function dateFilter(text) {
  const range = /^([\d-]*)\s*\.\.\s*([\d-]*)$/.exec(text);
  if (range) {
    const [low, high] = [range[1], range[2]];
    if ((low && !DATE.test(low)) || (high && !DATE.test(high))) return { invalid: true };
    return { test: (v) => Boolean(v) && (!low || v.slice(0, low.length) >= low) && (!high || v.slice(0, high.length) <= high) };
  }
  const op = /^(>=|<=|>|<|=)?\s*([\d-]+)$/.exec(text);
  if (!op || !DATE.test(op[2])) return { invalid: true };
  const day = op[2];
  const part = (v) => String(v || "").slice(0, day.length);
  const check = { ">": (p) => p > day, ">=": (p) => p >= day, "<": (p) => p < day, "<=": (p) => p <= day }[op[1]] || ((p) => p === day);
  return { test: (v) => Boolean(v) && check(part(v)) };
}

/** The rows in tree order, the siblings under each parent sorted by the keys (`[{id, dir}]`, dir 1 or -1). */
export function orderTree(rows, keys, kinds) {
  const children = new Map();
  rows.forEach((row, index) => {
    const parent = row.parent ?? null;
    if (!children.has(parent)) children.set(parent, []);
    children.get(parent).push({ row, index });
  });
  const compare = (a, b) => {
    for (const { id, dir } of keys) {
      const result = compareCells(kinds[id] || "text", a.row.values[id], b.row.values[id]);
      if (result) return result * dir;
    }
    return a.index - b.index;
  };
  const ordered = [];
  const visit = (parent) => {
    const siblings = children.get(parent) || [];
    if (keys.length) siblings.sort(compare);
    for (const { row } of siblings) { ordered.push(row); visit(row.id); }
  };
  visit(null);
  return ordered;
}

/**
 * The rows matching every filter (`{columnId: parsed filter}`) and `keep(row)`, when given, plus their ancestors
 * marked as `context`. Returns `[{ row, context }]` in the given order.
 */
export function filterTree(rows, filters, keep = null) {
  const active = Object.entries(filters).filter(([, f]) => f && f.test);
  if (!active.length && !keep) return rows.map((row) => ({ row, context: false }));
  const byId = new Map(rows.map((row) => [row.id, row]));
  const matching = (row) => (!keep || keep(row)) && active.every(([id, f]) => f.test(row.values[id] ?? ""));
  const matches = new Set(rows.filter(matching).map((r) => r.id));
  const shown = new Set(matches);
  for (const id of matches) {
    let parent = byId.get(id)?.parent;
    while (parent !== null && parent !== undefined && !shown.has(parent)) { shown.add(parent); parent = byId.get(parent)?.parent; }
  }
  return rows.filter((row) => shown.has(row.id)).map((row) => ({ row, context: !matches.has(row.id) }));
}

/** Without filters: the rows under a collapsed parent are hidden. */
export function collapseTree(rows, collapsed) {
  const hidden = new Set();
  return rows.filter((row) => {
    if (row.parent !== null && row.parent !== undefined && (hidden.has(row.parent) || collapsed.has(row.parent))) {
      hidden.add(row.id);
      return false;
    }
    return true;
  });
}
