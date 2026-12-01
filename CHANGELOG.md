# Changelog

Format [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions [SemVer](https://semver.org/).

## [Unreleased]

### Changed

- **Viewer**: the table rows always show the status color; red and orange (blocked, late, behind schedule) show
  only on the bar and on the Jira ID cell.
- **No baseline without changes**: a pull that moves no date adds no "Before pull" baseline, and the weekly
  baseline is added only when its dates differ from the latest weekly one.

### Added

- **Renamed to Jira by GanttProject**: the command is `jira-by-ganttproject`, `jira-gantt` stays as its short name;
  the `.env` variables, the saved token and the existing files are unchanged.
- **User guide** in `docs/`: installation on macOS, Linux and Windows, getting started, concepts, streams, pull,
  planning, push, baselines and progress, the viewer, colors, configuration, command reference, troubleshooting. A new
  README with screenshots and use cases.
- **Demo streams** in `docs/demo/streams`, made up from scratch: `view --streams-dir docs/demo/streams` shows them
  without Jira. `scripts/screenshots.py` regenerates them and the screenshots.
- **Viewer without Jira**: `view` starts without a Jira URL configured; only PULL and PUSH ask for it.
- **Windows and Linux**: GanttProject is found and started on every system (`ganttproject` on Linux,
  `ganttproject.exe` on Windows, detached from the terminal), the running instances are read with psutil, the token
  goes to the system keyring, and where symbolic links cannot be made (Windows without Developer Mode)
  `<slug>-latest.gan` is skipped with a warning and the latest version file is opened directly. CI on GitHub
  Actions runs lint, mypy and the tests on macOS, Ubuntu and Windows.
- **Viewer**: the files outside the streams (a folder or a path) are colored from the Status of each task, when
  the default workflow knows it, otherwise from their dates and % complete, with the alerts of the issues, instead
  of the colors written in the file, which may mean something else.
- **Viewer**: **⊟ Collapse all** and **⊞ Expand all** in the toolbar (or `<` and `>`), on the tasks and on the
  people in Resources, remembered per file; Alt+click on a caret collapses or expands its whole branch.
- **`--streams-dir PATH`** on every stream command (`stream …`, `pull`, `push`, `status`, `versions`, `rollback`,
  `open`, `view`): the streams live in that folder instead of `JIRA_GANTT_STREAMS_DIR` or `./streams`. `versions`
  of a stream that does not exist there now stops with an error instead of listing nothing.
- **Viewer on a folder**: `jira-gantt view <folder>` shows every `.gan` at the top level of the folder, one tab
  each plus "All files", without pull or push and without any Jira configuration; a file that appears in the folder
  becomes a tab by itself.
- **Several viewers side by side**: a viewer answers `GET /api/info`; a new one probes ports 8765–8784, opens the
  browser on the viewer already showing the same folder or files, otherwise starts on the first free port, never
  touching the running ones.
- **Viewer**: a **Legend** button in the status bar (or L) explaining every color and sign: status, alerts,
  flag, testing phase, critical path, baselines, resource load, risk reasons.
- **Viewer**: a × on the name of a baseline in the Baselines menu deletes it from the latest version of the
  stream, after a confirmation (never "Stream created"; the older versions keep it).

- **The tree follows Jira**: at every pull an issue moved on Jira to another epic or story moves in the Gantt as the
  same task (id, dates, notes, dependencies, allocations); issues gone from the stream are deleted from the new
  version with everything below them (the previous versions keep them); an issue of the previous version missing
  from an incomplete read stops the pull. A story moved by hand in GanttProject stays there and the push writes its
  Epic Link; a sub-task moved by hand is listed to be moved on Jira by hand.
- **Viewer**: PUSH button (preview, then writing after a confirmation), the output of pull and push shown in the
  page as in the terminal, and the **In progress** button hiding the closed issues.
- **Viewer**: **Under review** button (U) showing only the tickets in review, and a red flag ⚑ before the name of
  the tickets flagged on Jira.
- **Risk metrics** (`services/risk.py`): critical path (Critical button and outlined bars in the viewer), SPI and
  forecast end per epic and for the stream, chronic slips, in test for too long; in the progress report and the
  viewer.
- **Behind schedule**: orange bars for started tasks ending within 5 working days with % complete more than 15 points
  below the expected one; the reason goes into the note.
- **Testing phase** on the bar of an issue in review: "Test planned on" and "Test days" columns (filled by hand); the
  bar ends with the test, the push does not count the wait as work, the viewer draws development, wait and test.
- **Viewer: All streams tab** (`services/global_view.py`), the last tab: every stream of the page in one Gantt, one
  row per stream with its tasks below (sub-tasks collapsed at first), the baselines chosen stream by stream from a
  tree (each bar compared with those of its stream), and every resource
  with the load summed over the streams; PULL there pulls every stream, one after the other.
- **Viewer: Open button** listing the streams of the streams folder: one opens as a new tab and joins All streams.
  Open, PULL (light blue) and PUSH (red) are attached, tinted as the table rows.
- **Viewer: × on the stream tabs** (or Delete) to close one; never All streams nor the last stream; Open shows it
  again.

- **People as resources**: creation and pull add as GanttProject resources everyone assignable in the Jira
  projects of the stream (active users, display name and username only); resources are never removed.
- **Assignee**: the resource allocated in GanttProject is pushed as the Jira assignee (resolved among the users
  assignable to the issue; unknown names skipped, never unassigns), and a pull moves the allocation to the Jira
  assignee unless it was changed in the Gantt and not pushed yet.
- **Weekly baselines and progress report**: a "Week YYYY-Www" baseline at creation and at the first pull of
  each week; `jira-gantt status` writes a report for project managers: ready this week, slips against a baseline (by
  default the last weekly one), blocked, suspended, at risk, ending in the next two weeks.
- **Push to Jira** (`jira-gantt push`): preview of the planning of the latest `.gan` against Jira, then
  `--apply` after confirmation: start → Target start and Start Date, end → Due date and Target end, remaining
  estimate from the % complete; log and planning record of each push. Issues still to estimate are never pushed with
  invented values.
- **Suspensions as segments**: an issue that was suspended is split into "part 1", "part 2"… linked
  finish-to-start with the pause as lag, so the pause stays empty in the Gantt; the note lists the suspensions.
- **Red flag**: open issues flagged on Jira are red, and their note shows the flag, since when and the comment
  written with it (the only comment ever read); the line goes away when the flag is removed.
- **Pull from Jira** (`jira-gantt pull`): a new version built on the latest `.gan`, with a "Before pull" baseline;
  tasks matched only by Jira ID; names, columns and the dates of started or closed issues follow Jira, to-do dates and
  manual work stay; new issues added, gone ones marked; stops on planning changes not yet pushed unless `--merge`.
  Report of what changed. `jira-gantt versions` and `jira-gantt rollback` (a new version copying an older one).
- Reading of existing `.gan` files, also with the older Italian column names, which a pull renames.
- Feature 1, **stream creation** (`jira-gantt stream create`): from a list of tickets or a JQL, Jira is read and the
  first `v001` version of the `.gan` is written, validated against `ganttproject-3.4.xsd`, with the Jira snapshot
  (`.export.json`) and the report (`.diff.md`). The start of tasks already started or closed is the date of the first
  transition to "In Progress", read from the Jira history ("In progress since" column). `v001` contains the
  "Stream created" baseline, with the starting dates of every task.
- Jira token management in the Keychain: `jira-gantt token set | check | delete`.
- Jira REST v2 client limited to the allowed read endpoints.

### Changed

- **Flag**: a flag on Jira no longer makes the bar red (it does not mean the issue stopped); flagged issues are listed
  apart as "Flagged" and do not force the push confirmation.
- **In review** has its own bar color, purple `#8E24AA`; blue is for in progress only. The filter buttons of the
  viewer are grouped and filled with their color when on.
- **Perimeter as a union**: tickets, several JQL queries and exclusions together (`[perimeter]` with `tickets`,
  `jqls`, `exclude`); new commands `stream show`, `stream add`, `stream remove`, `stream exclude`, `stream include`, with
  the history of the changes in `stream.toml`. `stream create --jql` is repeatable and combinable with `--ticket`.
- **Stream workflow**: each `stream.toml` maps Jira status names to phases (`[workflow]`, editable by hand, defaults
  from a real workflow). Closed issues now **end when they became ready (Approved)**, not on the resolution date that
  Jira rewrites on release. New columns "Under review since" and "Released on"; % complete from Jira time tracking;
  warnings for statuses missing from the workflow or contradicting their Jira category.
- **Everything is in English**: code, documentation, CLI commands and options (`stream create`, `token set/check/delete`,
  `--description`, `--start-date`), messages, `stream.toml` keys, `.gan` column names, notes, baselines, holiday names
  and reports. Jira data can still be in any language. Files created before the translation keep working: Italian
  `stream.toml` keys, column names and estimate sources are still recognised when reading.
- Bar color depends on the **issue status**: green closed, red blocked or late, blue in progress, grey to do. Issues at
  risk (to estimate, Jira due date close) get a **note** with the reason. The `.diff.md` report has the legend, the red
  issues and the at-risk ones.
- The Jira URL no longer has a default: it is set in `JIRA_GANTT_JIRA_URL` (`.env` file). If missing, commands explain
  it instead of failing.
- The "Chiave Jira" column of the `.gan` is now "Jira ID" (same content, same id `tpc0`).

### Fixed

- Search by key on Jira Data Center: in `POST /rest/api/2/search` Data Center accepts `validateQuery` only as a
  boolean; `false` is sent instead of `"warn"`, which caused a 400 error.
