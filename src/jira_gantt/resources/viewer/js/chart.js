// The timeline: header, weekends and holidays, bars with Jira ID and % complete, baselines, dependencies.

import { $, DAY, addDays, cssVar, esc, isoWeek, luminance, textWidth, utc } from "./util.js";
import { ZOOMS, barText, baselinesOf, state } from "./state.js";
import { bindRows } from "./interact.js";

export function dayWidth(view) {
  if (state.zoom === "day") {  // wide enough for the Jira key and the % complete inside the shortest bar
    let needed = ZOOMS.day;
    for (const task of view.tasks) {
      if (task.milestone) continue;
      const days = Math.max((utc(task.end) - utc(task.start)) / DAY, 1);
      needed = Math.max(needed, (textWidth(barText(task)) + 12) / days);
    }
    return Math.min(needed, 140);
  }
  if (state.zoom !== "fit") return ZOOMS[state.zoom];
  const days = (utc(view.end) - utc(view.start)) / DAY;
  return Math.max(($("chartBody").clientWidth - 2) / days, 1.5);
}

const BAND = 48;  // height of the date header; the area above it lines up with the filter row of the table

/** The time scale shared by the task and the resource charts: draws the header, returns the grid of the body. */
export function timeline(view, rows) {
  const width = dayWidth(view), rowHeight = parseInt(cssVar("--row"), 10), headHeight = parseInt(cssVar("--head"), 10);
  const available = $("chartBody").clientWidth;
  // the plan, extended to fill the visible area (never wider than it with the Fit zoom)
  const days = Math.max(Math.ceil((utc(view.end) - utc(view.start)) / DAY), Math.floor(available / width));
  const x = (iso) => ((utc(iso) - utc(view.start)) / DAY) * width;
  const totalWidth = Math.max(days * width, available), height = rows.length * rowHeight;
  const holidays = new Map(view.holidays.map((h) => [h.day, h.name]));
  const mode = width >= 18 ? "day" : width >= 5 ? "week" : "month";

  // header: two bands
  let head = "";
  const top = 20, bottom = BAND;
  for (let d = 0; d <= days; d++) {
    const ms = utc(view.start) + d * DAY, date = new Date(ms), px = d * width;
    const newMonth = date.getUTCDate() === 1 || d === 0, newYear = (date.getUTCMonth() === 0 && date.getUTCDate() === 1) || d === 0;
    if (mode !== "month" && newMonth) {
      head += `<line x1="${px}" y1="0" x2="${px}" y2="${bottom}" stroke="var(--line-strong)"/><text class="head-strong" x="${px + 6}" y="15">${date.toLocaleString("en", { month: "long", year: "numeric", timeZone: "UTC" })}</text>`;
    }
    if (mode === "month" && newYear) head += `<line x1="${px}" y1="0" x2="${px}" y2="${bottom}" stroke="var(--line-strong)"/><text class="head-strong" x="${px + 6}" y="15">${date.getUTCFullYear()}</text>`;
    if (mode === "month" && newMonth) head += `<line x1="${px}" y1="${top + 4}" x2="${px}" y2="${bottom}" stroke="var(--line)"/><text x="${px + 4}" y="${bottom - 9}">${date.toLocaleString("en", { month: "short", timeZone: "UTC" })}</text>`;
    if (mode === "week" && date.getUTCDay() === 1) head += `<line x1="${px}" y1="${top + 4}" x2="${px}" y2="${bottom}" stroke="var(--line)"/><text x="${px + 4}" y="${bottom - 9}">W${isoWeek(ms)} · ${date.getUTCDate()}</text>`;
    if (mode === "day" && d < days) {
      const weekend = date.getUTCDay() === 0 || date.getUTCDay() === 6;
      head += `<text x="${px + width / 2}" y="${bottom - 9}" text-anchor="middle"${weekend ? ' style="fill:var(--faint)"' : ""}>${date.getUTCDate()}</text>`;
      if (date.getUTCDay() === 1) head += `<line x1="${px}" y1="${top + 4}" x2="${px}" y2="${bottom}" stroke="var(--line)"/>`;
    }
  }
  const todayX = x(view.today);
  head += `<line x1="${todayX}" y1="${top}" x2="${todayX}" y2="${bottom}" stroke="var(--today)" stroke-width="1.5"/>` +
    `<rect x="${todayX - 23}" y="3" width="46" height="15" rx="7.5" fill="var(--today)"/><text x="${todayX}" y="14" text-anchor="middle" style="fill:#fff;font-size:10px;font-weight:600">Today</text>`;
  $("chartHead").innerHTML = `<svg width="${totalWidth}" height="${headHeight}" aria-hidden="true"><g transform="translate(0 ${headHeight - BAND})">${head}</g></svg>`;

  // body grid: rows, weekends and holidays, highlighted and selected row, today
  let grid = "";
  rows.forEach((row, i) => {
    grid += `<rect class="chart-row" data-row="${i}" x="0" y="${i * rowHeight}" width="${totalWidth}" height="${rowHeight}" fill="${i % 2 ? "var(--stripe)" : "transparent"}"/>`;
  });
  if (mode !== "month") {
    for (let d = 0; d < days; d++) {
      const iso = addDays(view.start, d), weekday = new Date(utc(iso)).getUTCDay();
      if (weekday === 0 || weekday === 6 || holidays.has(iso)) {
        grid += `<rect x="${d * width}" y="0" width="${width}" height="${height}" fill="var(${holidays.has(iso) ? "--holiday" : "--weekend"})" opacity=".75" pointer-events="none"/>`;
      }
    }
  }
  // the highlighted and the selected row, across the whole timeline (above weekends, below the bars)
  const selectedRow = rows.findIndex((row) => String(row.id) === String(state.selected));
  grid += `<rect id="selectBand" x="0" y="${Math.max(selectedRow, 0) * rowHeight}" width="${totalWidth}" height="${rowHeight}" visibility="${selectedRow < 0 ? "hidden" : "visible"}" pointer-events="none"/>`;
  grid += `<rect id="hoverBand" x="0" y="0" width="${totalWidth}" height="${rowHeight}" visibility="hidden" opacity=".9" pointer-events="none"/>`;
  grid += `<line x1="${todayX}" y1="0" x2="${todayX}" y2="${height}" stroke="var(--today)" stroke-width="1.5" stroke-dasharray="4 3" pointer-events="none"/>`;
  return { x, width, totalWidth, height, rowHeight, grid };
}

