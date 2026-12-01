
# GanttProject
Website: https://www.ganttproject.biz/
Git repository: https://github.com/bardsoftware/ganttproject
Version in use: **3.3.3322** (installed in `/Applications/GanttProject.app`). The 3.4 BETA (3.4.3396) was dropped
because it was too unstable; the `.gan` schema is still validated with `ganttproject-3.4.xsd`, and the files must open
in 3.3: verified on 2026-10-28, a `<slug>-latest.gan` (baselines, custom columns, colors, segments) opens in 3.3.3322
without errors. Several independent instances (`open -n -a GanttProject --args <file>`) open their file at
start-up without problems (verified 2026-10-29): this is what `jira-gantt open` does.

**Platforms** (decided on 2026-12-01): macOS, Linux and Windows. Developed and tried by hand on macOS; the CI
(`.github/workflows/tests.yml`) runs lint, mypy and the tests on all three. GanttProject is found where it is installed
by default (`services/launch.py`, `default_app`: `/Applications/GanttProject.app`; `ganttproject` on the PATH, or under
`/opt` or `/usr/share`; `%ProgramFiles%\GanttProject*\ganttproject.exe`), or set in `JIRA_GANTT_GANTTPROJECT_APP`.
On Linux and Windows every instance is a new detached process; the running instances are read with psutil on every
system. `<slug>-latest.gan` is a symbolic link: where links cannot be made (Windows without Developer Mode) the run
ends with a warning, and `open` and `view` take the latest version file directly. Starting a real GanttProject on
Linux and Windows is not verified yet.

# Language

- **The project language is English**: code, identifiers, docstrings, comments, tests, documentation, CLI commands and
  messages, `stream.toml` keys, `.gan` column names, notes and baselines, and the `.diff.md` reports.
- **Data coming from Jira can be in any language**: issue types (`Epic`/`Epica`, `Story`/`Storia`), status names
  (`Blocked`/`Bloccato`), field names, priorities, summaries and holidays. Never assume English when reading Jira data:
  rely on stable identifiers (status category, field schema, issue type flags) and, where names are unavoidable, accept
  the known variants in every language (see `jira/mapping.py`, `gan/colors.py`, `PRIORITIES` in `gan/builder.py`).
- **Older files in Italian are still read**: streams created before the translation (2026-10-23) have Italian
  `stream.toml` keys (`nome`, `descrizione`, `perimetro`, `ticket`, `data_partenza`, `creato_il`), Italian `.gan`
  column names (`gan/columns.py`, `OLD_NAMES`) and Italian estimate sources (`EstimateSource.OLD_NAMES`). They are
  accepted when reading; new files are always written in English.

# Purpose

The project is **Jira by GanttProject** (`jira-by-ganttproject`, as on GitHub, renamed on 2026-12-01): the command is
`jira-by-ganttproject`, with `jira-gantt` kept as its short name. What was saved before the rename keeps the old name,
so nothing breaks: the package `jira_gantt`, the `JIRA_GANTT_*` variables, the keyring service `jira-gantt` (saved
tokens) and the `[jira-gantt]` markers of the notes in the `.gan` files.

The application **follows project streams**. A **stream** (or topic) is a line of work the team carries on over time,
made of a set of Jira epics or tickets: for example "Digital signature" or "Archive migration".

Each stream has **one `.gan` file representing it**, which evolves through **successive versions**:

1. **The stream is defined** once: name, description and Jira perimeter (epic keys or a JQL).
2. **Every pull adds a new version** of the stream's `.gan`, built on the previous one. It takes from Jira what is
   missing (new issues) and updates the descriptive information. Previous versions are never touched.
3. **Planning is done by hand in GanttProject** on the latest version: dates, durations, dependencies, planning-only
   tasks.
4. **Progress is compared week by week** with **baselines**: under each bar GanttProject shows the plan of a previous
   week, red if the task now ends later and green if it ends earlier.
5. **Dates and estimates decided in the Gantt are written back to Jira** (`push`, `.gan` → Jira).

## Source of truth: the `.gan` file

The **latest `.gan` version of a stream is the source of truth** of the plan: dates, durations, dependencies, manual
tasks, notes and colors. Therefore:

- **From Jira to the `.gan`** arrive the **additions** (new issues in the perimeter), the **removals** (issues gone
  from the perimeter leave the new version), the **tree** (an issue moved on Jira to another epic or story moves in
  the Gantt, keeping everything it holds) and the **informational columns** (Status, Assignee, Type, Story points,
  Jira due date, % complete = 100 for Done issues). Whatever on Jira contradicts the planning of the `.gan`
  (estimate, due date) is **not applied**: it goes into the differences report.
- **From the `.gan` to Jira** due dates, estimates, assignees and the epic of the stories moved by hand are written,
  and on conflict the `.gan` wins.

## Streams: naming and versions

