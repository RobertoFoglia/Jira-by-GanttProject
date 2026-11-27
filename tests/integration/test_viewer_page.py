"""The viewer page in a real browser (Playwright, the Google Chrome installed on the machine: nothing to download).

Skipped where Chrome is not installed. The server is the real one, with the fake Jira behind the PULL button.
"""

import itertools
import re
from collections.abc import Iterator

import pytest
from lxml import etree
from playwright.sync_api import Browser, ConsoleMessage, Error, Page, expect, sync_playwright

from jira_gantt.config import Settings
from jira_gantt.jira.client import JiraClient
from jira_gantt.services.streams import StreamStore
from jira_gantt.services.targets import Target
from jira_gantt.viewer.server import Viewer
from tests.integration.test_viewer import second_stream
from tests.unit.test_pull import edit_by_hand
from tests.unit.test_view import overload

ROW = 32  # --row in viewer.css


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
        except Error as exc:
            pytest.skip(f"Google Chrome not available: {exc.message.splitlines()[0]}")
        yield browser
        browser.close()


@pytest.fixture
def page(browser: Browser, viewer: Viewer) -> Iterator[Page]:
    context = browser.new_context(viewport={"width": 1400, "height": 800})
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    expected = "status of 409"  # the answer to a pull stopped by changes not yet pushed: shown in the page

    def console(message: ConsoleMessage) -> None:
        if message.type == "error" and expected not in message.text:
            errors.append(message.text)

    page.on("console", console)
    page.goto(f"http://127.0.0.1:{viewer.port}/")
    page.wait_for_selector("#chartSvg .bar")
    yield page
    context.close()
    assert errors == []  # no script error in any test


def test_the_columns_and_the_bars(page: Page) -> None:
    headers = page.locator("#tableHead .th").all_inner_texts()
    assert headers == [
        "Jira ID",
        "Name",
        "Assignee",
        "Duration",
        "End date",
        "Begin date",
        "Status",
        "Notes",
        "Resources",
    ]
    rows = page.locator("#tableBody .trow").count()
    assert page.locator("#chartSvg .bar").count() == rows
    labels = page.locator("#chartSvg .bar-label.sticky").all_text_contents()
    assert labels and all(re.fullmatch(r"\S+  \d+%", label) for label in labels)  # Day zoom: key and % in every bar
    assert any(label.startswith("FD-3  ") for label in labels)
    expect(page.locator("#status")).to_contain_text("Jira read on 2026-10-22 10:30")


def test_the_highlighted_row_crosses_table_and_timeline(page: Page) -> None:
    page.locator("#tableBody .trow").nth(2).hover()
    band = page.locator("#hoverBand")
    expect(band).to_have_attribute("visibility", "visible")
    expect(band).to_have_attribute("y", str(2 * ROW))
    expect(page.locator("#tableBody .trow").nth(2)).to_have_class(re.compile(r"\bhover\b"))
    page.locator("#chartSvg .bar").nth(4).hover()
    expect(band).to_have_attribute("y", str(4 * ROW))
    expect(page.locator("#tableBody .trow").nth(4)).to_have_class(re.compile(r"\bhover\b"))
    page.locator("#chartSvg .bar").nth(4).click()
    expect(page.locator("#tableBody .trow").nth(4)).to_have_class(re.compile(r"\bselected\b"))
    expect(page.locator("#selectBand")).to_have_attribute("visibility", "visible")


def test_columns_menu_and_its_memory(page: Page) -> None:
    page.click("#columnsButton")
    page.locator("#columnsMenu label", has_text="Story points").locator("input").check()
    expect(page.locator("#tableHead .th", has_text="Story points")).to_have_count(1)
    expect(page.locator("#flash")).to_contain_text("Columns saved in the .gan")
    page.reload()
    page.wait_for_selector("#chartSvg .bar")
    expect(page.locator("#tableHead .th", has_text="Story points")).to_have_count(1)  # read back from the .gan
    page.click("#columnsButton")
    expect(page.locator("#resetColumns")).to_have_count(0)  # the latest version: the .gan is the layout
    page.locator("#columnsMenu label", has_text="Story points").locator("input").uncheck()
    expect(page.locator("#tableHead .th", has_text="Story points")).to_have_count(0)


def test_several_baselines_at_once(page: Page) -> None:
    one = page.locator("#chartSvg rect.baseline").count()
    page.click("#baselinesButton")
    for box in page.locator("#baselinesMenu input").all():
        box.check()
    assert page.locator("#chartSvg rect.baseline").count() == 2 * one  # "Stream created" and "Week 2026-W43"


