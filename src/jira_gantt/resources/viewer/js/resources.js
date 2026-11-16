// The Resources chart, like GanttProject's: one row per person (expandable into the assigned tasks), the load per
// working day with its % inside: under 100% light green, 100% green, over 100% red.

import { $, DAY, addDays, cssVar, esc, luminance, textWidth, utc } from "./util.js";
import { perFile, setPerFile } from "./state.js";
import { collapseTree, filterTree, orderTree, parseFilter } from "./rows.js";
import { renderTable } from "./table.js";
import { stickLabels, timeline } from "./chart.js";
import { bindRows } from "./interact.js";
import { render } from "./app.js";

export const RESOURCE_COLUMNS = [
  { id: "r_name", name: "Name", kind: "text", width: 260 },
  { id: "r_tasks", name: "Tasks", kind: "int", width: 70 },
  { id: "r_peak", name: "Peak load", kind: "percent", width: 95 },
];
const percent = (value) => `${Math.round(value)}%`;
const tone = (value) => (value > 100.5 ? "--over" : value >= 99.5 ? "--normal" : "--under");

/** Resource rows and, under each, its assignments. */
export function resourceRows(view, onlyAllocated) {
  const tasks = new Map(view.tasks.map((task) => [task.id, task]));
  const rows = [];
  for (const resource of view.resources) {
    if (onlyAllocated && !resource.assignments.length) continue;
    const id = `r:${resource.id}`;
    rows.push({
      id, parent: null, level: 0, summary: resource.assignments.length > 0, name: resource.name, resource,
      values: { r_name: resource.name, r_tasks: String(resource.assignments.length), r_peak: resource.load.length ? percent(resource.peak) : "" },
    });
    for (const assignment of resource.assignments) {
      const task = tasks.get(assignment.task_id);
      if (!task) continue;
      rows.push({
        id: `a:${resource.id}:${task.id}`, parent: id, level: 1, summary: false, name: task.name, task, assignment,
        start: task.start, end: task.end,
        values: { r_name: `${task.stream ? task.stream + " · " : ""}${task.key ? task.key + " " : ""}${task.name}`, r_tasks: "", r_peak: percent(assignment.load) },
      });
    }
  }
  return rows;
}

export function renderResources(view) {
  const only = perFile(view, "allocatedOnly", true);
  const widths = perFile(view, "rwidths", {});
  const columns = RESOURCE_COLUMNS.map((c) => ({ ...c, width: widths[c.id] || c.width }));
  const kinds = Object.fromEntries(columns.map((c) => [c.id, c.kind]));
  const sort = perFile(view, "rsort", []);
  const filters = perFile(view, "rfilters", {});
  const parsed = Object.fromEntries(columns.map((c) => [c.id, parseFilter(c.kind, filters[c.id])]));
  const filtering = Object.values(parsed).some((f) => f && f.test);
  const expanded = new Set(perFile(view, "rexpanded", []));
  const all = resourceRows(view, only);
  const collapsed = new Set(all.filter((row) => row.parent === null && !expanded.has(row.id)).map((row) => row.id));
  const ordered = orderTree(all, sort, kinds);
  const items = filtering ? filterTree(ordered, parsed) : collapseTree(ordered, collapsed).map((row) => ({ row, context: false }));

  renderTable(items, {
    view, columns, nameColumn: "r_name", keyColumn: null, collapsed, filtering, sort, filters, keys: { widths: "rwidths" },
    onToggle: (id) => { expanded.has(id) ? expanded.delete(id) : expanded.add(id); setPerFile(view, "rexpanded", [...expanded]); render({ keepScroll: true }); },
    onSort: (keys) => { setPerFile(view, "rsort", keys); render({ keepScroll: true }); },
    onFilter: (next) => { setPerFile(view, "rfilters", next); render({ keepScroll: true }); },
  });
  renderLoad(view, items);
  const people = view.resources.filter((r) => r.assignments.length);
  return {
    shown: items.filter((item) => !item.context && item.row.parent === null).length,
    total: all.filter((row) => row.parent === null).length,
    noun: "people",
    filtering, sorting: sort.length > 0,
    extra: `${people.length} allocated · ${people.filter((r) => r.peak > 100.5).length} overloaded`,
  };
}

