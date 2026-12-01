# Getting started

Two tours: the demo first, which needs neither Jira nor GanttProject, then your first stream from Jira. Install
first: [Installation](installation.md).

## 1. The demo, without Jira

```bash
uv run jira-by-ganttproject view --streams-dir docs/demo/streams
```

The browser opens on two made-up streams, two weeks into the work:

- **Customer portal** (`CP-…`): single sign-on, online payments, notifications;
- **Data platform migration** (`DP-…`): a warehouse moving to a new platform.

![The demo in the viewer](images/viewer-tasks.png)

Things to try:

| Do this | You see |
|---|---|
| Look at **CP-3** | development in green, then the test: the test should already be over, so its end is red (late) |
| Hover the ⚑ before **CP-4** | the flag comment written on Jira: the work is blocked by an impediment |
| Look under **CP-11** | the red line under the bar: it now ends later than in the selected baseline |
| Press **L** | the legend of every color and sign |
| Click **Under review** (U), then **Critical** (C) | only the tickets in test, then only the critical path |
| Open the **All streams** tab | both streams in one chart |
| Switch to **Resources** (R) on All streams | Laura Bianchi is overloaded: she works on both streams |
| Click a column header, type `>5` in the filter under Duration | sorting and filtering inside the hierarchy |

PULL and PUSH talk to Jira, so they do not work on the demo: they answer with an error. The push preview shown in
the README comes from the same demo on a simulated Jira.

## 2. Your first stream

### Choose the perimeter

A stream is a line of work you follow over time: some epics, some tickets, or the results of a JQL query. Each
ticket brings everything below it (epic → stories and tasks → sub-tasks).

```bash
uv run jira-by-ganttproject stream create "Customer portal" \
    --ticket CP-1,CP-10,CP-20 \
    --description "The new self-service portal" \
    --start-date 2026-11-18
```

- `--ticket` and `--jql` can be combined and repeated.
- `--start-date` is when the work still to do starts; today by default.
- The identifier (slug) comes from the name: `customer-portal`.

The terminal lists what to look at first: blocked or late issues, flagged issues, and issues at risk with the
reasons. The full report is in `streams/customer-portal/customer-portal-latest.diff.md`.

### Plan it in GanttProject

```bash
uv run jira-by-ganttproject open customer-portal
```

GanttProject opens on `streams/customer-portal/customer-portal-latest.gan`. Epics are the top-level tasks, stories
and tasks are below them, sub-tasks below the stories.

- Started and closed issues already have their dates from the Jira history.
- Issues to do start on the start date, or after the issues that block them.
- Issues without an estimate last 1 day and are marked "to estimate".

Plan the work to do: dates, durations, dependencies, and tasks of your own if you need them. Save (Ctrl+S / ⌘S).
See [Planning in GanttProject](planning.md).

### Write the plan to Jira

```bash
uv run jira-by-ganttproject push customer-portal            # preview: nothing is written
uv run jira-by-ganttproject push customer-portal --apply    # writes, after your confirmation
```

The preview lists, issue by issue, the dates, estimates and assignees the Gantt would write, next to the values on
Jira. See [Push](push.md).

### Follow it week by week

```bash
uv run jira-by-ganttproject pull customer-portal
```

```text
Stream Customer portal: v002 built on v001.
  streams/customer-portal/history/customer-portal-v002-2026-11-16.gan
  new: 0, dates moved: 3, status changes: 2, renamed: 0, moved in the tree: 0, removed: 0, Jira values not applied: 0
  baseline: Before pull 2026-11-16 09:00
  open in GanttProject: streams/customer-portal/customer-portal-latest.gan (reopen it after every pull)

To check: blocked or late (1)
  late  CP-3 — Two-factor authentication
Flagged (1)
  CP-4 — Session timeout policy: Flagged (Impediment) since 2026-11-13: Waiting for the sign-off of the security team
At risk (3)
  CP-4 — Session timeout policy: behind schedule: 14% complete, 44% expected by today, ends on 2026-11-20
  CP-14 — Payment provider sandbox: behind schedule: 33% complete, 67% expected by today, ends on 2026-11-19
  CP-13 — Invoices as PDF: to estimate: there is no estimate on Jira, the 1-day duration is provisional
Check the report: streams/customer-portal/customer-portal-latest.diff.md
```

Each pull adds a version and keeps everything you planned. If GanttProject is open on the stream, reopen the file
(Project → Open) to see the new version. See [Pull](pull.md).

### Report on progress

```bash
uv run jira-by-ganttproject status customer-portal
```

It writes `streams/customer-portal/customer-portal-latest.status.md`: ready this week, slipped, ahead, blocked, flagged,
at risk, ending in two weeks, SPI and forecast end per epic, chronic slips and the critical path. See
[Baselines and progress](progress.md).

### Look at everything in the browser

```bash
uv run jira-by-ganttproject view
```

One tab per stream, plus All streams. See [The viewer](viewer.md).

## A typical week

| When | Command | What for |
|---|---|---|
| Monday morning | `pull <slug>` | the news from Jira; a weekly baseline is added at the first pull of the week |
| Monday morning | `status <slug>` | the progress report for the status meeting |
| During the week | GanttProject or `view` | replan what moved |
| After replanning | `push <slug>`, then `push <slug> --apply` | Jira gets the new dates and estimates |
