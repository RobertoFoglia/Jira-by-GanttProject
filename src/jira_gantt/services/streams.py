"""Streams on disk: `streams/<slug>/` with the definition and the versions of the `.gan`.

Everything the application writes lives in `streams/<slug>/history/`: the versions `<slug>-v<NNN>-<YYYY-MM-DD>.gan`,
next to `.export.json` (Jira snapshot), `.plan.json` (what the application wrote) and `.diff.md` (report); the pushes
to Jira, `push-<YYYY-MM-DD>-v<NNN>.md` (log) and `.json` (planning written); the progress reports
`status-<YYYY-MM-DD>.md`. Every run adds files; no existing file is ever overwritten, except `stream.toml`, the
definition, and the "latest" entries of the stream folder, the ones to open and read:
- `<slug>-latest.gan`, a symbolic link to the latest version: open it in GanttProject, which saves inside the file the
  link points to;
- `<slug>-latest.diff.md`, `<slug>-latest.push.md` and `<slug>-latest.status.md`: copies of the latest version
  report, push log and progress report.
Streams created before `history/` existed have these files in the stream folder: they are still read, and moved
into `history/` at the next write.
"""

import re
import tomllib
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import tomli_w

from jira_gantt.models.stream import StreamDefinition
from jira_gantt.models.version import PushRecord, VersionRecord

DEFINITION_FILE = "stream.toml"
HISTORY_DIR = "history"
LATEST_SUFFIX = "-latest.gan"
LATEST_REPORT_SUFFIX = "-latest.diff.md"
_VERSION_SUFFIXES = (".gan", ".export.json", ".plan.json", ".diff.md")
_HISTORY_FILES = ("push-*.md", "push-*.json", "status-*.md")  # besides the versions
_VERSION_FILE = re.compile(r"^(?P<slug>[a-z0-9-]+)-v(?P<number>\d{3,})-(?P<day>\d{4}-\d{2}-\d{2})\.gan$")
_PUSH_FILE = re.compile(r"^push-(?P<day>\d{4}-\d{2}-\d{2})-v(?P<number>\d{3,})(?:-(?P<n>\d+))?\.json$")


class StreamError(Exception):
    """Error while handling streams on disk."""


