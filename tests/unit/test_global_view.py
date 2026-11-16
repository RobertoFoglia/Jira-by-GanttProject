from jira_gantt.services.global_view import STREAM_COLOR, TITLE, global_view
from jira_gantt.services.streams import StreamStore
from jira_gantt.services.view import GanttView
from tests.unit.test_view import gan_view_of, overload


def second_stream(view: GanttView) -> GanttView:
    """The same plan as another stream, whose "Status" column has another custom id and whose GanttProject columns were
    saved by GanttProject in Italian ("Nome", as GanttProject 3.3 writes them)."""
    status = next(c for c in view.columns if c.name == "Status")
    renamed = {status.id: {"id": "tpc99"}, "tpd3": {"name": "Nome"}}
    columns = [c.model_copy(update=renamed[c.id]) if c.id in renamed else c for c in view.columns]
    tasks = [
        t.model_copy(update={"values": {("tpc99" if k == status.id else k): v for k, v in t.values.items()}})
        for t in view.tasks
    ]
    return view.model_copy(update={"title": "Archive migration", "columns": columns, "tasks": tasks})


def test_every_stream_is_a_row_with_its_tasks_below(store: StreamStore) -> None:
    one = gan_view_of(store)
    two = second_stream(one)
    view = global_view([one, two])
    assert (view.title, view.slug, view.schedule) == (TITLE, None, "2 streams")
    ids = [task.id for task in view.tasks]
    assert len(ids) == len(set(ids)) == 2 * len(one.tasks) + 2  # no collision, one row per stream
    first, second = (task for task in view.tasks if task.kind == "stream")
    assert (first.name, second.name, first.level, first.parent, first.color) == (
        "Digital signature", "Archive migration", 0, None, STREAM_COLOR)  # fmt: skip
    assert first.start == min(t.start for t in one.tasks) and first.end == max(t.end for t in one.tasks)
    below = [task for task in view.tasks if task.stream == "Archive migration" and task.kind != "stream"]
    roots = [task for task in below if task.parent == second.id]
    assert roots and all(task.level == 1 for task in roots)
    assert {task.id for task in view.tasks} >= {dep.successor for dep in view.dependencies}
    work = [t for t in one.tasks if not t.summary and not t.milestone]
    expected = round(sum(t.complete * t.duration for t in work) / sum(t.duration for t in work))
    assert first.complete == expected


def test_columns_are_matched_by_name(store: StreamStore) -> None:
    one = gan_view_of(store)
    view = global_view([one, second_stream(one)])
    status = next(c.id for c in one.columns if c.name == "Status")
    story = [t for t in view.tasks if t.key == "FD-3"]
    assert len(story) == 2 and story[0].values[status] == story[1].values[status] != ""


def test_ganttproject_columns_are_matched_by_id_whatever_their_language(store: StreamStore) -> None:
    one = gan_view_of(store)
    view = global_view([second_stream(one), one])  # the first stream in Italian, the second in English
    assert [t.values["tpd3"] for t in view.tasks if t.key == "FD-3"] == ["Signed contracts archive"] * 2
    assert all(t.values["tpd3"] == t.name for t in view.tasks)  # stream rows too


def test_baselines_stay_those_of_their_stream(store: StreamStore) -> None:
    one = gan_view_of(store)
    view = global_view([one, second_stream(one)])
    assert [(b.stream, b.name, b.key) for b in view.baselines] == [
        ("Digital signature", "Stream created", "0:Stream created"),
        ("Digital signature", "Week 2026-W43", "0:Week 2026-W43"),
        ("Archive migration", "Stream created", "1:Stream created"),
        ("Archive migration", "Week 2026-W43", "1:Week 2026-W43"),
    ]
    first, _, second, _ = view.baselines
    assert len(first.tasks) == len(one.baselines[0].tasks) + 1  # its tasks and the stream row
    assert {t.stream for t in view.tasks if t.id in first.tasks} == {"Digital signature"}
    assert not set(first.tasks) & set(second.tasks)


def test_the_load_of_a_person_is_summed_over_the_streams(store: StreamStore) -> None:
    overload(store)
    one = gan_view_of(store)
    view = global_view([one, second_stream(one)])
    anna = next(r for r in view.resources if r.name == "Anna Verdi")
    assert len(anna.assignments) == 6
    assert [(s.start.isoformat(), s.percent) for s in anna.load] == [("2026-10-26", 400.0), ("2026-10-27", 200.0)]
    assert anna.peak == 400.0
    assert len(view.resources) == len(one.resources)  # the same people, once