| Item | Rule | Example |
|---|---|---|
| Stream identifier | kebab-case slug, lowercase, no spaces or accents; never changes | `digital-signature` |
| Definition | `streams/<slug>/stream.toml`: `name`, `description`, `start_date` (optional), `created_at`, `[perimeter]` (`tickets`, `jqls`, `exclude`), `[workflow]`, `perimeter_history`. **The only file in `streams/` that may change**: edit it by hand or with `stream add/remove/exclude/include` | `streams/digital-signature/stream.toml` |
| `.gan` version | `streams/<slug>/history/<slug>-v<NNN>-<YYYY-MM-DD>.gan`: three-digit sequence number (certain order, even with several versions on the same day) and run date. All the version files (`.gan`, `.export.json`, `.diff.md`, `.plan.json`) live in `history/`; versions of streams created before it are still read from the stream folder and moved into `history/` at the next new version | `history/digital-signature-v001-2026-10-22.gan` |
| Files to read (stream folder) | everything else lives in `history/` (versions, push logs and records, progress reports). In the stream folder: `<slug>-latest.gan`, a relative symbolic link to the latest `.gan` (open it in GanttProject: saving writes into the linked version), and the copies `<slug>-latest.diff.md` (report of the latest version), `<slug>-latest.push.md` (log of the latest push), `<slug>-latest.status.md` (latest progress report), replaced at every new one; a regular file named `<slug>-latest.gan` is never replaced (warning). Files of the older layout are moved into `history/` at the next write | `digital-signature-latest.gan` |
| Jira snapshot of the version | next to the `.gan`, same name: `.export.json` | `digital-signature-v001-2026-10-22.export.json` |
| Version report | next to the `.gan`: `.diff.md` | `digital-signature-v001-2026-10-22.diff.md` |
| Progress report | `streams/<slug>/history/status-YYYY-MM-DD.md`, written by `status` (a second one on the same day gets `-2`); its header says when Jira was read for the version (date, hours and minutes, Rome time) | `status-2026-10-29.md` |
| Version record | next to the `.gan`: `.plan.json`, the planning the application wrote (start, duration, % by Jira ID), the parent of every issue as written (`parents`: an issue moved by hand keeps there its parent on Jira until pushed), origin (create, pull, rollback) and source version | `digital-signature-v002-2026-10-29.plan.json` |
| Inside the `.gan` | `<project name>` = stream name; `<description>` = description and perimeter; epics are the top-level tasks | `name="Digital signature"` |
| Baselines | `Stream created` (in `v001`); `Before pull YYYY-MM-DD HH:MM` (at every pull that moves a date, the dates of the previous version); `Week YYYY-Www` (weekly) | `Before pull 2026-10-29 09:00` |

- **Every run is additive**: it always creates a new file starting from the latest version of the stream and never
  overwrites or deletes previous versions, reports or snapshots. Only the two "latest" entries of the stream folder
  are replaced.
- **Terminal output of create, pull and push**: the issues to check (blocked or late) and at risk, with the reasons
  (at most 15 per section, the rest in the report), then a reminder of the `.md` to check (`<slug>-latest.diff.md`;
  after `push --apply` the push log). On `push --apply`, if there are points of attention the confirmation is
  **always asked**, even with `--yes`.
- The `streams/` folder is the **versioned history** of the streams. It contains real Jira data, so it is ignored by
  git and stays local.

## Decisions

