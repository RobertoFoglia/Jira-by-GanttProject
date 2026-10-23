"""Gli stream su disco: `streams/<slug>/` con la definizione e le versioni del `.gan`.

Versioni: `<slug>-v<NNN>-<AAAA-MM-GG>.gan`, con accanto `.export.json` (fotografia di Jira) e `.diff.md` (report).
Ogni esecuzione aggiunge una versione; nessun file esistente viene mai sovrascritto.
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
    """Errore nella gestione degli stream su disco."""


def slugify(name: str) -> str:
    """«Firma digitale – fase 2» → «firma-digitale-fase-2»."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    if not slug:
        raise StreamError(f"dal nome {name!r} non si ricava uno slug: indicarlo con --slug")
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
            raise StreamError(f"stream «{slug}» inesistente: manca {path}")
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
        """Crea `streams/<slug>/` con `stream.toml`. Fallisce se lo stream esiste già."""
        directory = self.directory(definition.slug)
        if self.exists(definition.slug):
            raise StreamError(f"lo stream «{definition.slug}» esiste già in {directory}")
        directory.mkdir(parents=True, exist_ok=True)
        write_new(directory / DEFINITION_FILE, tomli_w.dumps(_definition_to_toml(definition)).encode("utf-8"))
        return directory


def write_new(path: Path, content: bytes) -> None:
    """Scrive un file nuovo; se esiste già si ferma, non sovrascrive mai."""
    try:
        with path.open("xb") as handle:
            handle.write(content)
    except FileExistsError as exc:
        raise StreamError(f"{path} esiste già: non si sovrascrive") from exc


def _definition_to_toml(definition: StreamDefinition) -> dict[str, Any]:
    data = definition.model_dump(by_alias=True, exclude={"slug"}, exclude_none=True)  # date TOML native
    perimeter = {k: v for k, v in data.pop("perimetro").items() if v}
    data["perimetro"] = perimeter
    return data