def test_fit_zoom_and_collapse(page: Page) -> None:
    page.click("[data-zoom=fit]")
    svg = page.locator("#chartSvg").bounding_box()
    body = page.locator("#chartBody").bounding_box()
    assert svg is not None and body is not None and svg["width"] <= body["width"] + 1
    rows = page.locator("#tableBody .trow").count()
    page.locator("#tableBody .caret[data-toggle]").first.click()
    assert page.locator("#tableBody .trow").count() < rows


def test_collapse_all_and_expand_all(page: Page) -> None:
    rows = page.locator("#tableBody .trow")
    every = rows.count()
    page.click("#collapseAll")
    top = rows.count()
    assert top < every and page.locator("#tableBody .caret[aria-expanded=true]").count() == 0
    page.click("#expandAll")
    expect(rows).to_have_count(every)
    page.keyboard.press("<")
    expect(rows).to_have_count(top)
    page.keyboard.press(">")
    expect(rows).to_have_count(every)
    page.reload()  # remembered per file
    page.wait_for_selector("#chartSvg .bar")
    expect(rows).to_have_count(every)
    first = page.locator("#tableBody .caret[data-toggle]").first
    first.click(modifiers=["Alt"])  # the whole branch
    first.click()  # open it again: the branches below it stay closed
    assert top < rows.count() < every
    page.click("[data-mode=resources]")
    people = rows.count()
    page.click("#expandAll")
    assert rows.count() > people
    page.click("#collapseAll")
    expect(rows).to_have_count(people)


def test_tabs_with_the_keyboard(page: Page) -> None:
    page.locator("#tab-0").focus()
    page.keyboard.press("ArrowRight")
    expect(page.locator("#tab-1")).to_have_attribute("aria-selected", "true")
    expect(page.locator("#toolbar")).to_contain_text("No pull or push")  # a file given by path: no PULL


def test_a_save_in_ganttproject_refreshes_the_page(page: Page, store: StreamStore) -> None:
    edit_by_hand(store.latest("digital-signature").gan, "FD-3", name="Renamed in GanttProject")
    expect(page.locator("#tableBody")).to_contain_text("Renamed in GanttProject", timeout=5000)
    expect(page.locator("#flash")).to_contain_text("Updated")


def test_pull_from_the_page(page: Page) -> None:
    page.click("#pull")
    expect(page.locator("#outcome")).to_contain_text("v002 built on v001", timeout=10000)
    expect(page.locator("#outcome")).to_contain_text("digital-signature-latest.diff.md")
    expect(page.locator("#tab-0 .version")).to_have_text("v002")


def test_unpushed_changes_ask_for_the_merge(page: Page, store: StreamStore) -> None:
    edit_by_hand(store.latest("digital-signature").gan, "FD-3", duration="9")
    page.click("#pull")
    expect(page.locator("#outcome")).to_contain_text("not yet pushed", timeout=10000)
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#merge")
    expect(page.locator("#outcome")).to_contain_text("built on", timeout=10000)
    expect(page.locator("#outcome .console")).to_contain_text("kept in the .gan, not yet pushed: 1")


def test_push_from_the_page_previews_then_writes(page: Page, store: StreamStore) -> None:
    page.click("#push")
    expect(page.locator("#outcome .console")).to_contain_text("Push of v001 to Jira", timeout=10000)
    expect(page.locator("#outcome")).to_contain_text("Nothing written yet")
    assert not list(store.history("digital-signature").glob("push-*"))
    asked: list[str] = []
    page.once("dialog", lambda dialog: (asked.append(dialog.message), dialog.accept()))
    page.click("#applyPush")
    expect(page.locator("#outcome h2")).to_have_text("Push done", timeout=10000)
    expect(page.locator("#outcome .console")).to_contain_text("Check the push log:")
    assert "points of attention" in asked[0]  # FD-4 is late and at risk: always asked
    assert list(store.history("digital-signature").glob("push-*.md"))


def test_in_progress_hides_the_closed_issues(page: Page) -> None:
    keys = lambda: [key for _, key, _ in table_rows(page)]  # noqa: E731
    assert "FD-22" in keys()  # Done
    page.click("#inProgress")
    expect(page.locator("#inProgress")).to_have_attribute("aria-pressed", "true")
    assert "FD-22" not in keys() and {"FD-1", "FD-2", "FD-21", "FD-3"} <= set(keys())
    expect(page.locator("#status")).to_contain_text("shown")
    page.keyboard.press("i")
    expect(page.locator("#inProgress")).to_have_attribute("aria-pressed", "false")
    assert "FD-22" in keys()


def table_rows(page: Page) -> list[tuple[int, str, str]]:
    """(level, Jira ID, name) of the rows shown, in order."""
    return page.evaluate(
        """() => [...document.querySelectorAll('#tableBody .trow')].map((row) => [
            parseInt(row.querySelector('.td.name').style.paddingLeft) || 0,
            row.querySelector('.td.key')?.innerText.trim() || '',
            row.querySelector('.td.name .label').innerText.trim(),
        ])"""
    )