| Topic | Decision |
|---|---|
| Stream perimeter | the **union** of **tickets** (any type: each ticket with everything below it, epic → stories and tasks → sub-tasks) and **JQL queries** (the results and their sub-tasks), plus the ancestors as containers, **minus the excluded issues** (with their sub-tasks; the stories of an excluded epic stay, without the epic). A non-existent ticket blocks the run. The older form (`ticket`, single `jql`) is still read. Changes are recorded in `perimeter_history`; issues added or removed enter or leave the Gantt at the next pull |
| Output | native `.gan` only. MSPDI and MPX do not carry baselines, neither on import nor on export (verified in the code) |
| Base of each version | `pull` copies the latest version: everything is kept (manual tasks, notes, colors, resources, views, baselines, dates, durations). The previous files are never touched; `rollback vNNN` adds a new version identical to an older one |
| Issues already present | matched **only by Jira ID** (the key never changes; if an issue moves to another project, Jira answers to the old key and the column is updated). **From Jira**: name (summary), informational columns, status, and the **dates of issues started, ready, released or discarded** (facts of the history). **From the `.gan`**: dependencies, manual tasks, colors chosen by hand, the user's text in notes, and the **dates of to-do issues**; Jira estimates and due dates that differ go into the report. % complete: 100 when ready; otherwise from Jira, unless changed in the `.gan` and not yet pushed |
| New issues | nested under their story or epic; duration from the estimate (28,800 s = 1 day); FS from "blocks" links; they start on the stream `start_date` (if missing: the day of the run) or after their predecessors; without an estimate they last 1 day with "Estimate source" = "to estimate" |
| Tree (decided on 2026-11-11) | at every pull each issue goes **under its Jira parent** (sub-task → story, story or task → epic, otherwise the "No epic" group), as the **same task**: id (so the baselines), dates, notes, dependencies, allocations and the tasks below it stay. The order of the children is the one of the `.gan` (a moved issue goes last under its new parent). **Moved by hand** in GanttProject = the parent in the `.gan` differs from the one recorded in the `.plan.json`: the `.gan` wins (even if the issue moved on Jira too), the report lists it and the push writes the Epic Link; records older than this (no `parents`) follow Jira. The report lists the moves ("Moved in the tree, as on Jira", "Moved by hand in the Gantt, kept") |
| Issues gone from the perimeter | **deleted from the new version** with everything below them, manual tasks included, together with the dependencies on them and their allocations; the previous versions keep them. Gone = moved under an issue outside the stream, no longer under an issue of the stream, removed with `stream remove`, excluded, or deleted on Jira; the report lists them with the reason. Ids of deleted tasks are never given to new tasks (the baselines keep them) |
| Incomplete read | every issue of the previous version (its `.export.json`) and of the `.gan` must come back from Jira or have a reason (moved, out of the perimeter, deleted). One still under an issue whose children are read (an epic of the tickets, a story or task of the perimeter), but not returned, means an incomplete read: the pull **stops** without writing anything |
| Changes not yet pushed | before a pull, the latest `.gan` is compared with the planning Jira knows (the last push of that version, otherwise its `.plan.json`, otherwise the "Stream created" baseline). If start, duration or % changed by hand and were never pushed, the pull **stops** and suggests `push`; with `pull --merge` the `.gan` keeps them and the report lists them |
| First version of a stream | generated entirely from Jira, with the same rules as new issues, and it already contains a **"Stream created"** baseline with the dates of every task (summaries included) as created: it is the starting reference of the stream |
| Stream workflow | each stream maps Jira **status names to phases** in the `[workflow]` section of `stream.toml` (`models/workflow.py`): to do, in progress, in review, ready, released, suspended, discarded. The Jira category is not reliable (in the real workflow Approved and Released are both *done*, and "Working" is *done* by mistake, mapped to in progress). Defaults come from the real workflow (English and Italian names), editable by hand per stream. Statuses missing from the map fall back to their category; missing or contradicting statuses are listed in the report |
| Dates from the Jira history | read for **every** issue (suspended statuses are in the *new* category). Start = **first transition to an in-progress or in-review status**. **End of a closed issue = first transition to a ready status (Approved)**, then released, then the resolution date: Jira rewrites the resolution date on release, which can be months later. Released is only information ("Released on" column). In-progress issues: from the start until the start date plus the remaining estimate. Dependencies do not move issues already started or closed. "Under review since" = start of the current review |
| % complete | 100 for ready, released and discarded issues; otherwise spent / (spent + remaining) from Jira time tracking (at most 99); summaries average their children weighted by duration |
| Baselines | kept, unless deleted by hand: in GanttProject, or with the × of their name in the viewer's Baselines menu (latest version only, after a confirmation; never "Stream created", the starting reference; the older versions keep them). Created by the application: "Stream created" and "Week YYYY-Www" at creation; "Before pull YYYY-MM-DD HH:MM" at every pull that moves some date (dates of the previous version; the names without a time written by older versions, "Before pull YYYY-MM-DD" and "… (n)", are renamed with the time of their pull, from the `.plan.json`); "Week YYYY-Www" **automatically at the first pull of each ISO week** whose dates differ from the latest weekly baseline (the updated dates: the reference for the weeks after). **A pull that moves no date adds no baseline** (decided on 2026-11-16): the report says so. GanttProject shows one baseline at a time |
| Jira columns in the `.gan` | Jira ID (the issue key, e.g. PROJ-123), Type, Status, Assignee, Story points, Jira due date, Estimate source, Jira estimate (days), In progress since, Under review since, Released on, Segment of, Test planned on, Test days: `tpc0`…`tpc13`. The last two are **filled by hand** (`USER_COLUMNS`: the application never writes them, see Testing phase). New columns are always **appended at the end**, so existing ids never change. Visible by default, in this order (decided on 2026-11-04): Jira ID, Name (`tpd3`), Assignee, Duration (`tpd6`), End date (`tpd5`), Begin date (`tpd4`), Status, Notes (`tpd15`), Resources (`tpd13`); the order of existing streams is the one in their `.gan` (changed from the viewer or GanttProject). Default GanttProject columns (`TaskDefaultColumn`, verified in 3.3: `tpd0` type … `tpd12` cost, `tpd13` resources, `tpd14` color, `tpd15` notes) can be shown in the view without a `taskproperty` definition. Columns added later to existing streams (Resources) are added **once**, at the next pull, and recorded in `columns_added` of the `.plan.json`: hidden by hand afterwards, they are never added again |
| Bar colors | from the **issue status** (`gan/colors.py`), first matching rule: **green** `#43A047` closed (always wins) → **red** `#E53935` blocked (status "blocked/bloccato/impedito", or an in-progress issue with an open "is blocked by" in the stream; for a to-do issue that link is just the dependency) or late (last day after the Jira due date, or already past) → **orange** `#FB8C00` behind schedule (decided on 2026-11-13: started, not in review, last day within 5 working days and % complete more than 15 points below the share of its working days already elapsed: it is going late, manage the risk) → **purple** `#8E24AA` in review (test and validation) → **blue** `#1E88E5` in progress → **grey** `#9E9E9E` to do or suspended. Light grey `#CFD8DC` for groups without an issue, discarded issues and issues no longer in Jira. The phases come from the stream workflow. "Today" = date of the version. The risk reasons (to estimate; Jira due date within 5 working days; behind schedule; in test for more than 5 working days) go into the **task note**, which starts with "At risk (computed on YYYY-MM-DD):"; only behind schedule has a color. A flag has no color (see Red flag). Legend, red, flagged and at-risk issues with their reasons in the `.diff.md`. In `update` the color is recomputed only if it is still a palette color: a color chosen by hand in GanttProject wins. **Files outside the streams** (a folder or a path in the viewer, decided on 2026-12-01): the application never wrote their colors, which may mean something else (e.g. a level of the tree), so the viewer recolors them (`file_status`): a **Status** the default workflow knows (English and Italian names) gives the phase color, with the alerts from the dates (closed wins, then a blocked status red, then red past the last day, then orange behind schedule while in progress); without a known Status, dates and % complete alone (`progress_status`: green at 100%, red past the last day, grey before the start, orange behind schedule, blue otherwise; 100% counts as ready for the To do filter); the file is not changed |
| Red flag (decided on 2026-11-13) | a flag on Jira (`Flagged`/`Contrassegnato`, e.g. "Impedimento") does **not** mean the issue stopped: the bar **keeps its status color**. The note of an open flagged issue gets "Flagged (<value>) since YYYY-MM-DD: <flag comment>" in the application section, and the viewer shows a **red flag ⚑ before the name** (the name and the row are not changed), with that line as tooltip; when the flag is removed the pull removes the line, so the flag disappears. Flagged issues are listed apart ("Flagged") in the terminal, the `.diff.md` and the progress report, next to the blocked or late ones, and do **not** count as points of attention for the push confirmation. The pull report lists flags added and removed; flags left on closed issues are ignored and listed as warnings |
| Testing phase (decided on 2026-11-13) | testing has no sub-task on Jira: it is the **in review** phase, on the bar of the issue itself (`services/review.py`, `gan/review.py`). The task of an issue in review spans development (until "Under review since"), the **wait for the test** and the **test**: "Test planned on" (set by hand) is when the test starts, empty = when the issue entered review; "Test days" (set by hand, default 1) its length. The pull ends the task with the test; past the end and not approved, the issue is late (red). The push due date is the end of the test, and the remaining estimate counts only development and test days, never the wait. "In test for N working days" (a risk reason over 5) counts from the test start: a test planned later is a decision, not a risk. The viewer draws development in green, the wait as a dashed line (no bar) and the test in purple (red or orange if late or behind) |
| Risk metrics (decided on 2026-11-13) | computed from the `.gan` only (`services/risk.py`; closed = 100% complete), shown in the progress report and the viewer: **critical path** (open tasks without float, backward pass from the end of the stream over FS/SS/FF/SF dependencies with lag; a summary is critical when a task below it is); **schedule index (SPI)** per epic and for the stream against the default baseline (the latest weekly one before this week, else "Stream created"): earned % / planned %, weighted by the baseline duration, and **forecast end** = baseline start + baseline span / SPI, never before the end planned for the open tasks; **chronic slips** (open issues later in each of the last 2+ weekly baselines, with the working days lost); **in test for too long** (above). Nothing is written to the `.gan` |
| Suspensions | periods in a suspended status (from the history: from entering it to the next transition) split the issue into **segments**: the issue task becomes a summary of "<key> part 1", "part 2"…, without a Jira ID but with the "Segment of" column, linked finish-to-start with a lag equal to the pause, so the pause stays empty. An open suspension lasts until the start date of the run, then the remaining work resumes. Segments have the status color of the issue (not lateness); allocations go on the segments; the note lists "Suspended since …" or "Suspended … → …". They belong to the application: every pull rewrites them, reusing their ids |
| Calendar | Mon–Fri, Italian national holidays, also written in the `.gan` (with English names) |
| Push (`.gan` → Jira) | for tasks with a "Jira ID" whose issue is not ready, released or discarded: start → **Target start** and **Start Date**; end (last working day) → **Due date** and **Target end**; for issues without child issues, **remaining estimate = working days (sum of the segments) × (100 − % complete) / 100 × 8h**, original estimate = working days × 8h only if empty on Jira. Stories with sub-tasks get dates only (Jira sums the sub-task estimates). Only values different from the current ones on Jira are written. Issues still "to estimate" with the provisional duration are skipped (estimates are never invented). A story or task **moved by hand** under another epic (or outside every epic) → **Epic Link** (removed outside every epic); a sub-task moved by hand is listed "to move by hand on Jira" (Jira Data Center cannot change the parent of a sub-task through REST); a story under a story is not representable and skipped. Moves are points of attention: the confirmation is always asked |
| Assignee | in the Gantt the assignee of an issue is the **resource allocated** to its work (the task, or its segments; the responsible one first), named with the Jira display name; the "Assignee" column is information only. **Pull**: the allocation follows the Jira assignee, unless changed in the Gantt and not pushed (then the pull stops, or keeps it with `--merge`). **Push**: a different resource becomes the Jira assignee, resolved among the users assignable to the issue (`GET /user/assignable/search`); an unknown or ambiguous name is skipped; a task without resources never unassigns; stories with sub-tasks have no assignee of their own |
| Resources | at creation and at every pull, **everyone assignable in the Jira projects of the stream** (projects from the issue keys; `GET /user/assignable/search?project=…`, active users only) becomes a GanttProject resource, named with the Jira display name, even if not allocated yet. Resources are never removed; the pull report lists the new ones. Only display name and username are kept (`export.json` `users`), never e-mail or other personal data |
| Manual tasks (no key) | they stay only in the Gantt; the push does not create issues |
| Conflicts on push | **the `.gan` wins**, even if the issue changed on Jira after the last pull; preview and log mark the overwritten values |

