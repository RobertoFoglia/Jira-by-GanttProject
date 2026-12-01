"""The CLI end to end, with the fake Jira and the in-memory Keychain."""

from pathlib import Path

import pytest
from lxml import etree
from syrupy.assertion import SnapshotAssertion
from typer.testing import CliRunner

from jira_gantt import clock
from jira_gantt.cli import app
from jira_gantt.config import Settings
from jira_gantt.gan import validate
from jira_gantt.services.streams import StreamStore
from jira_gantt.services.targets import resolve_targets
from tests.conftest import JIRA_URL, NOW, TOKEN, FakeJira, MemoryKeyring, requires_symlinks

runner = CliRunner()


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clock, "now", lambda: NOW)


def stream_dir(settings: Settings) -> Path:
    return settings.streams_dir / "digital-signature"


@pytest.mark.usefixtures("with_token")
@requires_symlinks
def test_create_stream_from_tickets(settings: Settings, stream_example: FakeJira, snapshot: SnapshotAssertion) -> None:
    result = runner.invoke(
        app, ["stream", "create", "Digital signature", "--ticket", "FD-1", "--description", "Contracts"]
    )

    assert result.exit_code == 0, result.output
    assert "v001" in result.output
    assert "problems: 0" in result.output
    assert sorted(p.name for p in stream_dir(settings).iterdir()) == [
        "digital-signature-latest.diff.md",
        "digital-signature-latest.gan",
        "history",
        "stream.toml",
    ]
    folder = stream_dir(settings) / "history"
    assert sorted(p.name for p in folder.iterdir()) == [
        "digital-signature-v001-2026-10-22.diff.md",
        "digital-signature-v001-2026-10-22.export.json",
        "digital-signature-v001-2026-10-22.gan",
        "digital-signature-v001-2026-10-22.plan.json",
    ]
    gan = folder / "digital-signature-v001-2026-10-22.gan"
    latest = stream_dir(settings) / "digital-signature-latest.gan"
    assert latest.is_symlink() and latest.resolve() == gan.resolve()
    assert (stream_dir(settings) / "digital-signature-latest.diff.md").read_bytes() == (
        folder / "digital-signature-v001-2026-10-22.diff.md"
    ).read_bytes()
    assert validate(etree.parse(str(gan))) == []
    assert gan.read_text(encoding="utf-8") == snapshot
    report = (folder / "digital-signature-v001-2026-10-22.diff.md").read_text(encoding="utf-8")
    assert "FD-4 — Notifications & alerts <email>" in report
    assert report.rstrip().endswith("problems: 0")
    assert "Amber" not in report
    assert "- FD-4 — Notifications & alerts <email>: to estimate" in report  # "At risk" section
    assert "| done | 1 |" in report


@pytest.mark.usefixtures("with_token")
def test_no_file_contains_the_token(settings: Settings, stream_example: FakeJira) -> None:
    runner.invoke(app, ["stream", "create", "Digital signature", "-t", "FD-1"])
    for path in stream_dir(settings).rglob("*"):
        if path.is_dir():
            continue
        assert TOKEN not in path.read_text(encoding="utf-8"), path.name


@pytest.mark.usefixtures("with_token")
def test_create_stream_from_jql_with_start_date(settings: Settings, stream_example: FakeJira) -> None:
    stream_example.queries["labels = signature"] = ["FD-2"]
    result = runner.invoke(
        app,
        [
            "stream",
            "create",
            "Signature",
            "--jql",
            "labels = signature",
            "--slug",
            "digital-signature",
            "--start-date",
            "2026-11-02",
        ],
    )
    assert result.exit_code == 0, result.output
    toml = (stream_dir(settings) / "stream.toml").read_text(encoding="utf-8")
    assert 'jqls = [\n    "labels = signature",\n]' in toml
    assert "start_date = 2026-11-02" in toml


@pytest.mark.usefixtures("with_token")
def test_existing_stream_is_not_recreated(settings: Settings, stream_example: FakeJira) -> None:
    assert runner.invoke(app, ["stream", "create", "Digital signature", "-t", "FD-1"]).exit_code == 0
    again = runner.invoke(app, ["stream", "create", "Digital signature", "-t", "FD-1"])
    assert again.exit_code == 1
    assert "already exists" in again.output
    assert len(list((stream_dir(settings) / "history").glob("*.gan"))) == 1