def siblings_sorted(rows: list[tuple[int, str, str]], reverse: bool = False) -> bool:
    """Every run of rows at the same level under one parent is in name order."""
    groups: dict[tuple[int, int], list[str]] = {}
    parents: list[int] = []
    for index, (level, _, name) in enumerate(rows):
        while parents and rows[parents[-1]][0] >= level:
            parents.pop()
        groups.setdefault((parents[-1] if parents else -1, level), []).append(name.casefold())
        parents.append(index)
    return all(names == sorted(names, reverse=reverse) for names in groups.values())


def test_sorting_inside_the_hierarchy(page: Page) -> None:
    before = table_rows(page)
    page.locator("#tableHead .th[data-col=tpd3]").click()
    expect(page.locator("#tableHead .th[data-col=tpd3]")).to_have_attribute("aria-sort", "ascending")
    ascending = table_rows(page)
    assert sorted(ascending) == sorted(before) and siblings_sorted(ascending)
    assert ascending[0][0] == before[0][0]  # the tree stays: an epic is still first, at the top level
    page.locator("#tableHead .th[data-col=tpd3]").click()
    assert siblings_sorted(table_rows(page), reverse=True)
    page.locator("#tableHead .th[data-col=tpd6]").click(modifiers=["Shift"])  # a second key
    expect(page.locator("#tableHead .th[data-col=tpd6] .sort")).to_have_text("▲2")
    expect(page.locator("#tableHead .th[data-col=tpd3] .sort")).to_have_text("▼1")
    page.reload()
    page.wait_for_selector("#chartSvg .bar")
    expect(page.locator("#tableHead .th[data-col=tpd6] .sort")).to_have_text("▲2")  # remembered
    page.click("#clearSort")
    assert table_rows(page) == before


def test_filters_by_column(page: Page) -> None:
    total = page.locator("#tableBody .trow").count()
    page.locator("#tableHead .filter[data-col=tpc0]").fill("FD-3")
    expect(page.locator("#tableBody .trow:not(.context)")).to_have_count(1)
    expect(page.locator("#tableBody .trow.context")).to_have_count(1)  # the epic, dimmed: the context of FD-3
    expect(page.locator("#status")).to_contain_text(f"1 of {total} tasks shown")
    expect(page.locator("#tableHead .filter[data-col=tpc0]")).to_be_focused()  # typing keeps the cursor
    page.locator("#tableHead .filter[data-col=tpc0]").fill("")
    page.locator("#tableHead .filter[data-col=tpd6]").fill(">2")
    durations = page.locator("#tableBody .trow:not(.context) .td.num").all_inner_texts()
    assert durations and all(int(d) > 2 for d in durations)
    page.locator("#tableHead .filter[data-col=tpd6]").fill("lots")
    expect(page.locator("#tableHead .filter[data-col=tpd6]")).to_have_class(re.compile(r"\binvalid\b"))
    expect(page.locator("#tableBody .trow")).to_have_count(total)  # an invalid filter is ignored
    page.locator("#tableHead .filter[data-col=tpd6]").fill("")
    page.locator("#tableHead .filter[data-col=tpd4]").fill("2027")
    expect(page.locator("#tableBody")).to_contain_text("No row matches the filters.")
    page.click("#clearFilters")
    expect(page.locator("#tableBody .trow")).to_have_count(total)


def test_rows_logic(page: Page) -> None:
    """The pure functions of rows.js, run in the page."""
    result = page.evaluate(
        """async () => {
            const { parseFilter, orderTree, filterTree } = await import('/static/js/rows.js');
            const t = (kind, f, v) => parseFilter(kind, f).test(v);
            const rows = [
                { id: 1, parent: null, values: { n: 'Epic B' } }, { id: 2, parent: 1, values: { n: 'zeta' } },
                { id: 3, parent: 1, values: { n: 'alpha' } }, { id: 4, parent: null, values: { n: 'Epic A' } },
            ];
            return {
                accents: t('text', 'perche', 'Perché'), exact: t('text', '=fd-3', 'FD-31'),
                not: t('text', '!done', 'Done'), range: t('int', '2..5', '5'), percent: t('percent', '>=50', '68%'),
                month: t('date', '2026-10', '2026-10-26'), dateRange: t('date', '2026-10-01..2026-10', '2026-11-01'),
                badDate: parseFilter('date', '26/10').invalid,
                order: orderTree(rows, [{ id: 'n', dir: 1 }], { n: 'text' }).map((r) => r.id),
                filtered: filterTree(rows, { n: parseFilter('text', 'alpha') }).map((i) => [i.row.id, i.context]),
            };
        }"""
    )
    assert result == {
        "accents": True,
        "exact": False,
        "not": False,
        "range": True,
        "percent": True,
        "month": True,
        "dateRange": False,
        "badDate": True,
        "order": [4, 1, 3, 2],
        "filtered": [[1, True], [3, False]],
    }