## Feature status

| # | Feature | Command | Status |
|---|---|---|---|
| 1 | Creation of a stream from a list of tickets or a JQL, with version `v001` | `stream create` | done (2026-10-22), tested with a fake Jira and on the real Jira |
| – | Token in the Keychain | `token set / check / delete` | done |
| – | New version of an existing stream from Jira, merged with the latest one; list of versions; rollback | `pull [--merge]`, `versions`, `rollback` | done (2026-10-26) |
| – | Push of dates and estimates to Jira, with preview, confirmation and log | `push [--apply] [--yes]` | done (2026-10-26) |
| – | Automatic weekly baselines; progress report for PMs (ready this week, slips against a baseline, blocked, flagged, suspended, at risk, ending in two weeks, SPI and forecast end per epic, chronic slips, critical path) | `status [--baseline]` | done (2026-10-26) |
| – | Several Gantts at the same time: one GanttProject instance per stream (macOS, Linux, Windows) | `open [SLUG\|PATH…]` | done (2026-10-29) |
| – | The tree follows Jira at every pull (moves, removals, incomplete reads stop the pull); the push writes the epic of the stories moved by hand | `pull`, `push` | done (2026-11-11) |
| – | Browser viewer, read-only, one tab per Gantt, refreshed at once when a file is saved (watch + Server-Sent Events), several baselines at once, each (but "Stream created") with a **×** deleting it from the latest version after a confirmation; an **All streams** tab, the last one (`services/global_view.py`, decided on 2026-11-16): every stream of the page in one Gantt, one row per stream (SPI and forecast end in its tooltip) with its tasks below, sub-tasks collapsed at first, the baselines of each stream kept apart and chosen from a tree, one branch per stream (up to 4 per stream, by default its latest weekly one; each bar compared only with the baselines of its stream), every resource merged by name with the load summed over the streams (cross-stream overload), the column layout a browser preference, PULL there pulling every stream one after the other (one that stops does not stop the others); an **Open** button listing the streams of the streams folder (`GET /api/streams`), one added as a new tab (`POST /api/open`) and to All streams; a **×** on every stream tab (or Delete) closing it (`POST /api/gantts/<i>/close`; never All streams nor the last stream; the tab keeps its index on the server, so Open shows it again); **Open**, **PULL** (light blue `#039BE5`) and **PUSH** (red `#E53935`) attached, tinted as the table rows; **PULL** and **PUSH** buttons per stream (the push in two steps: preview, then writing after a confirmation; both show the output of the CLI in a panel, with Copy), **To do** button (I) hiding the closed issues, ready and released (Approved, Done, Released…) with what is below them; **Under review** button (U) showing only the tickets in review (test and validation), with their ancestors dimmed; **Critical** button (C) showing only the critical path (critical bars outlined, their links drawn thicker); the three filters grouped, each filled with its color when on (To do blue, Under review purple); **⊟ Collapse all** and **⊞ Expand all** (`<` and `>`, decided on 2026-11-27) on the tasks and on the people in Resources, remembered per file, and Alt+click on a caret collapsing or expanding its whole branch; the testing phase of an issue in review on its bar (development green, wait dashed, test purple); SPI and forecast end of the stream in the status bar and of each epic in its name tooltip; a red flag ⚑ before the name of flagged tickets. Fills the window; the columns of the GanttProject table (`<view id="gantt-chart">`: order, names, widths; the others can be added), resizable and scrolling horizontally on their own; every bar shows its Jira ID and % complete (the Day zoom widens the days so they fit). Sorting by column inside the hierarchy (Shift+click for more columns), a filter field per column (text contains/`=`/`!`; numbers `>5`, `2..5`; dates `2026-10`, `a..b`; ancestors kept, dimmed), Tasks / Resources switch (resource load per working day like GanttProject: under 100%, 100%, overloaded), **Edit in GanttProject** button (the latest version only, one instance per file: confirmation only if a running GanttProject instance was started on that file, read from the running processes); table rows tinted with the **status color** (decided on 2026-11-18: the color of the bar without the alerts, `status_color` in `gan/colors.py`; red and orange, blocked, late or behind schedule, show only on the bar and on the **Jira ID** cell, which is tinted more strongly, so the status always shows; the accent at the start of the row keeps the status color); a **Legend** button in the status bar (or L) opening the explanation of every color and sign (`js/legend.js`) (a flat, light tint, 10% in the light theme and 16% in the dark one, and a 3px accent on the left; every text stays at least 4.5:1, WCAG AA); columns moved by dragging the headers (or Alt+←/→), resized and shown/hidden: **saved in the task table of the latest `.gan`**, so GanttProject shows the same (older versions: in the browser only); sort, filters and mode remembered per file in the browser. **On a folder** (`view <folder>`, decided on 2026-11-27): one tab per `.gan` at its top level (not below), named after the file, plus **All files**; never pulled or pushed (no PULL or PUSH, and no Jira configuration needed); a `.gan` that appears in the folder becomes a tab by itself; Open lists the files of the folder. **Several viewers side by side**: every viewer answers `GET /api/info` (port, process, folder, files shown); a new one probes ports 8765–8784 (`viewer/discovery.py`) and, without touching the running ones, opens the browser on the one already showing the same folder or files, otherwise starts on the first free port (`--port` forces one) | `view [SLUG\|PATH…\|FOLDER] [--port] [--no-browser]` | done (2026-10-29) |