@pytest.mark.usefixtures("with_token")
@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["stream", "create", "X"], "at least one ticket or one JQL"),
        (["stream", "create", "X", "-t", "FD-99"], "FD-99"),
        (["stream", "create", "X", "-t", "FD-1", "--start-date", "22/10/2026"], "YYYY-MM-DD"),
    ],
)
def test_invalid_requests(settings: Settings, stream_example: FakeJira, args: list[str], message: str) -> None:
    result = runner.invoke(app, args)
    assert result.exit_code == 1
    assert message in result.output
    assert not settings.streams_dir.exists() or not any(settings.streams_dir.iterdir())


def test_missing_token(settings: Settings, stream_example: FakeJira) -> None:
    result = runner.invoke(app, ["stream", "create", "Digital signature", "-t", "FD-1"])
    assert result.exit_code == 1
    assert "token set" in result.output


def test_token_set_verifies_and_saves(settings: Settings, fake_jira: FakeJira, memory_keyring: MemoryKeyring) -> None:
    result = runner.invoke(app, ["token", "set"], input=f"{TOKEN}\n")
    assert result.exit_code == 0, result.output
    assert "Mario Rossi" in result.output
    assert TOKEN not in result.output
    assert memory_keyring.store[("jira-gantt", JIRA_URL)] == TOKEN

    assert "Token valid" in runner.invoke(app, ["token", "check"]).output
    assert runner.invoke(app, ["token", "delete"]).exit_code == 0
    assert memory_keyring.store == {}


def test_rejected_token_is_not_saved(settings: Settings, fake_jira: FakeJira, memory_keyring: MemoryKeyring) -> None:
    result = runner.invoke(app, ["token", "set"], input="wrong\n")
    assert result.exit_code == 1
    assert "rejected" in result.output
    assert memory_keyring.store == {}


