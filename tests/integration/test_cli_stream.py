"""La CLI dall'inizio alla fine, con il finto Jira e il Portachiavi in memoria."""

from pathlib import Path

import pytest
from lxml import etree
from syrupy.assertion import SnapshotAssertion
from typer.testing import CliRunner

from jira_gantt import clock
from jira_gantt.cli import app
from jira_gantt.config import Settings
from jira_gantt.gan import validate
from tests.conftest import JIRA_URL, NOW, TOKEN, FakeJira, MemoryKeyring

runner = CliRunner()


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clock, "now", lambda: NOW)


def stream_dir(settings: Settings) -> Path:
    return settings.streams_dir / "firma-digitale"


@pytest.mark.usefixtures("with_token")
def test_create_stream_from_tickets(settings: Settings, stream_example: FakeJira, snapshot: SnapshotAssertion) -> None:
    result = runner.invoke(app, ["stream", "crea", "Firma digitale", "--ticket", "FD-1", "--descrizione", "Contratti"])

    assert result.exit_code == 0, result.output
    assert "v001" in result.output
    assert "problemi: 0" in result.output
    folder = stream_dir(settings)
    assert sorted(p.name for p in folder.iterdir()) == [
        "firma-digitale-v001-2026-10-22.diff.md",
        "firma-digitale-v001-2026-10-22.export.json",
        "firma-digitale-v001-2026-10-22.gan",
        "stream.toml",
    ]
    gan = folder / "firma-digitale-v001-2026-10-22.gan"
    assert validate(etree.parse(str(gan))) == []
    assert gan.read_text(encoding="utf-8") == snapshot
    report = (folder / "firma-digitale-v001-2026-10-22.diff.md").read_text(encoding="utf-8")
    assert "FD-4 — Notifiche & avvisi <email>" in report
    assert report.rstrip().endswith("problemi: 0")
    assert "Ambra" not in report
    assert "- FD-4 — Notifiche & avvisi <email>: da stimare" in report  # sezione «A rischio»
    assert "| completato | 1 |" in report


@pytest.mark.usefixtures("with_token")
def test_no_file_contains_the_token(settings: Settings, stream_example: FakeJira) -> None:
    runner.invoke(app, ["stream", "crea", "Firma digitale", "-t", "FD-1"])
    for path in stream_dir(settings).iterdir():
        assert TOKEN not in path.read_text(encoding="utf-8"), path.name


@pytest.mark.usefixtures("with_token")
def test_create_stream_from_jql_with_start_date(settings: Settings, stream_example: FakeJira) -> None:
    stream_example.queries["labels = firma"] = ["FD-2"]
    result = runner.invoke(
        app,
        [
            "stream",
            "crea",
            "Firma",
            "--jql",
            "labels = firma",
            "--slug",
            "firma-digitale",
            "--data-partenza",
            "2026-11-02",
        ],
    )
    assert result.exit_code == 0, result.output
    toml = (stream_dir(settings) / "stream.toml").read_text(encoding="utf-8")
    assert 'jql = "labels = firma"' in toml
    assert "data_partenza = 2026-11-02" in toml


@pytest.mark.usefixtures("with_token")
def test_existing_stream_is_not_recreated(settings: Settings, stream_example: FakeJira) -> None:
    assert runner.invoke(app, ["stream", "crea", "Firma digitale", "-t", "FD-1"]).exit_code == 0
    again = runner.invoke(app, ["stream", "crea", "Firma digitale", "-t", "FD-1"])
    assert again.exit_code == 1
    assert "esiste già" in again.output
    assert len(list(stream_dir(settings).glob("*.gan"))) == 1


@pytest.mark.usefixtures("with_token")
@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["stream", "crea", "X"], "una sola delle due"),
        (["stream", "crea", "X", "-t", "FD-1", "--jql", "a"], "una sola delle due"),
        (["stream", "crea", "X", "-t", "FD-99"], "FD-99"),
        (["stream", "crea", "X", "-t", "FD-1", "--data-partenza", "22/10/2026"], "AAAA-MM-GG"),
    ],
)
def test_invalid_requests(settings: Settings, stream_example: FakeJira, args: list[str], message: str) -> None:
    result = runner.invoke(app, args)
    assert result.exit_code == 1
    assert message in result.output
    assert not settings.streams_dir.exists() or not any(settings.streams_dir.iterdir())


def test_missing_token(settings: Settings, stream_example: FakeJira) -> None:
    result = runner.invoke(app, ["stream", "crea", "Firma digitale", "-t", "FD-1"])
    assert result.exit_code == 1
    assert "token imposta" in result.output


def test_token_set_verifies_and_saves(settings: Settings, fake_jira: FakeJira, memory_keyring: MemoryKeyring) -> None:
    result = runner.invoke(app, ["token", "imposta"], input=f"{TOKEN}\n")
    assert result.exit_code == 0, result.output
    assert "Mario Rossi" in result.output
    assert TOKEN not in result.output
    assert memory_keyring.store[("jira-gantt", JIRA_URL)] == TOKEN

    assert "Token valido" in runner.invoke(app, ["token", "verifica"]).output
    assert runner.invoke(app, ["token", "cancella"]).exit_code == 0
    assert memory_keyring.store == {}


def test_rejected_token_is_not_saved(settings: Settings, fake_jira: FakeJira, memory_keyring: MemoryKeyring) -> None:
    result = runner.invoke(app, ["token", "imposta"], input="sbagliato\n")
    assert result.exit_code == 1
    assert "rifiutato" in result.output
    assert memory_keyring.store == {}


def test_missing_jira_url_is_explained(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JIRA_GANTT_JIRA_URL", raising=False)
    monkeypatch.chdir(tmp_path)  # nessun .env

    result = runner.invoke(app, ["token", "verifica"])

    assert result.exit_code == 1
    assert "JIRA_GANTT_JIRA_URL" in result.output
    assert "Traceback" not in result.output
