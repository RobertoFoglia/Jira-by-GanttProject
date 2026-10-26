"""Task notes shared by the user and the application.

The application writes its own section between markers and rewrites it at every run; whatever the user writes outside
the markers is never touched. Notes written before the markers existed (a note made only of an "At risk" block, also
the old Italian "A rischio") are recognised as application notes.
"""

import re
from dataclasses import dataclass

START = "[jira-gantt]"
END = "[/jira-gantt]"
_SECTION = re.compile(re.escape(START) + r".*?" + re.escape(END), re.DOTALL)
_LEGACY_PREFIXES = ("At risk (computed on", "A rischio (calcolato il")


@dataclass(frozen=True)
class Note:
    user_text: str
    app_lines: tuple[str, ...]


def parse(text: str | None) -> Note:
    text = (text or "").strip()
    match = _SECTION.search(text)
    if match:
        inner = match.group(0)[len(START) : -len(END)].strip("\n")
        user = (text[: match.start()] + text[match.end() :]).strip()
        return Note(user, tuple(inner.split("\n")) if inner else ())
    if text.startswith(_LEGACY_PREFIXES):
        return Note("", tuple(text.split("\n")))
    return Note(text, ())


def compose(user_text: str, app_lines: list[str]) -> str:
    """The full note: the user's text first, then the application section (if any)."""
    parts = [user_text.strip()] if user_text.strip() else []
    if app_lines:
        parts.append("\n".join([START, *app_lines, END]))
    return "\n\n".join(parts)