export function renderChart(view, tasks, chosen, describe, context = new Set()) {
  const { x, totalWidth, height, rowHeight, grid } = timeline(view, tasks);
  let body = grid;

  const barHeight = chosen.length ? 18 : 20, barTop = chosen.length ? 3 : (rowHeight - barHeight) / 2;
  const PROGRESS = 4;  // height of the completion strip: at the bottom of a task bar, at the top of a parent bar
  const defs = [];
  tasks.forEach((task, i) => {
    const y = i * rowHeight, left = x(task.start), right = Math.max(x(task.end), left + 3), w = right - left;
    baselinesOf(task, chosen).forEach((baseline, b) => {  // in the global view, the lanes of its stream
      const span = baseline.tasks[task.id];
      if (!span) return;
      const tone = utc(task.end) > utc(span[1]) ? "--later" : utc(task.end) < utc(span[1]) ? "--earlier" : "--same";
      body += `<rect class="baseline" x="${x(span[0])}" y="${y + barTop + barHeight + 2 + b * 3}" width="${Math.max(x(span[1]) - x(span[0]), 2)}" height="2" rx="1" fill="var(${tone})" pointer-events="none"/>`;
    });
    const label = task.key || task.name;
    if (task.milestone) {
      const cx = left, cy = y + barTop + barHeight / 2, r = barHeight / 2;
      body += `<g class="bar" data-id="${task.id}" data-row="${i}"><path class="fill" d="M${cx} ${cy - r} L${cx + r} ${cy} L${cx} ${cy + r} L${cx - r} ${cy} Z" fill="${esc(task.color || "var(--summary)")}"/>` +
        `<text class="bar-label" x="${cx + r + 4}" y="${cy + 4}" style="fill:var(--text)">${esc(label)}</text></g>`;
      return;
    }
    // an issue in review: development (done: green), the wait for the test (dashed, no bar), the test (purple)
    const test = !task.summary && task.test ? task.test : null;
    // summaries too take the status color of their issue (epic, story); groups without a color stay neutral
    const color = test ? DEV_DONE : (task.color || cssVar(task.summary ? "--summary" : "--bar"));
    const devRight = test ? Math.max(Math.min(x(test.dev_end), right), left + 3) : right;
    const dark = luminance(color) < 0.45;
    const ink = dark ? "#ffffff" : "#1b2230";  // text and completion strip: in contrast with the bar
    const top = y + barTop, h = task.summary ? barHeight - 4 : barHeight;
    const clip = `clip-${state.active}-${task.id}`;
    const dw = devRight - left;  // the part carrying text and % strip: the whole bar, or the development of a review
    defs.push(`<clipPath id="${clip}"><rect x="${left + 4}" y="${top}" width="${Math.max(dw - 8, 0)}" height="${h}"/></clipPath>`);
    let shape = task.summary
      ? `<path class="fill" d="M${left} ${top} H${right} V${top + h + 4} L${right - 5} ${top + h} H${left + 5} L${left} ${top + h + 4} Z" fill="${esc(color)}"/>`
      : `<rect class="fill" x="${left}" y="${top}" width="${dw}" height="${h}" rx="4" fill="${esc(color)}"/>`;
    if (test) shape += testParts(task, test, x, devRight, top, h);
    const stripY = task.summary ? top + 1.5 : top + h - PROGRESS - 1.5, stripW = Math.max(dw - 6, 0);
    shape += `<rect x="${left + 3}" y="${stripY}" width="${stripW}" height="${PROGRESS}" rx="2" fill="${ink}" opacity=".25" pointer-events="none"/>`;
    if (task.complete > 0) {
      shape += `<rect x="${left + 3}" y="${stripY}" width="${stripW * Math.min(task.complete, 100) / 100}" height="${PROGRESS}" rx="2" fill="${ink}" opacity=".95" pointer-events="none"/>`;
    }
    const full = barText(task);
    const text = textWidth(full) <= dw - 8 ? full : label;  // only in the overview zooms: a short bar shows the key, clipped
    const textY = task.summary ? top + PROGRESS + 1.5 + (h - PROGRESS - 1.5) / 2 + 3.5 : top + (h - PROGRESS - 1.5) / 2 + 4.5;
    shape += `<text class="bar-label sticky" data-left="${left}" data-right="${devRight}" data-tw="${textWidth(text)}" x="${left + 5}" y="${textY}" clip-path="url(#${clip})" style="fill:${ink};font-size:${task.summary ? 10 : 11}px">${esc(text)}</text>`;
    body += `<g class="bar${task.critical && !task.summary ? " critical" : ""}" data-id="${task.id}" data-row="${i}"${context.has(task.id) ? ' opacity=".45"' : ""}>${shape}</g>`;
  });

  const rowOf = new Map(tasks.map((task, i) => [task.id, i])), byId = new Map(view.tasks.map((t) => [t.id, t]));
  for (const dep of view.dependencies) {
    if (!rowOf.has(dep.predecessor) || !rowOf.has(dep.successor)) continue;
    const from = byId.get(dep.predecessor), to = byId.get(dep.successor);
    const start = dep.type === 1 || dep.type === 4 ? x(from.start) : x(from.end);
    const target = dep.type === 3 || dep.type === 4 ? x(to.end) : x(to.start);
    const y1 = rowOf.get(dep.predecessor) * rowHeight + rowHeight / 2, y2 = rowOf.get(dep.successor) * rowHeight + rowHeight / 2;
    const bend = start + 8;
    const path = target >= bend + 6 ? `M${start} ${y1} H${bend} V${y2} H${target - 1}` : `M${start} ${y1} H${bend} V${y1 + (y2 > y1 ? rowHeight / 2 : -rowHeight / 2)} H${target - 10} V${y2} H${target - 1}`;
    const critical = from.critical && to.critical;  // a link of the critical path
    body += `<path class="${critical ? "dep critical" : "dep"}" d="${path}" fill="none" stroke="var(${critical ? "--critical" : "--arrow"})" stroke-width="${critical ? 2 : 1.2}" marker-end="url(#${critical ? "arrowCritical" : "arrow"})" pointer-events="none"/>`;
  }
  const markers = '<marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 L8 4 L0 8 Z" fill="var(--arrow)"/></marker>' +
    '<marker id="arrowCritical" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 L8 4 L0 8 Z" fill="var(--critical)"/></marker>';
  $("chartBody").innerHTML = tasks.length
    ? `<svg id="chartSvg" width="${totalWidth}" height="${height + 24}" role="img" aria-label="Timeline of ${esc(view.title)}"><defs>${markers}${defs.join("")}</defs>${body}</svg>`
    : '<div class="state">No tasks.</div>';
  bindRows(tasks, describe || describeTask(chosen));
  requestAnimationFrame(stickLabels);
}