# Technology stack

| Need | Choice |
|---|---|
| Language | Python ≥ 3.12 (the Mac has 3.13 as `python3`) |
| Project, dependencies, lock, run | **uv** with `pyproject.toml` and `uv.lock` (`brew install uv`) |
| CLI | **Typer** + **Rich** |
| `export.json` model and validation | **Pydantic v2** (also generates the JSON Schema) |
| Configuration | **pydantic-settings** (`JIRA_GANTT_*` variables and `.env`) |
| Reading, editing and validating the `.gan` | **lxml**, with `ganttproject-3.4.xsd` |
| Working days | **holidays** (`holidays.country_holidays("IT", language="en_US")`) |
| Topological order and cycles | `graphlib.TopologicalSorter` (standard library) |
| Differences report | **Jinja2** (templates in `src/jira_gantt/resources/templates/`) |
| Tests | **pytest**, **syrupy** (snapshots of the `.gan` files), pytest-cov; **Playwright** for the viewer page, driving the Google Chrome installed on the machine (`channel="chrome"`: no browser download; the tests are skipped without Chrome); **GitHub Actions** on macOS, Ubuntu and Windows (`.github/workflows/tests.yml`) |
| Viewer page | plain HTML, CSS and **ES modules** in `resources/viewer/` (no framework, no CDN: works offline), served by the viewer server under `/static/` |
| Quality | **ruff** (lint and formatting), **mypy** |
| Our MCP server (phase 2) | **FastMCP**, included in the Python `mcp` SDK |
| REST API (phase 3) | **FastAPI** (generated OpenAPI, same Pydantic models), SSE for long operations |
| Jira access | **httpx**: our own REST v2 client, with only the allowed endpoints (reads, plus writing dates and estimates on pust) |
| Jira client tests | **respx** (fakes httpx responses: no real Jira calls in tests) |
| Jira token storage | **keyring**: the Keychain on macOS, the Credential Manager on Windows, the Secret Service on Linux |
| Running GanttProject instances | **psutil** (command lines of the processes, on every system) |

- A bash script, if needed, only calls `uv run jira-by-ganttproject <command>`.

# Architecture: one core, three entry points

```
                          ┌── CLI (Typer)              phase 1   jira_gantt/cli/
core jira_gantt/        ──┼── MCP server (FastMCP)     phase 2   jira_gantt/mcp_server/
 services/ + models/      └── REST API (FastAPI) + UI  phase 3   jira_gantt/api/
```

- **Rule: no logic in the entry points.** CLI, MCP server and REST API are thin shells: they convert input and output,
  call a core service and handle errors. Calculations, merging, baselines, validation and reports live only in the
  core, which never imports Typer, FastMCP or FastAPI.
- Every feature starts as a **service function** with Pydantic models as input and output, tested with pytest. Then it
  is exposed from the entry points that need it, without duplicating it.
- **Phase 1, CLI**: single entry point, `uv run jira-by-ganttproject <command>`. The core reads Jira itself (`jira/` package) and
  saves what it downloaded in the version's `.export.json`: it is the snapshot of the read, and the push uses it to
  find out what changed in the `.gan`.
