"""The screenshots of the README and of the guide, from a demo made up from scratch: no real Jira, no real data.

Two streams ("Customer portal" and "Data platform migration") are created on the fake Jira of the tests on Monday
2026-11-02, the work moves on, and a pull adds a version two weeks later: baselines, slips, a review, a flag, a
suspension, a blocked story and a person shared by the two streams. Then the viewer is opened in Google Chrome and
photographed.

    uv run python scripts/screenshots.py docs/images                          # the images
    uv run python scripts/screenshots.py docs/images --demo docs/demo/streams # and the demo streams, to try
"""

import argparse
import shutil
import sys
import tempfile
import threading
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import keyring
from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # the fake Jira of the tests

from tests.conftest import JIRA_URL, TOKEN, FakeJira, MemoryKeyring, fake_jira_server, raw_issue  # noqa: E402

from jira_gantt.cli.main import _captured, _print_pull, _print_push_preview  # noqa: E402
from jira_gantt.clock import ROME  # noqa: E402
from jira_gantt.config import Settings  # noqa: E402
from jira_gantt.jira.client import JiraClient  # noqa: E402
from jira_gantt.models.stream import Perimeter  # noqa: E402
from jira_gantt.services.create_stream import CreateStreamRequest, create_stream  # noqa: E402
from jira_gantt.services.pull import pull_stream  # noqa: E402
from jira_gantt.services.push import preview_push  # noqa: E402
from jira_gantt.services.streams import StreamStore  # noqa: E402
from jira_gantt.services.targets import resolve_targets  # noqa: E402
from jira_gantt.viewer.server import PushPlan, Viewer, make_server, serve  # noqa: E402

CREATED = datetime(2026, 11, 2, 9, 30, tzinfo=ROME)  # Monday
STARTS = date(2026, 11, 18)  # the new work starts after the pull: the stories to do are planned from here
PULLED = datetime(2026, 11, 16, 9, 0, tzinfo=ROME)  # two weeks later
TODAY = date(2026, 11, 17)
WIDTH, HEIGHT = 1440, 860


def portal(later: bool) -> list[dict[str, Any]]:
    """ "Customer portal": single sign-on, online payments, notifications. `later`: two weeks on."""
    return [
        raw_issue("CP-1", "Epic", "Single sign-on", category="indeterminate", started="2026-10-26"),
        raw_issue(
            "CP-2", "Story", "Login with the company account", epic="CP-1", status="Approved",
            assignee="Laura Bianchi", spent_h=40, started="2026-10-26", resolved="2026-10-30",
        ),
        raw_issue(
            "CP-3", "Story", "Two-factor authentication", epic="CP-1", assignee="Anna Verdi",
            status="Under Review" if later else "In Progress", remaining_h=8 if later else 24, spent_h=32,
            started="2026-10-28", history=[("2026-11-12", "Under Review")] if later else None, story_points=5,
        ),
        raw_issue(
            "CP-4", "Story", "Session timeout policy", epic="CP-1", assignee="Mario Rossi",
            status="In Progress" if later else "To Do", remaining_h=24 if later else None, original_h=24,
            spent_h=4 if later else None, started="2026-11-10" if later else None,
            flag="Impediment" if later else None, flag_at="2026-11-13",
            flag_comment="Waiting for the sign-off of the security team",
        ),
        raw_issue("CP-10", "Epic", "Online payments", category="indeterminate", started="2026-10-29"),
        raw_issue(
            "CP-11", "Story", "Card payments", epic="CP-10", assignee="Mario Rossini", status="In Progress",
            remaining_h=48 if later else 24, spent_h=40 if later else 16, started="2026-10-29", blocks=["CP-12"],
            priority="High", story_points=8,
        ),
        raw_issue("CP-12", "Story", "Refunds", epic="CP-10", original_h=40, assignee="Mario Rossini", blocks=["CP-13"]),
        raw_issue(
            "CP-14", "Story", "Payment provider sandbox", epic="CP-10", assignee="Laura Bianchi",
            status="In Progress", remaining_h=16, spent_h=8, started="2026-11-04",
        ),
        raw_issue("CP-15", "Story", "Provider contract", epic="CP-10", blocks=["CP-12"], original_h=16),
        raw_issue("CP-13", "Story", "Invoices as PDF", epic="CP-10"),  # no estimate: to estimate
        raw_issue("CP-20", "Epic", "Notifications"),
        raw_issue(
            "CP-21", "Story", "E-mail templates", epic="CP-20", original_h=24, assignee="Anna Verdi", blocks=["CP-23"]
        ),
        raw_issue("CP-22", "Story", "Push notifications", epic="CP-20", assignee="Anna Verdi"),
        raw_issue(
            "CP-23", "Sub-task", "Mobile push service", parent="CP-22", original_h=40, assignee="Anna Verdi",
            blocks=["CP-24"],
        ),
        raw_issue("CP-24", "Sub-task", "Notification preferences", parent="CP-22", original_h=24),
    ]  # fmt: skip


def migration(later: bool) -> list[dict[str, Any]]:
    """ "Data platform migration": a warehouse moving to a new platform, with a suspended story."""
    return [
        raw_issue("DP-1", "Epic", "Warehouse migration", category="indeterminate", started="2026-10-19"),
        raw_issue(
            "DP-2", "Story", "Schema conversion", epic="DP-1", status="Approved", assignee="Mario Rossi",
            spent_h=56, started="2026-10-19", resolved="2026-10-28",
        ),
        raw_issue(
            "DP-3", "Story", "Nightly loads", epic="DP-1", status="In Progress", assignee="Laura Bianchi",
            remaining_h=40, spent_h=24 if later else 8, started="2026-10-29", blocks=["DP-5"],
        ),
        raw_issue(
            "DP-4", "Story", "Reports cut-over", epic="DP-1", assignee="Anna Verdi",
            status="Suspended" if later else "In Progress", remaining_h=24, spent_h=16, started="2026-10-27",
            history=[("2026-11-05", "Suspended")] if later else None,
        ),
        raw_issue("DP-5", "Story", "Decommission the old servers", epic="DP-1", original_h=24, assignee="Mario Rossi"),
        raw_issue(
            "DP-6", "Story", "Data quality checks", epic="DP-1", original_h=32, assignee="Laura Bianchi",
            blocks=["DP-5"],
        ),
    ]  # fmt: skip


