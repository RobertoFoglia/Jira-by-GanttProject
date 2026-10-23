from datetime import date
from pathlib import Path

import pytest

from jira_gantt.models.stream import Perimeter, StreamDefinition
from jira_gantt.services.streams import StreamError, StreamStore, write_new
from tests.conftest import NOW


@pytest.fixture
def store(tmp_path: Path) -> StreamStore:
    return StreamStore(tmp_path / "streams")


def definition(**changes: object) -> StreamDefinition:
    data: dict[str, object] = {
        "slug": "firma-digitale",
        "nome": "Firma digitale",
        "perimetro": Perimeter(ticket=["FD-1"]),
        "creato_il": NOW,
        **changes,
    }
    return StreamDefinition.model_validate(data)


def test_first_version_name(store: StreamStore) -> None:
    version = store.next_version("firma-digitale", date(2026, 10, 22))
    assert version.label == "v001"
    assert version.gan.name == "firma-digitale-v001-2026-10-22.gan"
    assert version.snapshot.name == "firma-digitale-v001-2026-10-22.export.json"
    assert version.report.name == "firma-digitale-v001-2026-10-22.diff.md"


def test_versions_are_numbered_progressively(store: StreamStore) -> None:
    folder = store.directory("firma-digitale")
    folder.mkdir(parents=True)
    for name in ["firma-digitale-v001-2026-10-22.gan", "firma-digitale-v002-2026-10-22.gan", "altro.gan"]:
        (folder / name).write_text("")
    assert [v.number for v in store.versions("firma-digitale")] == [1, 2]
    assert store.next_version("firma-digitale", date(2026, 10, 29)).gan.name == "firma-digitale-v003-2026-10-29.gan"


def test_definition_round_trip_and_no_duplicates(store: StreamStore) -> None:
    store.create_directory(definition(descrizione="Contratti online", data_partenza=date(2026, 11, 2)))
    loaded = store.load("firma-digitale")
    assert loaded.name == "Firma digitale"
    assert loaded.perimeter.tickets == ["FD-1"]
    assert loaded.start_date == date(2026, 11, 2)
    with pytest.raises(StreamError, match="esiste già"):
        store.create_directory(definition())


def test_toml_uses_italian_keys(store: StreamStore) -> None:
    store.create_directory(definition(perimetro=Perimeter(jql='project = FD AND labels = "firma"')))
    text = (store.directory("firma-digitale") / "stream.toml").read_text()
    assert 'nome = "Firma digitale"' in text
    assert "[perimetro]" in text
    assert "jql = " in text
    assert "ticket" not in text


def test_write_new_never_overwrites(tmp_path: Path) -> None:
    target = tmp_path / "file.gan"
    write_new(target, b"prima")
    with pytest.raises(StreamError, match="non si sovrascrive"):
        write_new(target, b"dopo")
    assert target.read_bytes() == b"prima"