// a bar that starts before the visible area keeps its label at the left edge of what is visible
export function stickLabels() {
  const edge = $("chartBody").scrollLeft + 5;
  for (const label of document.querySelectorAll("#chartSvg .sticky")) {
    const left = +label.dataset.left, right = +label.dataset.right, width = +label.dataset.tw;
    label.setAttribute("x", Math.max(left + 5, Math.min(edge, right - width - 5)));
  }
}

export function scrollToTask(task) {
  const view = state.views[state.active], body = $("chartBody");
  const px = ((utc(task.start) - utc(view.start)) / DAY) * dayWidth(view);
  if (px < body.scrollLeft || px > body.scrollLeft + body.clientWidth - 40) body.scrollTo({ left: Math.max(px - 40, 0), behavior: "smooth" });
}

export function scrollToToday() {
  const view = state.views[state.active];
  if (!view) return;
  const px = ((utc(view.today) - utc(view.start)) / DAY) * dayWidth(view);
  $("chartBody").scrollLeft = Math.max(px - $("chartBody").clientWidth / 3, 0);
}

/** The tooltip of a task: dates, status, assignee, the chosen baselines, the note. */
export function describeTask(chosen) {
  return (task) => {
    let html = `<b>${esc(task.key ? task.key + " — " : "")}${esc(task.name)}</b>\n${task.start} → ${task.last} · ${task.duration} working days · ${task.complete}% complete`;
    if (task.stream && task.kind !== "stream") html += `\nStream: ${esc(task.stream)}`;
    if (task.kind === "stream" && task.schedule) html += `\n${esc(task.schedule)}`;
    if (task.status) html += `\nStatus: ${esc(task.status)}`;
    if (task.assignee) html += `\nAssignee: ${esc(task.assignee)}`;
    for (const baseline of baselinesOf(task, chosen)) {
      const span = baseline.tasks[task.id];
      if (!span) continue;
      const delta = Math.round((utc(task.end) - utc(span[1])) / DAY);
      html += `\n${esc(baseline.name)}: ends ${addDays(span[1], -1)}${delta ? ` (${delta > 0 ? "+" : ""}${delta} days)` : " (same end)"}`;
    }
    if (task.note) html += `\n\n${esc(task.note)}`;
    return html;
  };
}