def demo(streams_dir: Path) -> tuple[StreamStore, JiraClient, Settings, FakeJira, Callable[[], None]]:
    """The two demo streams: created on 2026-11-02 and pulled on 2026-11-16, on the fake Jira."""
    settings = Settings(jira_url=JIRA_URL, streams_dir=streams_dir)
    keyring.set_keyring(MemoryKeyring())
    keyring.set_password("jira-gantt", JIRA_URL, TOKEN)
    server = fake_jira_server()
    jira = server.__enter__()
    client = JiraClient(JIRA_URL, TOKEN)
    jira.add(*portal(False), *migration(False))
    for name, epics in (("Customer portal", ["CP-1", "CP-10", "CP-20"]), ("Data platform migration", ["DP-1"])):
        request = CreateStreamRequest(name=name, perimeter=Perimeter(tickets=epics), start_date=STARTS)
        create_stream(request, client=client, settings=settings, now=CREATED)
    jira.issues = [*portal(True), *migration(True)]
    store = StreamStore(streams_dir)
    for slug in store.slugs():
        result = pull_stream(slug, client=client, settings=settings, now=PULLED)
        output = _captured(lambda out, r=result: _print_pull(r, out)).replace(str(streams_dir), "streams")
        (streams_dir.parent / f"{slug}-pull.txt").write_text(output, encoding="utf-8")  # what the terminal shows
    return store, client, settings, jira, lambda: server.__exit__(None, None, None)


def photograph(store: StreamStore, client: JiraClient, settings: Settings, images: Path) -> None:
    def push_preview(slug: str) -> PushPlan:
        preview = preview_push(slug, client=client, settings=settings, today=TODAY)
        output = _captured(lambda out: _print_push_preview(preview, out))
        return PushPlan(output, len(preview.issues), preview.attention_points, preview)

    viewer = Viewer(
        resolve_targets(store, []),
        store,
        pull=lambda slug, merge: "",
        today=lambda: TODAY,
        push_preview=push_preview,
        push_apply=lambda preview: None,  # type: ignore[arg-type,return-value]  # never applied in the demo
    )
    server = make_server(viewer, 0)
    threading.Thread(target=serve, args=(viewer, server), daemon=True).start()
    url = f"http://127.0.0.1:{viewer.port}/?static"
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome")
            for theme in ("light", "dark"):
                context = browser.new_context(
                    viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=2, color_scheme=theme
                )
                page = context.new_page()
                _shots(page, url, images, theme)
                context.close()
            browser.close()
    finally:
        server.shutdown()


def _open(page: Page, url: str, tab: str = "tab-0") -> None:
    page.goto(url)
    page.wait_for_selector("#chartSvg .bar")
    page.click(f"#{tab}")
    page.wait_for_selector("#chartSvg .bar")
    page.wait_for_timeout(300)


def _shots(page: Page, url: str, images: Path, theme: str) -> None:
    # preferences as a user leaves them: Week zoom, the creation baseline and the latest weekly one
    page.goto(url)
    baselines = ["Stream created", "Before pull 2026-11-16 09:00"]
    page.evaluate(
        """(baselines) => {
          localStorage.setItem("gantt-viewer:zoom", JSON.stringify("week"));
          localStorage.setItem("gantt-viewer:baselines:Customer portal", JSON.stringify(baselines));
        }""",
        baselines,
    )
    if theme == "dark":
        _open(page, url)
        page.screenshot(path=images / "viewer-dark.png")
        return
    _open(page, url)
    page.screenshot(path=images / "viewer-tasks.png")
    page.keyboard.press("l")
    page.wait_for_timeout(200)
    page.screenshot(path=images / "viewer-legend.png")
    page.keyboard.press("Escape")
    page.click("#underReview")
    page.wait_for_timeout(200)
    page.screenshot(path=images / "viewer-under-review.png")
    page.click("#underReview")
    page.click("#criticalOnly")
    page.wait_for_timeout(200)
    page.screenshot(path=images / "viewer-critical.png")
    page.click("#criticalOnly")
    page.click("#push")
    page.wait_for_selector(".outcome.show")
    page.wait_for_timeout(300)
    page.screenshot(path=images / "viewer-push-preview.png")
    _open(page, url, "tab-all")
    page.screenshot(path=images / "viewer-all-streams.png")
    page.click("[data-mode=resources]")
    page.click("#expandAll")
    page.wait_for_timeout(300)
    page.screenshot(path=images / "viewer-resources.png")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("images", type=Path, help="Folder of the images.")
    parser.add_argument("--demo", type=Path, help="Copy the demo streams there, to try the viewer without Jira.")
    args = parser.parse_args()
    args.images.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="jira-gantt-demo-"))
    store, client, settings, _, stop = demo(work / "streams")
    try:
        photograph(store, client, settings, args.images)
    finally:
        stop()
    if args.demo:
        shutil.rmtree(args.demo, ignore_errors=True)
        shutil.copytree(work / "streams", args.demo, symlinks=True)
    print(f"Screenshots in {args.images}; demo streams and the pull outputs in {work}")


if __name__ == "__main__":
    main()
