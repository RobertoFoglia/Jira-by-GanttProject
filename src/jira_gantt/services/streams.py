"""Streams on disk: `streams/<slug>/` with the definition and the versions of the `.gan`.

Versions: `<slug>-v<NNN>-<YYYY-MM-DD>.gan`, next to `.export.json` (Jira snapshot) and `.diff.md` (report).
Every run adds a version; no existing file is ever overwritten, except `stream.toml`, the definition.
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

DEFINITION_FILE = "stream.toml"
_VERSION_FILE = re.compile(r"^(?P<slug>[a-z0-9-]+)-v(?P<number>\d{3,})-(?P<day>\d{4}-\d{2}-\d{2})\.gan$")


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


class StreamStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def directory(self, slug: str) -> Path:
        return self.root / slug

    def exists(self, slug: str) -> bool:
        return (self.directory(slug) / DEFINITION_FILE).exists()

    def load(self, slug: str) -> StreamDefinition:
        path = self.directory(slug) / DEFINITION_FILE
        if not path.exists():
            raise StreamError(f"stream '{slug}' does not exist: {path} is missing")
        with path.open("rb") as handle:
            return StreamDefinition.model_validate({"slug": slug, **tomllib.load(handle)})

    def versions(self, slug: str) -> list[VersionFiles]:
        directory = self.directory(slug)
        found = []
        for path in directory.glob(f"{slug}-v*.gan") if directory.exists() else []:
            match = _VERSION_FILE.match(path.name)
            if match and match["slug"] == slug:
                found.append(VersionFiles(int(match["number"]), date.fromisoformat(match["day"]), path))
        return sorted(found, key=lambda v: v.number)

    def next_version(self, slug: str, day: date) -> VersionFiles:
        existing = self.versions(slug)
        number = existing[-1].number + 1 if existing else 1
        return VersionFiles(number, day, self.directory(slug) / f"{slug}-v{number:03d}-{day.isoformat()}.gan")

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
    """Writes a new file; stops if it already exists, never overwrites."""
    try:
        with path.open("xb") as handle:
            handle.write(content)
    except FileExistsError as exc:
        raise StreamError(f"{path} already exists: it is never overwritten") from exc


def _definition_to_toml(definition: StreamDefinition) -> dict[str, Any]:
    data = definition.model_dump(exclude={"slug"}, exclude_none=True)  # native TOML dates
    data["perimeter"] = {k: v for k, v in data["perimeter"].items() if v}
    if not data["perimeter_history"]:
        del data["perimeter_history"]
    return data