def slugify(name: str) -> str:
    """ "Digital signature – phase 2" → "digital-signature-phase-2"."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    if not slug:
        raise StreamError(f"no slug can be derived from the name {name!r}: pass one with --slug")
    return slug


@dataclass(frozen=True)
class VersionFiles:
    number: int
    day: date
    gan: Path

    @property
    def label(self) -> str:
        return f"v{self.number:03d}"

    @property
    def snapshot(self) -> Path:
        return self.gan.with_name(self.gan.name.removesuffix(".gan") + ".export.json")

    @property
    def report(self) -> Path:
        return self.gan.with_name(self.gan.name.removesuffix(".gan") + ".diff.md")

    @property
    def record(self) -> Path:
        return self.gan.with_name(self.gan.name.removesuffix(".gan") + ".plan.json")

    def read_record(self) -> VersionRecord | None:
        """What the application wrote in this version; None for versions created before records existed."""
        if not self.record.exists():
            return None
        return VersionRecord.model_validate_json(self.record.read_bytes())


def version_label(path: Path) -> str:
    """ "v003" for `<slug>-v003-<YYYY-MM-DD>.gan`, "" for any other name."""
    match = _VERSION_FILE.match(path.name)
    return f"v{int(match['number']):03d}" if match else ""


class StreamStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def directory(self, slug: str) -> Path:
        return self.root / slug

    def exists(self, slug: str) -> bool:
        return (self.directory(slug) / DEFINITION_FILE).exists()

    def slugs(self) -> list[str]:
        """Every stream in the streams folder (a subfolder with `stream.toml`), by name."""
        if not self.root.exists():
            return []
        return sorted(path.name for path in self.root.iterdir() if (path / DEFINITION_FILE).exists())

    def load(self, slug: str) -> StreamDefinition:
        path = self.directory(slug) / DEFINITION_FILE
        if not path.exists():
            raise StreamError(f"stream '{slug}' does not exist: {path} is missing")
        with path.open("rb") as handle:
            return StreamDefinition.model_validate({"slug": slug, **tomllib.load(handle)})

    def history(self, slug: str) -> Path:
        return self.directory(slug) / HISTORY_DIR

    def versions(self, slug: str) -> list[VersionFiles]:
        """The versions in `history/`, plus those of the older layout still in the stream folder."""
        found: dict[int, VersionFiles] = {}
        for directory in (self.directory(slug), self.history(slug)):  # history/ wins over a leftover
            for path in directory.glob(f"{slug}-v*.gan") if directory.exists() else []:
                match = _VERSION_FILE.match(path.name)
                if match and match["slug"] == slug and not path.is_symlink():
                    number = int(match["number"])
                    found[number] = VersionFiles(number, date.fromisoformat(match["day"]), path)
        return [found[number] for number in sorted(found)]

    def next_version(self, slug: str, day: date) -> VersionFiles:
        existing = self.versions(slug)
        number = existing[-1].number + 1 if existing else 1
        return VersionFiles(number, day, self.history(slug) / f"{slug}-v{number:03d}-{day.isoformat()}.gan")

    def version(self, slug: str, label: str) -> VersionFiles:
        """A version by label, e.g. "v003" or "3"."""
        number = int(label.lower().removeprefix("v")) if label.lower().removeprefix("v").isdigit() else -1
        for version in self.versions(slug):
            if version.number == number:
                return version
        raise StreamError(f"version {label!r} of '{slug}' does not exist")

    def latest(self, slug: str) -> VersionFiles:
        versions = self.versions(slug)
        if not versions:
            raise StreamError(f"stream '{slug}' has no versions yet")
        return versions[-1]

    def pushes(self, slug: str) -> list[tuple[Path, PushRecord]]:
        """The pushes to Jira, oldest first (in `history/`, or in the stream folder for the older layout)."""
        found: dict[str, Path] = {}
        for directory in (self.directory(slug), self.history(slug)):
            for path in directory.glob("push-*.json") if directory.exists() else []:
                if _PUSH_FILE.match(path.name):
                    found[path.name] = path
        pairs = [(path, PushRecord.model_validate_json(path.read_bytes())) for path in found.values()]
        return sorted(pairs, key=lambda pair: pair[1].pushed_at)

    def next_push_files(self, slug: str, day: date, version: int) -> tuple[Path, Path]:
        """(log .md, record .json) of a new push; a second push on the same day gets a suffix."""
        name = self._free_name(slug, f"push-{day.isoformat()}-v{version:03d}", ".json")
        return self.history(slug) / f"{name}.md", self.history(slug) / f"{name}.json"

    def next_status_report(self, slug: str, day: date) -> Path:
        """`status-YYYY-MM-DD.md` of a new progress report; a second one on the same day gets a suffix."""
        return self.history(slug) / f"{self._free_name(slug, f'status-{day.isoformat()}', '.md')}.md"

    def _free_name(self, slug: str, base: str, suffix: str) -> str:
        n = 1
        while any(
            (directory / f"{base}{'' if n == 1 else f'-{n}'}{suffix}").exists()
            for directory in (self.directory(slug), self.history(slug))
        ):
            n += 1
        return f"{base}{'' if n == 1 else f'-{n}'}"

    def latest_link(self, slug: str) -> Path:
        return self.directory(slug) / f"{slug}{LATEST_SUFFIX}"

    def latest_report(self, slug: str) -> Path:
        return self.directory(slug) / f"{slug}{LATEST_REPORT_SUFFIX}"

    def publish_copy(self, slug: str, source: Path, kind: str) -> Path:
        """Copies a file to read into the stream folder as `<slug>-latest.<kind>.md`, replacing the previous copy."""
        copy = self.directory(slug) / f"{slug}-latest.{kind}.md"
        _replace(copy, source.read_bytes())
        return copy

    def publish_latest(self, slug: str, version: VersionFiles) -> str | None:
        """Points the stream folder to a new version: `<slug>-latest.gan` (relative symbolic link) and
        `<slug>-latest.diff.md` (copy of its report), both replaced atomically. Versions of the older layout are moved
        into `history/` first.

        A regular file named `<slug>-latest.gan` holds data, so it is never replaced: the warning says so.
        """
        self.move_to_history(slug)
        version = next(v for v in self.versions(slug) if v.number == version.number)
        if version.report.exists():
            _replace(self.latest_report(slug), version.report.read_bytes())
        link = self.latest_link(slug)
        if link.exists() and not link.is_symlink():
            return f"{link.name} is a regular file, not a link: left as it is, open {version.gan} instead"
        temporary = link.with_name(f".{link.name}.tmp")
        temporary.unlink(missing_ok=True)
        try:
            temporary.symlink_to(version.gan.relative_to(link.parent))
        except OSError:  # Windows without Developer Mode: the version is written, open it directly
            temporary.unlink(missing_ok=True)
            return (
                f"symbolic links are not available here (on Windows: turn on Developer Mode), {link.name} not updated:"
                f" open {version.gan} instead; `jira-by-ganttproject open` and `view` find it"
            )
        temporary.replace(link)
        return None

    def move_to_history(self, slug: str) -> list[Path]:
        """Moves the files of the older layout (versions, push logs, progress reports) from the stream folder into
        `history/`; never overwrites."""
        sources = [
            version.gan.with_name(version.gan.name.removesuffix(".gan") + suffix)
            for version in self.versions(slug)
            if version.gan.parent != self.history(slug)
            for suffix in _VERSION_SUFFIXES
        ]
        directory = self.directory(slug)
        sources += [path for pattern in _HISTORY_FILES for path in directory.glob(pattern) if directory.exists()]
        moved = []
        for source in sources:
            target = self.history(slug) / source.name
            if source.is_file() and not source.is_symlink() and not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                source.rename(target)
                moved.append(target)
        return moved

    def create_directory(self, definition: StreamDefinition) -> Path:
        """Creates `streams/<slug>/` with `stream.toml`. Fails if the stream already exists."""
        directory = self.directory(definition.slug)
        if self.exists(definition.slug):
            raise StreamError(f"stream '{definition.slug}' already exists in {directory}")
        directory.mkdir(parents=True, exist_ok=True)
        write_new(directory / DEFINITION_FILE, tomli_w.dumps(_definition_to_toml(definition)).encode("utf-8"))
        return directory

    def save_definition(self, definition: StreamDefinition) -> None:
        """Rewrites `stream.toml` of an existing stream: the only file in `streams/` that may change."""
        path = self.directory(definition.slug) / DEFINITION_FILE
        if not path.exists():
            raise StreamError(f"stream '{definition.slug}' does not exist: {path} is missing")
        temporary = path.with_suffix(".toml.tmp")
        temporary.write_bytes(tomli_w.dumps(_definition_to_toml(definition)).encode("utf-8"))
        temporary.replace(path)


def write_new(path: Path, content: bytes) -> None:
    """Writes a new file (and its folder, e.g. `history/`); stops if it already exists, never overwrites."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as handle:
            handle.write(content)
    except FileExistsError as exc:
        raise StreamError(f"{path} already exists: it is never overwritten") from exc


def _replace(path: Path, content: bytes) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_bytes(content)
    temporary.replace(path)


def _definition_to_toml(definition: StreamDefinition) -> dict[str, Any]:
    data = definition.model_dump(exclude={"slug"}, exclude_none=True)  # native TOML dates
    data["perimeter"] = {k: v for k, v in data["perimeter"].items() if v}
    if not data["perimeter_history"]:
        del data["perimeter_history"]
    return data