const DEV_DONE = "#43A047";  // development of an issue in review: over
const IN_TEST = "#8E24AA";
const ALARM = new Set(["#E53935", "#FB8C00"]);  // late or behind schedule: the test takes that color

/** The wait for the test (a dashed line, the pause stays empty) and the test bar of an issue in review. */
function testParts(task, test, x, devRight, top, h) {
  const start = Math.max(x(test.test_start), devRight), end = Math.max(x(test.test_end), start + 3), mid = top + h / 2;
  const color = ALARM.has((task.color || "").toUpperCase()) ? task.color : IN_TEST;
  const planned = test.planned ? `planned on ${test.planned}` : "from the review";
  let parts = "";
  if (start > devRight + 1) {
    parts += `<line class="test-wait" x1="${devRight + 2}" y1="${mid}" x2="${start - 2}" y2="${mid}" stroke="var(--arrow)" stroke-width="1.5" stroke-dasharray="4 3"><title>Waiting for the test until ${esc(test.test_start)}</title></line>`;
  }
  return parts + `<rect class="fill test" x="${start}" y="${top}" width="${end - start}" height="${h}" rx="4" fill="${esc(color)}"><title>Test ${esc(planned)}, ${test.days} day${test.days === 1 ? "" : "s"}</title></rect>`;
}
