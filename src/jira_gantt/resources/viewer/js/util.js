// Small helpers shared by the modules: DOM, dates, text, colors, preferences.

export const DAY = 86400000;
export const $ = (id) => document.getElementById(id);
export const esc = (text) => String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const utc = (iso) => { const [y, m, d] = iso.split("-").map(Number); return Date.UTC(y, m - 1, d); };
export const isoOf = (ms) => new Date(ms).toISOString().slice(0, 10);
export const addDays = (iso, n) => isoOf(utc(iso) + n * DAY);
export const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
export const isoWeek = (ms) => { const d = new Date(ms); const day = (d.getUTCDay() + 6) % 7; d.setUTCDate(d.getUTCDate() - day + 3);
  const first = new Date(Date.UTC(d.getUTCFullYear(), 0, 4)); return 1 + Math.round(((d - first) / DAY - 3 + ((first.getUTCDay() + 6) % 7)) / 7); };

// -- preferences (per viewer, in this browser only) ------------------------------------------------------
export const store = {
  get(key, fallback) { try { const v = localStorage.getItem("gantt-viewer:" + key); return v === null ? fallback : JSON.parse(v); } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem("gantt-viewer:" + key, JSON.stringify(value)); } catch { /* private mode */ } },
};

let measure;
export function textWidth(text) {
  measure ||= document.createElement("canvas").getContext("2d");
  measure.font = `600 11px ${getComputedStyle(document.documentElement).fontFamily}`;
  return measure.measureText(text).width;
}

export function luminance(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
  if (!m) return 0.5;
  const [r, g, b] = [0, 2, 4].map((i) => { const c = parseInt(m[1].slice(i, i + 2), 16) / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
