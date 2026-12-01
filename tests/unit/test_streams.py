from datetime import date
from pathlib import Path

import pytest

from jira_gantt.models.jira import StatusCategory
from jira_gantt.models.stream import Perimeter, StreamDefinition
from jira_gantt.services.streams import StreamError, StreamStore, write_new
from tests.conftest import NOW, requires_symlinks


@pytest.fixture
def store(tmp_path: Path) -> StreamStore:
    return StreamStore(tmp_path / "streams")


def definition(**changes: object) -> StreamDefinition:
    data: dict[str, object] = {
        "slug": "digital-signature",
        "name": "Digital signature",
        "perimeter": Perimeter(tickets=["FD-1"]),
        "created_at": NOW,
        **changes,
    }
    return StreamDefinition.model_validate(data)


def test_first_version_name(store: StreamStore) -> None:
    version = store.next_version("digital-signature", date(2026, 10, 22))
    assert version.label == "v001"
    assert version.gan.name == "digital-signature-v001-2026-10-22.gan"
    assert version.snapshot.name == "digital-signature-v001-2026-10-22.export.json"
    assert version.report.name == "digital-signature-v001-2026-10-22.diff.md"


def test_versions_are_numbered_progressively(store: StreamStore) -> None:
    folder = store.directory("digital-signature")
    folder.mkdir(parents=True)
    for name in ["digital-signature-v001-2026-10-22.gan", "digital-signature-v002-2026-10-22.gan", "other.gan"]:
        (folder / name).write_text("")
    assert [v.number for v in store.versions("digital-signature")] == [1, 2]
    assert (
        store.next_version("digital-signature", date(2026, 10, 29)).gan.name == "digital-signature-v003-2026-10-29.gan"
    )


@requires_symlinks
def test_versions_of_the_older_layout_move_into_history(store: StreamStore) -> None:
    folder = store.directory("digital-signature")
    folder.mkdir(parents=True)
    for suffix in (".gan", ".export.json", ".plan.json", ".diff.md"):
        (folder / f"digital-signature-v001-2026-10-22{suffix}").write_text(suffix)
    (folder / "digital-signature-latest.gan").symlink_to("digital-signature-v001-2026-10-22.gan")
    assert [v.label for v in store.versions("digital-signature")] == ["v001"]

    new = store.next_version("digital-signature", date(2026, 10, 29))
    assert new.gan.parent == store.history("digital-signature")
    write_new(new.gan, b"v002")
    write_new(new.report, b"report v002")
    assert store.publish_latest("digital-signature", new) is None

    history = sorted(p.name for p in store.history("digital-signature").iterdir())
    assert len(history) == 6 and all(name.startswith("digital-signature-v00") for name in history)
    assert sorted(p.name for p in folder.iterdir()) == [
        "digital-signature-latest.diff.md",
        "digital-signature-latest.gan",
        "history",
    ]
    assert (folder / "digital-signature-latest.gan").read_bytes() == b"v002"
    assert (folder / "digital-signature-latest.diff.md").read_bytes() == b"report v002"
    assert [v.label for v in store.versions("digital-signature")] == ["v001", "v002"]


def test_latest_gan_that_is_a_regular_file_is_left_alone(store: StreamStore) -> None:
    folder = store.directory("digital-signature")
    folder.mkdir(parents=True)
    (folder / "digital-signature-latest.gan").write_text("edited by hand")
    version = store.next_version("digital-signature", date(2026, 10, 22))
    write_new(version.gan, b"v001")
    warning = store.publish_latest("digital-signature", version)
    assert warning is not None and "regular file" in warning
    assert (folder / "digital-signature-latest.gan").read_text() == "edited by hand"


def test_definition_round_trip_and_no_duplicates(store: StreamStore) -> None:
    store.create_directory(definition(description="Online contracts", start_date=date(2026, 11, 2)))
    loaded = store.load("digital-signature")
    assert loaded.name == "Digital signature"
    assert loaded.perimeter.tickets == ["FD-1"]
    assert loaded.start_date == date(2026, 11, 2)
    with pytest.raises(StreamError, match="already exists"):
        store.create_directory(definition())


def test_toml_uses_english_keys(store: StreamStore) -> None:
    store.create_directory(definition(perimeter=Perimeter(jql='project = FD AND labels = "signature"')))
    text = (store.directory("digital-signature") / "stream.toml").read_text()
    assert 'name = "Digital signature"' in text
    assert "[perimeter]" in text
    assert "jqls = " in text
    assert "tickets" not in text


def test_toml_with_italian_keys_is_still_read(store: StreamStore) -> None:
    folder = store.directory("old-stream")
    folder.mkdir(parents=True)
    (folder / "stream.toml").write_text(
        'nome = "Vecchio stream"\ndescrizione = "Prima della traduzione"\ndata_partenza = 2026-11-02\n'
        'creato_il = 2026-10-23T10:00:00+02:00\n\n[perimetro]\nticket = ["FD-1"]\n'
    )
    loaded = store.load("old-stream")
    assert (loaded.name, loaded.description, loaded.start_date) == (
        "Vecchio stream",
        "Prima della traduzione",
        date(2026, 11, 2),
    )
    assert loaded.perimeter.tickets == ["FD-1"]


def test_write_new_never_overwrites(tmp_path: Path) -> None:
    target = tmp_path / "file.gan"
    write_new(target, b"before")
    with pytest.raises(StreamError, match="never overwritten"):
        write_new(target, b"after")
    assert target.read_bytes() == b"before"


def test_workflow_is_written_and_can_be_edited_by_hand(store: StreamStore) -> None:
    store.create_directory(definition())
    path = store.directory("digital-signature") / "stream.toml"
    text = path.read_text()
    assert "[workflow]" in text
    assert '"Approved"' in text
    path.write_text(text.replace("ready = [", 'ready = [\n    "Validato",'))
    assert store.load("digital-signature").workflow.phase_of("validato", StatusCategory.IN_PROGRESS) == "ready"