function renderLoad(view, items) {
  const rows = items.map((item) => item.row);
  const { x, totalWidth, height, rowHeight, grid } = timeline(view, rows);
  let body = grid;
  rows.forEach((row, i) => {
    const y = i * rowHeight, dim = items[i].context ? ' opacity=".45"' : "";
    if (row.resource) {
      for (const segment of row.resource.load) {
        const left = x(segment.start), w = Math.max(x(segment.end) - left, 2), color = cssVar(tone(segment.percent));
        const label = percent(segment.percent);
        const ink = luminance(color) < 0.45 ? "#ffffff" : "#1b2230";
        body += `<g class="bar load" data-id="${esc(row.id)}" data-row="${i}" data-start="${segment.start}" data-end="${segment.end}" data-percent="${segment.percent}"${dim}>` +
          `<rect class="fill" x="${left}" y="${y + 6}" width="${w}" height="${rowHeight - 12}" rx="3" fill="${color}"/>` +
          (textWidth(label) + 6 <= w ? `<text class="bar-label" x="${left + w / 2}" y="${y + rowHeight / 2 + 4}" text-anchor="middle" style="fill:${ink}">${label}</text>` : "") +
          "</g>";
      }
    } else if (row.task) {
      const left = x(row.task.start), w = Math.max(x(row.task.end) - left, 3);
      const color = row.task.color || cssVar("--bar"), ink = luminance(color) < 0.45 ? "#ffffff" : "#1b2230";
      const label = `${row.task.key || row.task.name.slice(0, 16)}  ${percent(row.assignment.load)}`;
      body += `<g class="bar" data-id="${esc(row.id)}" data-row="${i}"${dim}>` +
        `<rect class="fill" x="${left}" y="${y + 7}" width="${w}" height="${rowHeight - 14}" rx="4" fill="${esc(color)}" opacity=".85"/>` +
        `<clipPath id="rclip-${i}"><rect x="${left + 3}" y="${y}" width="${Math.max(w - 6, 0)}" height="${rowHeight}"/></clipPath>` +
        `<text class="bar-label sticky" data-left="${left}" data-right="${left + w}" data-tw="${textWidth(label)}" x="${left + 5}" y="${y + rowHeight / 2 + 4}" clip-path="url(#rclip-${i})" style="fill:${ink}">${esc(label)}</text></g>`;
    }
  });
  $("chartBody").innerHTML = rows.length
    ? `<svg id="chartSvg" width="${totalWidth}" height="${height + 24}" role="img" aria-label="Resource load of ${esc(view.title)}">${body}</svg>`
    : '<div class="state">Nothing to show.</div>';
  bindRows(rows, describe(view));
  requestAnimationFrame(stickLabels);
}

function describe(view) {
  const tasks = new Map(view.tasks.map((task) => [task.id, task]));
  return (row, element) => {
    if (row.task) {
      return `<b>${esc(row.task.key ? row.task.key + " — " : "")}${esc(row.task.name)}</b>${row.task.stream ? `\nStream: ${esc(row.task.stream)}` : ""}\n${row.task.start} → ${row.task.last} · ${row.task.duration} working days\nLoad: ${percent(row.assignment.load)}${row.assignment.responsible ? " · responsible" : ""}`;
    }
    const resource = row.resource;
    if (element?.dataset?.percent) {
      const start = element.dataset.start, end = element.dataset.end;
      const behind = resource.assignments.map((a) => ({ a, task: tasks.get(a.task_id) }))
        .filter(({ task }) => task && !task.summary && !task.milestone && utc(task.start) <= utc(start) && utc(task.end) > utc(start))
        .map(({ a, task }) => `${esc(task.key || task.name)} (${percent(a.load)})`);
      const days = Math.round((utc(end) - utc(start)) / DAY);
      return `<b>${esc(resource.name)}</b>\n${start}${days > 1 ? ` → ${addDays(end, -1)}` : ""} · ${percent(Number(element.dataset.percent))}` +
        (Number(element.dataset.percent) > 100.5 ? " · overloaded" : "") + (behind.length ? `\nTasks: ${behind.join(", ")}` : "");
    }
    return `<b>${esc(resource.name)}</b>\n${resource.assignments.length} assigned · peak ${percent(resource.peak)}`;
  };
}
