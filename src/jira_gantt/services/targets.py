"""The `.gan` files to show or open: the latest version of streams, or files given by path.

A slug means `streams/<slug>/<slug>-latest.gan` (the link to the latest version: saving writes into it); a path
means that file, for example an older version in `history/`. No arguments means every stream of the streams folder.
A folder means every `.gan` file at its top level (`resolve_folder`): files given by path, never pulled or pushed.
The same file is never listed twice: two GanttProject instances on one file would overwrite each other's saves.
"""

from dataclasses import dataclass
from pathlib import Path

from jira_gantt.services.streams import StreamError, StreamStore, version_label


@dataclass(frozen=True)
class Target:
    path: Path
    version: str  # "v003", or "" for a file outside the naming rules
    slug: str | None = None  # None for a file given by path: no pull from it
    editable: bool = True  # False for an older version: history is never changed
    in_stream: bool = True  # False for a file outside the streams: the application never wrote its colors

    @property
    def label(self) -> str:
        name = self.slug or self.path.name
        return f"{name} {self.version}" if self.version else name


def resolve_targets(store: StreamStore, args: list[str]) -> list[Target]:
    if args:
        targets = [_from_path(store, Path(arg)) if _is_path(arg) else _from_slug(store, arg) for arg in args]
    else:
        targets = [_from_slug(store, slug) for slug in store.slugs() if store.versions(slug)]
        if not targets:
            create = "`jira-by-ganttproject stream create`"
            raise StreamError(f"no stream with versions in {store.root}: create one with {create}")
    return _unique(targets)


def resolve_folder(store: StreamStore, folder: Path) -> list[Target]:
    """The `.gan` files at the top level of a folder (not below it), by name."""
    if not folder.is_dir():
        raise StreamError(f"{folder} is not a folder")
    targets = _unique([_from_path(store, path) for path in sorted(folder.glob("*.gan")) if path.is_file()])
    if not targets:
        raise StreamError(f"no GanttProject file (.gan) in {folder}")
    return targets


def _unique(targets: list[Target]) -> list[Target]:
    unique: dict[Path, Target] = {}
    for target in targets:
        unique.setdefault(target.path.resolve(), target)
    return list(unique.values())


def _is_path(arg: str) -> bool:
    return arg.endswith(".gan") or "/" in arg or "\\" in arg or Path(arg).is_absolute()


def _from_slug(store: StreamStore, slug: str) -> Target:
    if not store.exists(slug):
        raise StreamError(f"stream '{slug}' does not exist in {store.root}")
    latest = store.latest(slug)
    link = store.latest_link(slug)
    # the link only while it points to the latest version (where links cannot be made it may be older, or missing)
    current = link.is_symlink() and link.exists() and link.resolve() == latest.gan.resolve()
    path = link if current else latest.gan
    return Target(path.absolute(), latest.label, slug)


def _from_path(store: StreamStore, path: Path) -> Target:
    if path.suffix != ".gan":
        raise StreamError(f"{path} is not a GanttProject file (.gan)")
    if not path.is_file():
        raise StreamError(f"{path} does not exist")
    resolved = path.resolve()
    in_stream, latest = _version_of(store, resolved)
    return Target(path.absolute(), version_label(resolved), editable=latest, in_stream=in_stream)


def _version_of(store: StreamStore, resolved: Path) -> tuple[bool, bool]:
    """Whether a file is a version of a stream of the store, and whether it is the latest one (a file outside the
    streams is the user's: editable)."""
    for slug in store.slugs():
        versions = store.versions(slug)
        if any(version.gan.resolve() == resolved for version in versions):
            return True, versions[-1].gan.resolve() == resolved
    return False, True