def test_resource_chart(page: Page, store: StreamStore) -> None:
    overload(store)  # FD-3 and FD-4 on Anna Verdi from Monday: 200% that day
    expect(page.locator("#tableBody")).to_contain_text("Signed contracts archive", timeout=5000)
    page.locator("[data-mode=resources]").click()
    expect(page.locator("#tableHead .th")).to_have_text(["Name", "Tasks", "Peak load"])
    anna = page.locator("#tableBody .trow", has_text="Anna Verdi")
    expect(anna).to_contain_text("200%")
    loads = page.locator("#chartSvg .bar.load .bar-label").all_text_contents()
    assert "200%" in loads and "100%" in loads
    over = page.locator('#chartSvg .bar.load[data-percent="200"] rect').first
    assert "229, 57, 53" in over.evaluate("(r) => getComputedStyle(r).fill") or over.get_attribute("fill") == "#e53935"
    anna.locator(".caret").click()
    expect(page.locator("#tableBody .trow", has_text="FD-3 Signed contracts archive")).to_have_count(1)
    page.locator("#tableHead .filter[data-col=r_name]").fill("anna")
    expect(page.locator("#tableBody .trow:not(.context)")).to_have_count(1)
    page.keyboard.press("Escape")
    page.locator("#allocatedOnly").uncheck()
    assert page.locator("#tableBody .trow").count() > 2  # everyone assignable, allocated or not
    page.keyboard.press("r")
    expect(page.locator("[data-mode=tasks]")).to_have_attribute("aria-pressed", "true")


def test_edit_in_ganttproject(page: Page, viewer: Viewer, store: StreamStore, opened: list[Target]) -> None:
    page.click("#edit")
    expect(page.locator("#flash")).to_contain_text("Opened in GanttProject")
    assert [t.path for t in opened] == [store.latest_link("digital-signature").absolute()]
    page.once("dialog", lambda dialog: dialog.accept())  # "already open on this file: open another window?"
    page.click("#edit")
    expect(page.locator("#flash")).to_contain_text("Opened in GanttProject")
    assert len(opened) == 2
    viewer.targets[1] = Target(store.latest("digital-signature").gan, "v001", editable=False)
    page.reload()
    page.wait_for_selector("#chartSvg .bar")
    page.locator("#tab-1").click()
    expect(page.locator("#edit")).to_be_disabled()
    expect(page.locator("#edit")).to_have_attribute("title", re.compile("never changed"))


def test_every_bar_ends_with_its_last_working_day(page: Page) -> None:
    """The right edge of each bar is the end of its last working day, never the following weekend."""
    mismatches = page.evaluate(
        """async () => {
            const view = await (await fetch('/api/gantts/0')).json();
            const day = 86400000, utc = (iso) => Date.parse(iso + 'T00:00:00Z');
            const first = [...document.querySelectorAll('#chartSvg .bar')].find((g) => !g.querySelector('path'));
            const task0 = view.tasks.find((t) => String(t.id) === first.dataset.id);
            const rect0 = first.querySelector('rect.fill');
            const width = Number(rect0.getAttribute('width')) / ((utc(task0.end) - utc(task0.start)) / day);
            const x0 = Number(rect0.getAttribute('x')) - ((utc(task0.start) - utc(view.start)) / day) * width;
            const wrong = [];
            for (const g of document.querySelectorAll('#chartSvg .bar')) {
                const task = view.tasks.find((t) => String(t.id) === g.dataset.id);
                const rect = g.querySelector('rect.fill');
                if (!rect || task.milestone) continue;
                const right = Number(rect.getAttribute('x')) + Number(rect.getAttribute('width'));
                const expected = x0 + ((utc(task.last) + day - utc(view.start)) / day) * width;
                if (Math.abs(right - expected) > 0.5) wrong.push(`${task.key || task.name}: ${right} != ${expected}`);
            }
            return wrong;
        }"""
    )
    assert mismatches == []


TH = "#tableHead .th"


def file_columns(store: StreamStore) -> list[tuple[str, str]]:
    """(id, width) of the task table saved in the latest .gan."""
    root = etree.parse(str(store.latest("digital-signature").gan)).getroot()
    return [(f.get("id", ""), f.get("width", "")) for f in root.findall("view[@id='gantt-chart']/field")]


def saved(page: Page) -> None:
    expect(page.locator("#flash")).to_contain_text("Columns saved in the .gan")
    page.evaluate("() => { document.getElementById('flash').textContent = ''; }")