- **Phase 2, MCP server**: the same services become tools Claude calls directly (e.g. `fetch_from_jira`,
  `generate_version`, `create_baseline`, `list_versions`, `differences_report`, `push_preview`); applying the push
  to Jira always stays an action confirmed by the user.
- **Phase 3, REST API + UI**: FastAPI exposes the services (e.g. `GET /streams`, `POST /streams`,
  `POST /streams/{slug}/versions`, `GET /streams/{slug}/versions`, `GET /streams/{slug}/versions/{date}/report`,
  `GET /streams/{slug}/versions/{date}/gan`, `POST /streams/{slug}/push`). The UI (React, Vue or HTMX) uses a
  TypeScript client generated from the OpenAPI and receives the progress of long operations through SSE. Added value:
  a Gantt in the browser with **several overlapping baselines**, which GanttProject does not show (e.g. frappe-gantt,
  MIT license).

## Project structure (standard Python layout, PyPA "src layout")

```
.
├── pyproject.toml              PEP 621: metadata (project `jira-by-ganttproject`), dependencies, [project.scripts]
│                               jira-by-ganttproject and jira-gantt (the short name) = "jira_gantt.cli:app",
│                               [dependency-groups] dev, ruff, mypy, pytest and coverage configuration
├── uv.lock                     locked dependencies (in the repository)
├── .python-version             3.13 (read by uv)
├── README.md                   what it is, screenshots, use cases, installation, quick start (for newcomers)
├── CHANGELOG.md                Keep a Changelog, SemVer versions
├── .gitignore                  .venv/, __pycache__/, caches, .coverage, .env, streams/
├── .env.example                configuration variables, no secrets (the real .env is ignored by git)
├── CLAUDE.md
├── docs/                       the user guide, one .md per topic (README.md is its index), jira-access.md;
│                               images/ (screenshots) and demo/streams/ (made-up demo streams, committed),
│                               both generated by scripts/screenshots.py
├── scripts/                    screenshots.py: the demo streams on the fake Jira of the tests, and the screenshots
├── .github/workflows/          tests.yml: lint, mypy and pytest on macOS, Ubuntu and Windows
├── src/
│   └── jira_gantt/
│       ├── __init__.py         __version__
│       ├── __main__.py         python -m jira_gantt → CLI
│       ├── py.typed            typed package (PEP 561)
│       ├── config.py           settings with pydantic-settings (env JIRA_GANTT_*)
│       ├── models/             Pydantic models: Jira issues, stream definition, snapshot
│       ├── services/           CORE: fetch, plan, streams, create_stream, report, perimeter, versions, pull, push
│       ├── gan/                building, columns, colors and XSD validation of the .gan (lxml)
│       ├── workdays.py         working days and Italian holidays (holidays)
│       ├── clock.py            current time (replaceable in tests)
│       ├── jira/               Jira access and token in the Keychain (keyring)
│       ├── resources/          package data, read with importlib.resources:
│       │   ├── ganttproject-3.4.xsd
│       │   ├── templates/      Jinja2 report templates
│       │   └── viewer/         the viewer page: index.html, viewer.css, js/ (app, state, util, toolbar, table,
│       │                       chart, interact, pull, legend: one ES module each)
│       ├── cli/                phase 1: Typer, no logic
│       ├── viewer/             browser viewer: local server (standard library), no logic; page in resources/viewer/
│       ├── mcp_server/         phase 2: FastMCP, no logic
│       └── api/                phase 3: FastAPI, no logic
├── tests/
│   ├── conftest.py             shared fixtures (in-memory Keychain, fake Jira)
│   ├── unit/                   one test file per core module
│   └── integration/            CLI with typer.testing.CliRunner (later MCP and API), with syrupy snapshots;
│                               viewer server (HTTP) and viewer page (Playwright)
└── streams/                    one folder per stream, ignored by git (versioned history, local only)
    └── <slug>/
        ├── stream.toml         name, description, Jira perimeter, start date
        ├── <slug>-latest.gan       symbolic link to the latest version in history/ (open this one)
        ├── <slug>-latest.diff.md   copy of the report of the latest version
        ├── <slug>-latest.push.md   copy of the log of the latest push
        ├── <slug>-latest.status.md copy of the latest progress report
        ├── history/
        │   ├── push-YYYY-MM-DD-vNNN.md / .json     push logs and planning written
        │   ├── status-YYYY-MM-DD.md                progress reports
        │   ├── <slug>-vNNN-YYYY-MM-DD.gan          versions, one per run, never overwritten
        │   ├── <slug>-vNNN-YYYY-MM-DD.export.json  Jira snapshot used for that version
        │   ├── <slug>-vNNN-YYYY-MM-DD.plan.json    planning written by the application
        │   └── <slug>-vNNN-YYYY-MM-DD.diff.md      version report
        └── import-YYYY-MM-DD.md             log of the Jira imports
```

Conventions:

- Everything in **English** (see "Language"), names following PEP 8.
- **Absolute imports** (`from jira_gantt.services import merge`). The core (`models/`, `services/`, `gan/`, `jira/`,
  `workdays.py`) never imports `cli/`, `mcp_server/` or `api/`.
- Type annotations everywhere; mypy in `strict` mode on `src/`.
- Resources (XSD, templates) live **inside the package** and are read with `importlib.resources`, so they work when the
  package is installed too.
- Configuration only from environment variables or `.env` (pydantic-settings); no secrets in the repository.
- Version in `pyproject.toml` (SemVer), exposed as `jira_gantt.__version__`.

## Commands

