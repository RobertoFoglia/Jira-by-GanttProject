// Interaction: highlight and selection across table and timeline, tooltip, scrolling, splitter, keys.

import { $, cssVar, store } from "./util.js";
import { state } from "./state.js";
import { render } from "./app.js";
import { scrollToTask, scrollToToday, stickLabels } from "./chart.js";
import { collapseAll, setMode, setZoom, toggleCriticalOnly, toggleOpenOnly, toggleReviewOnly } from "./toolbar.js";
import { editInGanttProject } from "./pull.js";
import { toggleLegend } from "./legend.js";

/** Hover, tooltip and selection for the rows of the table and their bars; `describe(row, element)` → tooltip html. */
export function bindRows(rows, describe) {
  const tip = $("tip"), byId = new Map(rows.map((row) => [String(row.id), row]));
  const rowHeight = parseInt(cssVar("--row"), 10), band = $("hoverBand");
  const highlight = (index) => {
    document.querySelectorAll(".trow.hover").forEach((e) => e.classList.remove("hover"));
    if (index === null) { band?.setAttribute("visibility", "hidden"); return; }
    document.querySelector(`.trow[data-row="${index}"]`)?.classList.add("hover");
    band?.setAttribute("y", Number(index) * rowHeight);
    band?.setAttribute("visibility", "visible");
  };
  const show = (event, row, element) => {
    tip.innerHTML = describe(row, element);
    tip.style.display = "block";
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.max(8, Math.min(event.clientX + 14, innerWidth - w - 8)) + "px";
    tip.style.top = Math.max(8, Math.min(event.clientY + 16, innerHeight - h - 8)) + "px";
  };
  const hide = () => { tip.style.display = "none"; highlight(null); };
  const choose = (row, index) => {
    state.selected = String(state.selected) === String(row.id) ? null : row.id;
    document.querySelectorAll(".trow.selected").forEach((e) => e.classList.remove("selected"));
    const selectBand = $("selectBand");
    if (state.selected !== null) {
      document.querySelector(`.trow[data-row="${index}"]`)?.classList.add("selected");
      selectBand?.setAttribute("y", Number(index) * rowHeight);
    }
    selectBand?.setAttribute("visibility", state.selected === null ? "hidden" : "visible");
  };
  for (const element of document.querySelectorAll("#chartSvg .bar, #tableBody .trow")) {
    const row = byId.get(element.dataset.id);
    if (!row) continue;
    element.addEventListener("mousemove", (event) => { highlight(element.dataset.row); show(event, row, element); });
    element.addEventListener("mouseleave", hide);
    element.addEventListener("click", () => {
      choose(row, element.dataset.row);
      if (element.classList.contains("trow") && row.start) scrollToTask(row);
    });
  }
  for (const stripe of document.querySelectorAll("#chartSvg .chart-row")) {
    stripe.addEventListener("mousemove", () => highlight(stripe.dataset.row));
    stripe.addEventListener("mouseleave", () => highlight(null));
    stripe.addEventListener("click", () => {
      const row = document.querySelector(`#tableBody .trow[data-row="${stripe.dataset.row}"]`);
      if (row && byId.get(row.dataset.id)) choose(byId.get(row.dataset.id), stripe.dataset.row);
    });
  }
}

let labelsQueued = false;

// one vertical scroll for both panes; each pane scrolls horizontally on its own
$("chartBody").addEventListener("scroll", () => {
  $("tableBody").scrollTop = $("chartBody").scrollTop;
  $("chartHead").scrollLeft = $("chartBody").scrollLeft;
  if (!labelsQueued) { labelsQueued = true; requestAnimationFrame(() => { labelsQueued = false; stickLabels(); }); }
});
$("tableBody").addEventListener("scroll", () => { $("tableHead").scrollLeft = $("tableBody").scrollLeft; });
// the header can scroll on its own too (keyboard focus on a column out of view): the rows follow it
$("tableHead").addEventListener("scroll", () => { $("tableBody").scrollLeft = $("tableHead").scrollLeft; });
$("tableBody").addEventListener("wheel", (event) => {
  if (Math.abs(event.deltaY) > Math.abs(event.deltaX)) { $("chartBody").scrollTop += event.deltaY; event.preventDefault(); }
}, { passive: false });

// splitter between table and timeline
(() => {
  const splitter = $("splitter"), workspace = $("workspace");
  const setLeft = (px) => {
    const value = Math.round(Math.min(Math.max(px, 160), workspace.clientWidth - 200)) + "px";
    workspace.style.setProperty("--left", value);
    store.set("left", value);
  };
  splitter.onpointerdown = (event) => {
    splitter.setPointerCapture(event.pointerId);
    splitter.classList.add("dragging");
    splitter.onpointermove = (move) => setLeft(move.clientX - workspace.getBoundingClientRect().left);
    splitter.onpointerup = () => { splitter.onpointermove = splitter.onpointerup = null; splitter.classList.remove("dragging"); render({ keepScroll: true }); };
  };
  splitter.onkeydown = (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    const current = $("tableBody").parentElement.getBoundingClientRect().width;
    setLeft(current + (event.key === "ArrowRight" ? 24 : -24));
    render({ keepScroll: true });
  };
})();

let resizeTimer;
window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => render({ keepScroll: true }), 120); });

document.addEventListener("keydown", (event) => {
  if (event.target.closest("input, select, textarea") || event.metaKey || event.ctrlKey || event.altKey) return;
  const levels = ["month", "week", "day"], at = Math.max(levels.indexOf(state.zoom), 0);
  if (event.key === "t" || event.key === "T") scrollToToday();
  else if (event.key === "f" || event.key === "F") setZoom("fit");
  else if (event.key === "r" || event.key === "R") setMode(null);
  else if (event.key === "e" || event.key === "E") editInGanttProject(false);
  else if ((event.key === "i" || event.key === "I") && $("inProgress")) toggleOpenOnly();
  else if ((event.key === "u" || event.key === "U") && $("underReview")) toggleReviewOnly();
  else if ((event.key === "c" || event.key === "C") && $("criticalOnly")) toggleCriticalOnly();
  else if (event.key === "l" || event.key === "L") toggleLegend();
  else if (event.key === "<") collapseAll(true);
  else if (event.key === ">") collapseAll(false);
  else if (event.key === "+" || event.key === "=") setZoom(levels[Math.min(at + 1, levels.length - 1)]);
  else if (event.key === "-" || event.key === "_") setZoom(levels[Math.max(at - 1, 0)]);
  else if (event.key === "Escape") { document.querySelectorAll(".menu.open").forEach((m) => m.classList.remove("open")); $("tip").style.display = "none"; if (!$("legend").hidden) toggleLegend(false); }
});