def test_moving_a_column_saves_the_order_in_the_gan(page: Page, store: StreamStore) -> None:
    page.drag_and_drop(TH + "[data-col=tpd6]", TH + "[data-col=tpc3]", target_position={"x": 4, "y": 20})
    saved(page)
    ids = [i for i, _ in file_columns(store)]
    assert ids[:4] == ["tpc0", "tpd3", "tpd6", "tpc3"]  # Duration dropped before Assignee
    expect(page.locator("#tableHead .th").nth(2)).to_have_attribute("data-col", "tpd6")
    page.locator("#tableHead .th[data-col=tpc0]").focus()
    page.keyboard.press("Alt+ArrowRight")
    saved(page)
    assert [i for i, _ in file_columns(store)][:3] == ["tpd3", "tpc0", "tpd6"]
    expect(page.locator("#tableHead .th[data-col=tpc0]")).to_be_focused()


def test_resizing_and_hiding_are_saved_too(page: Page, store: StreamStore) -> None:
    widths = dict(file_columns(store))
    handle = page.locator("#tableHead .th[data-col=tpd3] .resize").bounding_box()
    assert handle is not None
    page.mouse.move(handle["x"] + 4, handle["y"] + 20)
    page.mouse.down()
    page.mouse.move(handle["x"] + 44, handle["y"] + 20, steps=4)
    page.mouse.up()
    saved(page)
    assert int(dict(file_columns(store))["tpd3"]) == int(widths["tpd3"]) + 40
    page.click("#columnsButton")
    page.locator("#columnsMenu label", has_text="Notes").locator("input").uncheck()
    saved(page)
    assert "tpd15" not in dict(file_columns(store))
    expect(page.locator("#columnsMenu")).to_be_visible()  # the menu stays open for more changes
    page.locator("#columnsMenu label", has_text="Story points").locator("input").check()
    saved(page)
    assert [i for i, _ in file_columns(store)][-1] == "tpc4"  # a column shown again goes at the end


def test_the_cross_of_a_baseline_deletes_it_from_the_gan(page: Page, store: StreamStore) -> None:
    page.click("#baselinesButton")
    menu = page.locator("#baselinesMenu")
    expect(menu.locator(".baseline-row", has_text="Stream created").locator(".baseline-delete")).to_have_count(0)
    page.once("dialog", lambda dialog: dialog.accept())
    menu.locator(".baseline-row", has_text="Week 2026-W43").locator(".baseline-delete").click()
    expect(menu.locator(".baseline-row")).to_have_count(1)
    expect(page.locator("#flash")).to_contain_text('Baseline "Week 2026-W43" deleted')
    names = [b.get("name") for b in etree.parse(str(store.latest("digital-signature").gan)).iter("previous-tasks")]
    assert names == ["Stream created"]


def test_an_older_version_keeps_its_layout_in_the_browser(page: Page, viewer: Viewer, store: StreamStore) -> None:
    viewer.targets[1] = Target(store.latest("digital-signature").gan, "v001", editable=False)
    before = file_columns(store)
    page.reload()
    page.wait_for_selector("#chartSvg .bar")
    page.locator("#tab-1").click()
    page.drag_and_drop(TH + "[data-col=tpd3]", TH + "[data-col=tpc0]", target_position={"x": 4, "y": 20})
    expect(page.locator("#tableHead .th").first).to_have_attribute("data-col", "tpd3")
    assert file_columns(store) == before  # history is never changed
    page.click("#columnsButton")
    expect(page.locator("#columnsMenu")).to_contain_text("kept in this browser only")


def test_rows_carry_the_status_color_of_their_bar(page: Page, store: StreamStore) -> None:
    rows = page.evaluate(
        """async () => {
            const view = await (await fetch('/api/gantts/0')).json();
            return [...document.querySelectorAll('#tableBody .trow')].map((row) => {
                const task = view.tasks.find((t) => String(t.id) === row.dataset.id);
                return [task.status_color, row.classList.contains('toned'), row.style.getPropertyValue('--tone')];
            });
        }"""
    )
    assert rows and all(toned and tone == color for color, toned, tone in rows if color)
    edit_by_hand(store.latest("digital-signature").gan, "FD-21", color="#E53935")  # late: red on the bar
    row = page.locator("#tableBody .trow", has=page.locator(".td.key", has_text="FD-21"))
    key = row.locator(".td.key")
    expect(key).to_have_attribute("style", re.compile(r"--alert:\s*#E53935"), timeout=5000)
    expect(key).to_have_class(re.compile(r"\balert\b"))
    assert row.evaluate("(r) => r.style.getPropertyValue('--tone')").lower() != "#e53935"  # the row keeps the status
    alerts = page.evaluate(
        """async () => (await (await fetch('/api/gantts/0')).json()).tasks
            .filter((t) => t.color !== t.status_color).length"""
    )
    assert page.locator("#tableBody .td.key.alert").count() == alerts  # one per red or orange bar
    edit_by_hand(store.latest("digital-signature").gan, "FD-3", color="red;background:url(x)")  # not a plain color
    expect(page.locator("#tableBody")).to_contain_text("Signed contracts archive")
    row = page.locator("#tableBody .trow", has_text="Signed contracts archive")
    expect(row).not_to_have_class(re.compile(r"\btoned\b"), timeout=5000)