```bash
uv sync                                    # creates the environment and installs the locked dependencies
uv run jira-by-ganttproject token set                # asks for the token (hidden input) and saves it in the Keychain
uv run jira-by-ganttproject token check              # tries the token on /rest/api/2/myself, without showing it
uv run jira-by-ganttproject stream create "Digital signature" --ticket PROJ-12,PROJ-40   # and/or --jql "…" (repeatable); [--slug] [--description] [--start-date YYYY-MM-DD] [--streams-dir PATH]
# --streams-dir PATH on every stream command (stream …, pull, push, status, versions, rollback, open, view): the folder of the streams
# instead of JIRA_GANTT_STREAMS_DIR or ./streams; a stream created there is found only with the same option (decided on 2026-11-27)
uv run jira-by-ganttproject stream show digital-signature           # perimeter, exclusions and their history
uv run jira-by-ganttproject stream add digital-signature -t PROJ-50 --jql "…"   # stream remove … / exclude KEY… / include KEY…
uv run jira-by-ganttproject pull digital-signature [--merge]   # reads Jira and adds a version (stops on changes not yet pushed)
uv run jira-by-ganttproject versions digital-signature  # versions with date, origin, tasks, baselines, pushes
uv run jira-by-ganttproject rollback digital-signature v003   # adds a new version identical to v003
uv run jira-by-ganttproject status digital-signature [--baseline "Week 2026-W43"]   # progress report: status-YYYY-MM-DD.md
uv run jira-by-ganttproject open [digital-signature …]  # each Gantt in its own GanttProject instance; every stream by default
uv run jira-by-ganttproject view [digital-signature …]  # browser viewer on http://127.0.0.1:8765 (or the next free port), one tab each, PULL and PUSH buttons; Ctrl+C stops it
uv run jira-by-ganttproject view ~/plans                # every .gan of a folder, one tab each, no pull or push; next to the viewers already running
uv run jira-by-ganttproject push digital-signature      # preview towards Jira of the latest version (no writes)
uv run jira-by-ganttproject push digital-signature --apply   # writes dates and estimates, after confirmation
uv run python -m jira_gantt --help         # same as the jira-gantt command
uv run pytest                              # tests (--snapshot-update only for intended changes)
uv run pytest --cov=jira_gantt             # coverage
uv build                                   # wheel and sdist in dist/
uv run ruff check --fix . && uv run ruff format . && uv run mypy src
```

# Rules

- **Jira is read to generate the `.gan` and written only by the push**, and only due date, Target start/end, Start
  Date, estimates, assignee and Epic Link of issues already in the `.gan`. No other write: no new issues, no summary, status,
  links, comments, transitions or attachments. Only the endpoints and fields listed in "Jira access".
- **The push always has two steps**: first the preview, without writes (`jira-gantt push <slug>`), then applying it
  only with `--apply`, after the user's confirmation. Every application leaves a log
  `streams/<slug>/history/push-YYYY-MM-DD-vNNN.md` (copied to `<slug>-latest.push.md`, shown in the terminal) (issue, field, Jira value before, value written) and the planning written
  (`.json`), so the next pull knows it is on Jira. Claude never runs `--apply` without the user's explicit request.
- **The browser viewer can pull and push** (decided on 2026-11-11), with the same two steps: the PUSH button shows the
  preview (nothing written) and writes that same preview only after the user's confirmation in the page (always
  asked, with the points of attention); it is refused if the file changed after the preview or the preview is older
  than 15 minutes. It listens on 127.0.0.1 only; every write (`POST …/pull`, `…/push`, `…/edit`, `…/columns`, `…/delete-baseline`) needs
  the session token of the page and a local Host/Origin; so does `POST /api/open` (Open button: adds a stream of
  the streams folder, or on a folder one of its files, as a new tab) and `POST …/close` (the × of a tab). Changes not yet pushed stop the pull there too, and the page
  offers the push or the merge.
- **The viewer writes into a version only the task table and the baselines deleted, of the latest one**
  (`POST …/columns`, `services/table_layout.py`): order, widths and visible columns, i.e. the `<field>`s of
  `<view id="gantt-chart">`, as GanttProject does when it saves; and (`POST …/delete-baseline`,
  `services/baseline_delete.py`, decided on 2026-11-17) a baseline deleted with the × of its name in the Baselines
  menu, after a confirmation, never "Stream created". Only if the file did not change since the page read it
  (revision check: a save in GanttProject is never overwritten), validated with the XSD, written atomically. Planning
  is untouched, so it never looks like a change not yet pushed. Older versions are never written: there the layout
  is a browser preference and the baselines have no ×.