def test_missing_jira_url_is_explained(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JIRA_GANTT_JIRA_URL", raising=False)
    monkeypatch.chdir(tmp_path)  # no .env

    result = runner.invoke(app, ["token", "check"])

    assert result.exit_code == 1
    assert "JIRA_GANTT_JIRA_URL" in result.output
    assert "Traceback" not in result.output


@pytest.mark.usefixtures("with_token")
def test_perimeter_commands(settings: Settings, stream_example: FakeJira) -> None:
    assert runner.invoke(app, ["stream", "create", "Digital signature", "-t", "FD-1"]).exit_code == 0
    added = runner.invoke(app, ["stream", "add", "digital-signature", "--jql", "labels = signature", "-t", "FD-9"])
    assert added.exit_code == 0, added.output
    assert runner.invoke(app, ["stream", "exclude", "digital-signature", "FD-4"]).exit_code == 0
    shown = runner.invoke(app, ["stream", "show", "digital-signature"])
    assert "tickets: FD-1, FD-9" in shown.output
    assert "JQL: labels = signature" in shown.output
    assert "excluded: FD-4" in shown.output
    assert "added ticket FD-9" in shown.output
    assert runner.invoke(app, ["stream", "remove", "digital-signature", "-t", "FD-7"]).exit_code == 1


@pytest.mark.usefixtures("with_token")
def test_pull_versions_and_rollback_commands(settings: Settings, stream_example: FakeJira) -> None:
    assert runner.invoke(app, ["stream", "create", "Digital signature", "-t", "FD-1"]).exit_code == 0
    pulled = runner.invoke(app, ["pull", "digital-signature"])
    assert pulled.exit_code == 0, pulled.output
    assert "v002 built on v001" in pulled.output
    assert "baseline: none, no date changed" in pulled.output  # Jira as at the creation: nothing moved
    assert "At risk (4)" in pulled.output
    assert "Check the report:" in pulled.output and "digital-signature-latest.diff.md" in pulled.output
    latest = stream_dir(settings) / "digital-signature-latest.diff.md"
    assert (
        latest.read_bytes() == (stream_dir(settings) / "history/digital-signature-v002-2026-10-22.diff.md").read_bytes()
    )
    rolled = runner.invoke(app, ["rollback", "digital-signature", "v001"])
    assert "v003 created as a copy of v001" in rolled.output
    listed = runner.invoke(app, ["versions", "digital-signature"])
    assert "v002" in listed.output
    assert "rollback of v001" in listed.output
    assert "pushed: never" in listed.output
    assert runner.invoke(app, ["rollback", "digital-signature", "v009"]).exit_code == 1


@pytest.mark.usefixtures("with_token")
def test_push_command_previews_then_applies(settings: Settings, stream_example: FakeJira) -> None:
    assert runner.invoke(app, ["stream", "create", "Digital signature", "-t", "FD-1"]).exit_code == 0
    preview = runner.invoke(app, ["push", "digital-signature"])
    assert preview.exit_code == 0, preview.output
    assert "Preview only: nothing written" in preview.output
    assert "At risk (4)" in preview.output
    assert "FD-4 — Notifications & alerts <email>: to estimate" in preview.output
    assert "Check the report:" in preview.output
    assert "digital-signature-latest.diff.md" in preview.output
    assert stream_example.writes == []
    refused = runner.invoke(app, ["push", "digital-signature", "--apply"], input="n\n")
    assert refused.exit_code == 1
    assert stream_example.writes == []
    asked = runner.invoke(app, ["push", "digital-signature", "--apply", "--yes"], input="n\n")
    assert "points of attention listed above. Push anyway?" in asked.output  # --yes does not skip them
    assert asked.exit_code == 1
    assert stream_example.writes == []
    applied = runner.invoke(app, ["push", "digital-signature", "--apply", "--yes"], input="y\n")
    assert applied.exit_code == 0, applied.output
    assert "failed: 0" in applied.output
    assert "Check the push log:" in applied.output
    assert stream_example.writes
    listed = runner.invoke(app, ["versions", "digital-signature"])
    assert "pushed: never" not in listed.output


@pytest.mark.usefixtures("with_token")
def test_status_command(settings: Settings, stream_example: FakeJira) -> None:
    assert runner.invoke(app, ["stream", "create", "Digital signature", "-t", "FD-1"]).exit_code == 0
    result = runner.invoke(app, ["status", "digital-signature"])
    assert result.exit_code == 0, result.output
    assert 'compared with "Stream created"' in result.output  # no weekly baseline before this week yet
    assert "status-2026-10-22.md" in result.output


@pytest.mark.usefixtures("with_token")
def test_a_stream_in_another_folder(settings: Settings, stream_example: FakeJira, tmp_path: Path) -> None:
    elsewhere = tmp_path / "projects"
    option = ["--streams-dir", str(elsewhere)]
    created = runner.invoke(app, ["stream", "create", "Digital signature", "-t", "FD-1", *option])
    assert created.exit_code == 0, created.output
    assert (elsewhere / "digital-signature" / "stream.toml").is_file()
    assert not stream_dir(settings).exists()  # nothing in the default streams folder
    assert runner.invoke(app, ["pull", "digital-signature", *option]).exit_code == 0
    assert "v002" in runner.invoke(app, ["versions", "digital-signature", *option]).output
    assert runner.invoke(app, ["stream", "exclude", "digital-signature", "FD-4", *option]).exit_code == 0
    missing = runner.invoke(app, ["versions", "digital-signature"])  # the same folder is needed on every command
    assert missing.exit_code == 1 and "does not exist" in missing.output


@pytest.mark.usefixtures("with_token")
def test_without_symbolic_links_the_latest_version_is_opened_directly(
    settings: Settings, stream_example: FakeJira, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(self: Path, target: str) -> None:
        raise OSError("A required privilege is not held by the client")  # Windows without Developer Mode

    monkeypatch.setattr(Path, "symlink_to", refused)
    created = runner.invoke(app, ["stream", "create", "Digital signature", "-t", "FD-1"])
    assert created.exit_code == 0, created.output
    assert "symbolic links are not available here" in created.output
    assert runner.invoke(app, ["pull", "digital-signature"]).exit_code == 0
    store = StreamStore(settings.streams_dir)
    assert not store.latest_link("digital-signature").exists()
    [target] = resolve_targets(store, ["digital-signature"])
    assert target.path.name == "digital-signature-v002-2026-10-22.gan"  # the latest version, without the link