def set_status_and_note(store: StreamStore, key: str, status: str, note: str | None = None) -> None:
    """As a pull writes them: the Status column and the application section of the note."""
    path = store.latest("digital-signature").gan
    tree = etree.parse(str(path), etree.XMLParser(strip_cdata=False))
    [status_id] = tree.xpath("//taskproperty[@name='Status']/@id")
    [task] = tree.xpath(f"//task[customproperty[@taskproperty-id='tpc0' and @value='{key}']]")
    task.find(f"customproperty[@taskproperty-id='{status_id}']").set("value", status)
    if note is not None:
        for old in task.findall("notes"):
            task.remove(old)
        element = etree.Element("notes")
        element.text = etree.CDATA(note)
        task.insert(0, element)
    tree.write(str(path), xml_declaration=True, encoding="UTF-8")


def test_under_review_shows_only_the_tickets_in_review(page: Page, store: StreamStore) -> None:
    set_status_and_note(store, "FD-21", "Under Review")
    page.reload()
    page.wait_for_selector("#chartSvg .bar")
    page.click("#underReview")
    expect(page.locator("#underReview")).to_have_attribute("aria-pressed", "true")
    assert [key for _, key, _ in table_rows(page)] == ["FD-1", "FD-2", "FD-21"]  # with its ancestors
    assert page.locator("#tableBody .trow.context").count() == 2
    expect(page.locator("#status")).to_contain_text("Show all, not only in review")
    page.keyboard.press("u")
    expect(page.locator("#underReview")).to_have_attribute("aria-pressed", "false")
    assert "FD-22" in [key for _, key, _ in table_rows(page)]


def test_a_flagged_ticket_has_a_red_flag_before_its_name(page: Page, store: StreamStore) -> None:
    line = "Flagged (Impedimento) since 2026-10-20: Storage not available"
    set_status_and_note(store, "FD-3", "In Progress", f"Customer call\n\n[jira-gantt]\n{line}\n[/jira-gantt]")
    page.reload()
    page.wait_for_selector("#chartSvg .bar")
    row = page.locator("#tableBody .trow", has=page.locator(".td.key", has_text="FD-3"))
    expect(row.locator(".td.name .flag")).to_have_attribute("title", line)
    expect(row.locator(".td.name .label")).to_have_text("Signed contracts archive")  # the name is not changed
    assert page.locator("#tableBody .flag").count() == 1

    set_status_and_note(store, "FD-3", "In Progress", "Customer call")  # the flag removed at the next pull
    page.reload()
    page.wait_for_selector("#chartSvg .bar")
    expect(page.locator("#tableBody .flag")).to_have_count(0)


def test_filters_are_filled_with_their_color_when_on(page: Page) -> None:
    background = lambda selector: page.locator(selector).evaluate("e => getComputedStyle(e).backgroundColor")  # noqa: E731
    page.click("#inProgress")
    page.click("#underReview")
    assert background("#inProgress") == "rgb(30, 136, 229)"  # #1E88E5, blue
    assert background("#underReview") == "rgb(142, 36, 170)"  # #8E24AA, purple
    page.keyboard.press("u")
    assert background("#underReview") != "rgb(142, 36, 170)"


def test_critical_shows_the_tasks_without_float(page: Page) -> None:
    critical = page.evaluate("() => [...document.querySelectorAll('#chartSvg .bar.critical')].map((b) => b.dataset.id)")
    assert critical  # the example has a critical path, outlined
    page.keyboard.press("c")
    expect(page.locator("#criticalOnly")).to_have_attribute("aria-pressed", "true")
    shown = page.locator("#tableBody .trow:not(.context)").evaluate_all("rows => rows.map((r) => r.dataset.id)")
    assert set(shown) == set(critical)
    expect(page.locator("#status")).to_contain_text("Show all, not only critical")
    page.click("#showAllCritical")
    expect(page.locator("#criticalOnly")).to_have_attribute("aria-pressed", "false")