- **One GanttProject instance per file**: `open` and `view` never list the same file twice (two instances on one
  file overwrite each other's saves).
- **The `.gan` is the source of truth**: Jira data contradicting the plan in the `.gan` never changes it; it goes into
  the report.
- **The Jira token lives only in the system keyring** (the macOS Keychain, the Windows Credential Manager, the Linux Secret Service), through `keyring`. Never in the repository, in `export.json`, in
  `.env`, in logs, in error messages or on the command line. Claude does not read it and does not print it.
- **Never overwrite or delete** files in `streams/`: every run adds a new version of the stream. The only exceptions
  are `stream.toml`, the definition of the stream (perimeter and workflow), rewritten atomically, and
  the `<slug>-latest.*` entries of the stream folder, moved to the newest file.
- **Task `id`s stay stable** across versions: baselines are linked to tasks by `id`. The link between task and issue
  is the "Jira ID" column.
- Every `.gan` produced must pass validation against `ganttproject-3.4.xsd` before it is delivered.
- Missing Jira values (estimates) are never invented: they are proposed to the user and marked in "Estimate source".
- **The user guide follows the code**: a feature added or changed updates its page in `docs/` (and the README when it
  is a highlight); a viewer change that shows on screen regenerates the screenshots and the demo
  (`uv run python scripts/screenshots.py docs/images --demo docs/demo/streams`). The demo and the screenshots are made
  up from scratch on the fake Jira: never real data.
- **No reference to the organisation** in the repository files (URLs, hosts, real ticket keys): examples use
  `https://jira.example.com` and fictitious keys such as `PROJ-123`. Real data lives only in `.env` and `streams/`,
  both ignored by git.

# The .gan format: key facts (details in `ganttproject-3.4.xsd`)

- Tasks are nested by hierarchy; `start` is `YYYY-MM-DD`; `duration` is in **working days**; `meeting="true"` marks a
  milestone.
- `<depend>` sits **in the predecessor task**, with `id` = successor; `type` 1=SS 2=FS 3=FF 4=SF; `hardness` Strong
  or Rubber.
- `priority`: 3 lowest, 0 low, 1 normal, 2 high, 4 highest. `webLink` must be URL-encoded.
- Custom columns: `<taskproperty id="tpcN" type="custom" valuetype=…>`, with the values in `<customproperty>`.
- Notes: `<notes><![CDATA[…]]></notes>`, first child of the task. The application writes only its own section,
  between `[jira-gantt]` and `[/jira-gantt]`, and rewrites it at every run; the user's text outside it is never touched
  (`gan/notes.py`).
- Baselines: `<previous><previous-tasks name><previous-task id start duration meeting super/>`. GanttProject shows
  **one at a time**, and compares only the **end date** (if it is the same, no bar is drawn).
- In `<view>` GanttProject reads only the **last consecutive run** of `<option>`: they must all be written together.
- The task table is `<view id="gantt-chart">`: the visible columns as `<field id name width order/>` in table order,
  **then** the `<option id="filter.*">`. GanttProject 3.3 writes the names in the language of its interface ("Nome",
  "Durata") and `order` values may repeat: the application keeps the names it finds, writes `order` 0..n-1 and puts
  every field before the options (`gan/builder.py`: `set_view_columns`, `add_view_column`).
- Opening a `.gan` by double-click while GanttProject is starting fails ("Unknown view with ID=0"): start GanttProject
  first, then use Project → Open.
- Headless export (`-export`) **does not work** on macOS (it opens the UI and fails): verification is done with the XSD
  plus a manual open.

# Jira access (details in `docs/jira-access.md`)

The project calls Jira **itself**, with its own REST client.

- **Jira Data Center**, REST API **v2**. The URL is not in the code or the repository: it is set in
  `JIRA_GANTT_JIRA_URL`, in the `.env` file (ignored by git; template in `.env.example`). If missing, commands stop
  with a clear message.
- **Authentication**: Personal Access Token in the `Authorization: Bearer <token>` header. Checked with
  `GET /rest/api/2/myself` (200 valid, 401/403 rejected, no answer = network or VPN not reachable).
- **Token in the Keychain**: `keyring.set_password("jira-gantt", <Jira URL>, token)` and `keyring.get_password(...)`.
  It is entered with `jira-gantt token set` (hidden input) and read only inside `jira/`, at call time.
- **Allowed endpoints**, enforced by the `jira/` package: it exposes only these functions, nothing else.
  - Reads:
    - `GET /rest/api/2/myself`: token check;
    - `GET/POST /rest/api/2/search`: JQL, in pages of 50 with `startAt`. In the POST body `validateQuery` must be a
      boolean on Data Center (`false` for lenient searches by key), not `"warn"`;
    - `GET /rest/api/2/field`: ids of the instance's "Story Points", "Epic Link", "Flagged", "Target start",
      "Target end" (by schema, Advanced Roadmaps) and "Start Date" fields;
    - `GET /rest/api/2/status`: statuses with their category, to recognise "In Progress";
    - `GET /rest/api/2/user/assignable/search`: users assignable in a project (the resources of the Gantt, at creation
      and pull) or to an issue (to resolve a resource name on push); only display name and username are kept;
    - `GET /rest/api/2/project/{key}`: issue types.
  - **Only write**: `PUT /rest/api/2/issue/{key}` (`JiraClient.update_planning`), with the body limited to `duedate`,
    the Target start, Target end and Start Date custom fields, `timetracking` (`remainingEstimate`, plus
    `originalEstimate` only if empty on Jira), `assignee` (`{"name": <username>}`) and the Epic Link custom field (the
    epic key, or `null` to remove it: a story moved by hand in the Gantt). The client builds the body
    itself and rejects any other field or path. Estimates are written in **hours** (days × 8h), so they do not depend
    on how many hours "1d" is worth in Jira.
- **Push mapping**:
  - the due date is the **last working day** of the task: in GanttProject the end is exclusive, so one working day is
    subtracted;
  - estimate: the **remaining estimate** (`remainingEstimate`) is updated; the **original estimate** is written only if
    empty on Jira, so it stays the initial reference;
  - Done issues are not touched.
- **Downloaded fields, only these**: `summary, status, issuetype, priority, parent, subtasks, issuelinks, assignee,
  duedate, resolutiondate, timeoriginalestimate, timeestimate, timespent` plus the ids of Story Points, Epic Link and
  Flagged. No description or attachments: the `.gan` does not need them.
- **Comments: only the flag comment.** The `comment` field is requested only for open flagged issues, and only the
  comment written together with the flag (same author, within two minutes of the change of `Flagged`, Jira's
  "(flag) Flag added" line removed) is kept, in the task note and in `export.json`. Every other comment is ignored.
- **Status history**: only for issues already started or closed, with `expand=changelog` and the `status` field only;
  only the first transition to a status of the "In Progress" category is read (status ids from
  `GET /rest/api/2/status`).
- **Hierarchy** (Data Center): stories and tasks of an epic with `"Epic Link" in (…)`, sub-tasks with `parent in (…)`,
  ordered by `Rank ASC`.
- **Call strategy: direct REST v2 with `httpx`** (decided on 2026-10-22). The `jira/` package contains a synchronous
  client with Bearer, timeout, pagination and errors translated into domain exceptions (token rejected, Jira
  unreachable, issue not found), never with the token in messages. Rejected: mcp-atlassian (one more process, token
  passed to a child) and atlassian-python-api (exposes every write).

## Prerequisites (user actions)

1. **Jira URL**: copy `.env.example` to `.env` and set `JIRA_GANTT_JIRA_URL`.
2. **Network**: Jira reachable (VPN on, if needed).
3. **Token**: on Jira, Profile → Personal Access Tokens → Create token; then `uv run jira-by-ganttproject token set`.
4. **Check**: `uv run jira-by-ganttproject token check` must answer with your name.
