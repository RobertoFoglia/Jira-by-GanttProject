from datetime import date

from lxml import etree

from jira_gantt.gan.reader import GanFile, parse_tree
from jira_gantt.services.risk import ChronicSlip, chronic_slips, critical_tasks, schedule_index
from jira_gantt.workdays import WorkCalendar

CAL = WorkCalendar()
MONDAY = date(2026, 11, 2)


def gan(tasks: str, baselines: str = "") -> GanFile:
    """A small `.gan`: tasks as `<task>` elements (Jira ID in the `key` attribute), baselines as `<previous-tasks>`."""
    xml = f"""<project name="Stream"><tasks>
        <taskproperties><taskproperty id="tpc0" name="Jira ID" type="custom" valuetype="text"/></taskproperties>
        {tasks}</tasks><previous>{baselines}</previous></project>"""
    tree = etree.ElementTree(etree.fromstring(xml))
    for task in tree.iter("task"):
        if key := task.attrib.pop("key", None):
            etree.SubElement(task, "customproperty", {"taskproperty-id": "tpc0", "value": key})
    return parse_tree(tree)


def t(task_id: int, start: str, duration: int, complete: int = 0, depends: str = "", children: str = "") -> str:
    return (f'<task id="{task_id}" key="P-{task_id}" name="T{task_id}" start="{start}" duration="{duration}" '
            f'complete="{complete}">{depends}{children}</task>')  # fmt: skip


def fs(successor: int, kind: int = 2, lag: int = 0) -> str:
    return f'<depend id="{successor}" type="{kind}" difference="{lag}" hardness="Strong"/>'


def test_the_longest_chain_is_critical() -> None:
    """A (3d) → B (2d) → C (3d), Mon 2 → Wed 11; D (2d) in parallel has float."""
    plan = gan(
        t(1, "2026-11-02", 3, depends=fs(2))
        + t(2, "2026-11-05", 2, depends=fs(3))
        + t(3, "2026-11-09", 3)
        + t(4, "2026-11-02", 2)
    )
    assert critical_tasks(plan, CAL) == {1, 2, 3}


def test_lags_and_other_dependency_types() -> None:
    # A (2d) SS+1 → B (4d): B starts one day after A and ends last, so A cannot start later: no float
    plan = gan(t(1, "2026-11-02", 2, depends=fs(2, kind=1, lag=1)) + t(2, "2026-11-03", 4))
    assert critical_tasks(plan, CAL) == {1, 2}
    # A (2d) FF → B (4d, same end + 2 days): A could finish two days later
    plan = gan(t(1, "2026-11-02", 2, depends=fs(2, kind=3)) + t(2, "2026-11-02", 4))
    assert critical_tasks(plan, CAL) == {2}


def test_closed_tasks_are_never_critical_and_summaries_follow_their_children() -> None:
    plan = gan(t(10, "2026-11-02", 5, children=t(1, "2026-11-02", 2, complete=100) + t(2, "2026-11-04", 3)))
    assert critical_tasks(plan, CAL) == {2, 10}


def test_schedule_index_and_forecast() -> None:
    """Baseline: 10 days from Mon 2; on Fri 6 (4 days elapsed) 40% is expected, 20% done: SPI 0.5, twice as long."""
    plan = gan(
        t(10, "2026-11-02", 10, children=t(1, "2026-11-02", 10, complete=20)),
        '<previous-tasks name="Week 2026-W45">'
        '<previous-task id="1" start="2026-11-02" duration="10"/></previous-tasks>',
    )
    stream, epic = schedule_index(plan, "Week 2026-W45", date(2026, 11, 6), CAL)
    assert (epic.key, epic.earned, epic.planned, epic.spi) == ("P-10", 20, 40, 0.5)
    assert epic.forecast_end == date(2026, 11, 27)  # 20 working days from Mon 2: Fri 27
    assert stream.spi == 0.5
    before = schedule_index(plan, "Week 2026-W45", date(2026, 11, 1), CAL)[1]
    assert (before.planned, before.spi, before.forecast_end) == (0, None, None)  # nothing planned yet


def test_chronic_slip_needs_consecutive_weeks() -> None:
    weeks = "".join(
        f'<previous-tasks name="Week 2026-W{w}"><previous-task id="1" start="2026-11-02" duration="{d}"/>'
        f'<previous-task id="2" start="2026-11-02" duration="{d2}"/></previous-tasks>'
        for w, d, d2 in ((44, 3, 3), (45, 4, 5), (46, 5, 4))
    )
    plan = gan(t(1, "2026-11-02", 7) + t(2, "2026-11-02", 6), weeks)
    # P-1: 3 → 4 → 5 → 7, later every week: three weeks, 4 days lost; P-2: 3 → 5 → 4 → 6, only the last week
    assert chronic_slips(plan, CAL) == [ChronicSlip("P-1", "T1", 3, 4)]