def test_an_issue_in_review_shows_development_wait_and_test(page: Page, store: StreamStore) -> None:
    """FD-21 developed from Thu 15 October, in review since Tue 20, its test planned on Mon 2 November for 2 days."""
    path = store.latest("digital-signature").gan
    tree = etree.parse(str(path), etree.XMLParser(strip_cdata=False))
    ids = {p.get("name"): p.get("id") for p in tree.iter("taskproperty")}
    [task] = tree.xpath("//task[customproperty[@taskproperty-id='tpc0' and @value='FD-21']]")
    values = {"Status": "Under Review", "Under review since": "2026-10-20", "Test planned on": "2026-11-02",
              "Test days": "2"}  # fmt: skip
    for name, value in values.items():
        found = task.find(f"customproperty[@taskproperty-id='{ids[name]}']")
        if found is None:
            found = etree.SubElement(task, "customproperty", {"taskproperty-id": ids[name]})
        found.set("value", value)
    tree.write(str(path), xml_declaration=True, encoding="UTF-8")
    page.reload()
    page.wait_for_selector("#chartSvg .bar")
    bar = page.locator(f"#chartSvg .bar[data-id='{task.get('id')}']")
    expect(bar.locator("rect.fill").first).to_have_attribute("fill", "#43A047")  # development: done
    expect(bar.locator("line.test-wait")).to_have_count(1)  # the wait: no bar
    expect(bar.locator("rect.fill.test")).to_have_attribute("fill", re.compile("#8E24AA|#E53935|#FB8C00"))
    expect(bar.locator("rect.fill.test title")).to_have_text("Test planned on 2026-11-02, 2 days")


def test_type_icons_before_the_names_and_status_colors_on_parent_bars(page: Page) -> None:
    row = lambda key: page.locator("#tableBody .trow", has=page.locator(".td.key", has_text=re.compile(f"^{key}$")))  # noqa: E731
    expect(row("FD-1").locator(".type-icon title")).to_have_text("Epic")
    expect(row("FD-2").locator(".type-icon title")).to_have_text("Story")
    expect(row("FD-21").locator(".type-icon title")).to_have_text("Sub-task")
    epic_id = row("FD-1").get_attribute("data-id")
    epic = page.locator(f"#chartSvg .bar[data-id='{epic_id}'] .fill").first.get_attribute("fill") or ""
    assert epic.upper() in {"#1E88E5", "#FB8C00", "#E53935", "#9E9E9E", "#8E24AA"}  # its status color, not neutral


def test_the_global_tab_shows_every_stream_with_sub_tasks_collapsed(page: Page) -> None:
    tabs = page.locator("#tabs .tab")
    expect(tabs).to_have_count(3)
    expect(tabs.last).to_contain_text("All streams")
    tabs.last.click()
    expect(page.locator("#tableBody .trow .type-icon[aria-label='Stream']")).to_have_count(2)
    names = page.locator("#tableBody .trow .td.name .label").all_text_contents()
    assert names.count("Digital signature") == 4 and "Contract signing" in names  # each stream and its epic FD-1
    assert "Signing service" not in names  # FD-21, a sub-task of FD-2: collapsed
    expect(page.locator("#chartSvg .bar")).to_have_count(page.locator("#tableBody .trow").count())
    expect(page.locator("#status")).to_contain_text("2 streams")
    expect(page.locator("#edit")).to_be_disabled()
    expect(page.locator("#push")).to_have_count(0)


def test_the_global_resources_sum_the_load_of_every_stream(page: Page, store: StreamStore) -> None:
    overload(store)
    page.locator("#tabs .tab").last.click()
    page.click("[data-mode='resources']")
    anna = page.locator("#tableBody .trow", has_text="Anna Verdi")
    expect(anna).to_contain_text("400%")  # 200% on Monday, in both tabs (the same file twice)


def test_open_adds_a_stream_and_the_global_view_follows(page: Page, client: JiraClient, settings: Settings) -> None:
    second_stream(client, settings)
    page.click("#openButton")
    item = page.locator("#openMenu [data-slug='archive-migration']")
    expect(item).to_contain_text("Archive migration")
    expect(page.locator("#openMenu .item.done")).to_contain_text("Digital signature")
    item.click()
    tabs = page.locator("#tabs .tab")
    expect(tabs).to_have_count(4)
    expect(page.locator("#tab-2")).to_have_attribute("aria-selected", "true")
    expect(page.locator("#tab-2")).to_contain_text("Archive migration")
    expect(tabs.last).to_contain_text("All streams")
    tabs.last.click()
    expect(page.locator("#status")).to_contain_text("3 streams")


def test_open_pull_and_push_are_attached_and_tinted(page: Page) -> None:
    group = page.locator(".seg.actions button")
    expect(group).to_have_text(["Open", "PULL", "PUSH"])
    pull, push = page.locator("#pull"), page.locator("#push")
    colors = [b.evaluate("(b) => getComputedStyle(b).backgroundColor") for b in (pull, push)]
    # light blue and red, tinted: never the full colors
    assert colors[0] != colors[1] and not {"rgb(3, 155, 229)", "rgb(229, 57, 53)"} & set(colors)
    boxes = [b.bounding_box() for b in (page.locator("#openButton"), pull, push)]
    assert all(abs(a["x"] + a["width"] - b["x"]) < 2 for a, b in itertools.pairwise(boxes))  # attached


def test_pull_on_the_global_tab_pulls_every_stream(page: Page) -> None:
    page.locator("#tabs .tab").last.click()
    page.click("#pull")
    expect(page.locator("#outcome h2")).to_have_text("Pull of 1 stream: 1 done", timeout=10000)
    expect(page.locator("#outcome .console")).to_contain_text("=== digital-signature ===")
    expect(page.locator("#tab-0 .version")).to_have_text("v002")


def test_the_x_closes_a_stream_tab_but_never_all_streams(page: Page) -> None:
    tabs = page.locator("#tabs .tab")
    expect(page.locator("#tabs .tab.global .tab-close")).to_have_count(0)
    expect(page.locator("#tab-0 .tab-close")).to_have_count(1)
    page.click("#tab-0 .tab-close")
    expect(tabs).to_have_count(2)
    expect(page.locator("#tab-1")).to_have_attribute("aria-selected", "true")
    expect(page.locator("#tabs .tab-close")).to_have_count(0)  # the last stream stays
    page.click("#openButton")
    page.locator("#openMenu [data-slug='digital-signature']").click()
    expect(tabs).to_have_count(3)
    expect(page.locator("#tab-0")).to_have_attribute("aria-selected", "true")


def test_the_global_baselines_are_a_tree_chosen_stream_by_stream(page: Page) -> None:
    page.locator("#tabs .tab").last.click()
    page.click("#baselinesButton")
    branches = page.locator("#baselinesMenu details.tree")
    expect(branches).to_have_count(2)  # one per stream, each with its own baselines
    expect(branches.first.locator("summary")).to_contain_text("Digital signature")
    expect(branches.first.locator("summary .meta")).to_have_text("1/2")  # the latest weekly one of each stream
    expect(page.locator("#baselinesButton .meta")).to_have_text("2/4")
    rows = page.locator("#tableBody .trow").count()
    expect(page.locator("#chartSvg rect.baseline")).to_have_count(rows)  # one lane, its stream's, under each bar
    branches.nth(1).locator("input").first.check()  # "Stream created" of the second stream only
    expect(page.locator("#baselinesMenu details.tree").nth(1).locator("summary .meta")).to_have_text("2/2")
    expect(page.locator("#baselinesMenu details.tree").first.locator("summary .meta")).to_have_text("1/2")
    second = page.locator("#tableBody .trow").count() // 2
    assert page.locator("#chartSvg rect.baseline").count() == rows + second
    page.locator("#baselinesMenu details.tree").first.locator("summary").click()  # closed, and it stays closed
    page.locator("#baselinesMenu details.tree").nth(1).locator("input").first.uncheck()
    expect(page.locator("#baselinesMenu details.tree").first).not_to_have_attribute("open", "")


def test_the_legend_opens_from_the_status_bar(page: Page) -> None:
    legend = page.locator("#legend")
    expect(legend).to_be_hidden()
    page.click("#legendButton")
    expect(legend).to_be_visible()
    expect(page.locator("#legendButton")).to_have_attribute("aria-expanded", "true")
    for text in ("Behind schedule", "In review", "Critical path", "Baselines", "Overloaded", "Red flag"):
        expect(legend).to_contain_text(text, ignore_case=True)
    page.reload()  # remembered in the browser
    page.wait_for_selector("#chartSvg .bar")
    expect(legend).to_be_visible()
    page.keyboard.press("Escape")
    expect(legend).to_be_hidden()
    page.keyboard.press("l")
    expect(legend).to_be_visible()
    page.click("#closeLegend")
    expect(legend).to_be_hidden()


def test_a_folder_shows_one_tab_per_file_without_pull_or_push(browser: Browser, folder_viewer: Viewer) -> None:
    context = browser.new_context(viewport={"width": 1400, "height": 800})
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"http://127.0.0.1:{folder_viewer.port}/")
    page.wait_for_selector("#chartSvg .bar")
    expect(page.locator(".tab")).to_have_count(3)
    expect(page.locator(".tab").last).to_contain_text("All files")
    assert page.locator("#pull, #push").count() == 0
    expect(page.locator("#toolbar")).to_contain_text("No pull or push")
    page.click("#openButton")
    expect(page.locator("#openMenu")).to_contain_text("Every file is already in this page.")
    page.locator(".tab").last.click()
    page.wait_for_selector("#chartSvg .bar")
    assert page.locator("#pull, #push").count() == 0  # the global tab pulls only streams
    context.close()
    assert errors == []
