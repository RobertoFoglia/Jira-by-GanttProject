# Jira by GanttProject

**Plan your Jira projects in a real Gantt chart, track them week by week, and write the plan back to Jira.**

[![tests](https://github.com/RobertoFoglia/Jira-by-GanttProject/actions/workflows/tests.yml/badge.svg)](https://github.com/RobertoFoglia/Jira-by-GanttProject/actions/workflows/tests.yml)
![macOS | Linux | Windows](https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-informational)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)

Jira is great at tracking issues and poor at planning them. Jira by GanttProject turns a set of Jira epics or
tickets into a [GanttProject](https://www.ganttproject.biz/) chart: the hierarchy, dependencies, estimates, statuses
and people come from Jira, while dates and durations are planned in the Gantt. Every week a new version records what
changed, baselines show what slipped, and the dates you decide go back to Jira.

![The viewer: a stream with its baselines, a ticket in review, a flagged ticket and a slipping story](docs/images/viewer-tasks.png)

## Why you might like it

- **The Gantt is the plan, Jira is the tracker.** New issues, statuses, assignees and moves in the tree flow in from
  Jira; your planning is never overwritten. When Jira disagrees (a new estimate, a due date), you get a report, not
  a surprise.
- **Every pull is a new version.** Nothing is ever overwritten: `v001`, `v002`, … each with its Jira snapshot and a
  readable report of what changed. Roll back whenever you like.
- **See slips at a glance.** Weekly baselines under each bar: red when a task now ends later, green when earlier.
  Schedule index (SPI), forecast end, chronic slips and the critical path, computed for you.
- **Colors that mean something.** Every bar shows the status of its issue (to do, in progress, in review, done), and
  turns red or orange only when it needs you: blocked, late or falling behind.
- **A browser viewer GanttProject does not have.** Several baselines at once, all your streams in one chart, people
  overloaded across projects, filters for what is in review or critical, and one-click pull and push.
- **Safe by design.** The Jira token stays in your system keyring. Jira is written only by `push`, only for planning
  fields (dates, estimates, assignee, epic), and always after a preview you confirm.

## GanttProject instead of the Jira timeline

The Jira timeline is fine for a picture of the epics. To actually plan, you need a real Gantt:

| | Jira timeline | GanttProject + Jira by GanttProject |
|---|---|---|
| Change dates and durations | issue by issue, through the issue screen or the timeline bars of epics | **drag any bar, or type the date**: the successors move with it |
| Update % complete | not a planning field: derived from statuses or time tracking | **type it in the task**: the remaining estimate follows at the next push |
| Dependencies | "blocks" links, with no lag or type | finish-to-start, start-to-start, finish-to-finish, start-to-finish, **with lag** |
| Baselines | none | **as many as you like**, weekly ones automatically; red and green under each bar |
| Critical path, SPI, forecast end | no | **computed for you** |
| Load of each person | no | **per day, across every stream**: overloads in red |
| Tasks that are not issues | no | milestones and tasks of your own, kept only in the plan |
| What-if planning | every change is live on Jira at once | **plan freely in the file**, then push when you are happy |
| Works offline | no | **yes**: the plan is a file on your machine |
| History | the issue history | **one version per pull**, every one kept, with a readable report |
| Cost | the timeline comes with Jira; Gantt apps for Jira are usually paid per user | **free**: GanttProject is free and open source, this tool is free too, and nothing is installed on Jira |

Replanning becomes a matter of seconds: drag the bars, fix a percentage, move a story to another epic, save. When the
plan is right, one `push` writes the new dates, estimates, assignees and epics to Jira, after showing you exactly
what will change. And nothing has to be installed or paid for on the Jira side: a personal access token is enough.

## Try it in one minute, without Jira

The repository ships two made-up streams, so you can look around before connecting anything:

```bash
git clone https://github.com/RobertoFoglia/Jira-by-GanttProject.git
cd Jira-by-GanttProject
uv sync
uv run jira-by-ganttproject view --streams-dir docs/demo/streams
```

Your browser opens on the demo: *Customer portal* and *Data platform migration*, two weeks into the work.

## What it looks like

| | |
|---|---|
| ![All streams](docs/images/viewer-all-streams.png) **All streams in one chart**: one row per stream, its tasks below. | ![Resources](docs/images/viewer-resources.png) **Who is overloaded**: the load of each person, summed over every stream. |
| ![Push preview](docs/images/viewer-push-preview.png) **Push with a preview**: exactly what would change on Jira, field by field, before anything is written. | ![Legend](docs/images/viewer-legend.png) **A legend for every color and sign**, one key away (L). |
| ![Under review](docs/images/viewer-under-review.png) **What is in test**: development, the wait and the test on the same bar. | ![Dark theme](docs/images/viewer-dark.png) **Light and dark themes.** |

## Use cases

**The weekly status meeting.** On Monday morning run `pull` for your stream. The new version takes in what happened
on Jira, the terminal lists what is late, blocked, flagged or at risk, and a weekly baseline is added on its own.
`status` writes a progress report for the project managers: ready this week, slipped, ahead, ending soon, SPI per
epic and the critical path.

**Planning a release across teams.** Create one stream per line of work, plan them in GanttProject, then open the
viewer: the *All streams* tab puts them side by side, and *Resources* shows that the same person is booked at 300% in
week 47. Move the work in the Gantt and `push` the new dates to Jira.

**Keeping the test phase visible.** A ticket in review shows development, the wait for the test and the test itself
on one bar. Set "Test planned on" and "Test days" in GanttProject: the next pull ends the bar with the test, and the
push writes the right due date.

**Looking at plans that are not on Jira.** Point the viewer at any folder of `.gan` files:
`view ~/plans/new-product`. Each file becomes a tab, colored from its status, dates and % complete, with no Jira
connection at all.

## How it works

```mermaid
flowchart LR
    J[(Jira)] -- "stream create / pull<br/>(read only)" --> V["versions of the stream<br/>v001, v002, … .gan"]
    V -- "open, plan by hand" --> G[GanttProject]
    G -- "save" --> V
    V -- "view" --> B[Browser viewer]
    V -- "push: preview, then --apply<br/>(dates, estimates, assignee, epic)" --> J
```

1. **Define a stream** once: a name and a Jira perimeter (epics, tickets or JQL queries).
2. **Pull** whenever you like: a new version of the `.gan` with the news from Jira, built on the previous one.
3. **Plan** in GanttProject on the latest version: dates, durations, dependencies, tasks of your own.
4. **Compare** week by week with the baselines, in GanttProject or in the browser viewer.
5. **Push** the dates and estimates you decided back to Jira, after a preview.

## Installation

You need [uv](https://docs.astral.sh/uv/), [GanttProject](https://www.ganttproject.biz/) 3.3, a Jira Server or Data
Center 8.14 or later reachable from your machine (see [Jira compatibility](#jira-compatibility)) and a Jira Personal
Access Token.

```bash
uv sync
cp .env.example .env                       # set JIRA_GANTT_JIRA_URL to the URL of your Jira
uv run jira-by-ganttproject token set      # paste the token: it goes to your system keyring
uv run jira-by-ganttproject token check
```

Step by step for macOS, Linux and Windows: **[docs/installation.md](docs/installation.md)**.

## Quick start

```bash
uv run jira-by-ganttproject stream create "Customer portal" --ticket CP-1,CP-10   # epics, tickets and/or --jql
uv run jira-by-ganttproject open customer-portal       # plan it in GanttProject
uv run jira-by-ganttproject pull customer-portal       # every week: a new version with the news from Jira
uv run jira-by-ganttproject push customer-portal       # preview the dates and estimates to write to Jira
uv run jira-by-ganttproject push customer-portal --apply
uv run jira-by-ganttproject view                       # every stream in the browser
```

`jira-gantt` is a shorter name for the same command.

## Jira compatibility

The tool talks to Jira through the REST API v2 with a Personal Access Token, so it needs **Jira Server or Data
Center 8.14 or later** (the first version with personal access tokens).

| Jira | Status |
|---|---|
| Server 8.17 | **used in production**: stream creation, pull and push |
| Server and Data Center 8.14 – 9.12 | expected to work (same API), not tried yet |
| Data Center 10.x and 11.x | expected to work (the REST API v2 calls used are still there), not tried yet |
| Jira Cloud | **not supported**: different authentication, users by account id, epics as parent instead of Epic Link |

The **Target start** and **Target end** fields come with Advanced Roadmaps (included in Data Center since 8.15, a
separate app on Server). Without them the push writes the other fields: due date, Start Date, estimates, assignee and
epic.

## Feedback welcome

Have you tried it? Tell us how it went, especially on a Jira version not yet in the table above, or with a workflow,
language or setup different from ours. **[Open an issue](https://github.com/RobertoFoglia/Jira-by-GanttProject/issues)**
with:

- your Jira version and deployment (Server or Data Center: shown at the bottom of every Jira page, or in
  `/rest/api/2/serverInfo`);
- your operating system and GanttProject version;
- what worked, what did not, and the message you got (never paste your token, and leave out real issue data you
  cannot share).

Ideas, questions and "it worked for me" are just as welcome as bug reports.

## Documentation

The full guide is in **[docs/](docs/README.md)**:

| | |
|---|---|
| [Installation](docs/installation.md) | macOS, Linux and Windows, step by step |
| [Getting started](docs/getting-started.md) | the demo, then your first stream from Jira |
| [Concepts](docs/concepts.md) | streams, versions, the `.gan` as source of truth, the files |
| [Streams](docs/streams.md) | create a stream, change its perimeter, map its workflow |
| [Pull](docs/pull.md) | what a pull brings from Jira, and what it never touches |
| [Planning in GanttProject](docs/planning.md) | columns, testing phase, suspensions, notes, your own tasks |
| [Push](docs/push.md) | writing dates, estimates, assignees and epics back to Jira |
| [Baselines and progress](docs/progress.md) | baselines, the status report, SPI, forecast, critical path, risks |
| [The viewer](docs/viewer.md) | every feature of the browser viewer |
| [Colors and signs](docs/colors.md) | what every color, tint and sign means |
| [Configuration](docs/configuration.md) | `.env`, options, several streams folders |
| [Command reference](docs/cli.md) | every command and option |
| [Troubleshooting](docs/troubleshooting.md) | common questions and errors |
| [Jira access](docs/jira-access.md) | the endpoints and fields read and written |

## Development

```bash
uv run pytest                                                           # tests, with a fake Jira
uv run ruff check . && uv run ruff format --check . && uv run mypy src  # lint and types
uv run python scripts/screenshots.py docs/images --demo docs/demo/streams   # regenerate the demo and screenshots
```

The viewer page tests drive the Google Chrome installed on the machine through Playwright (no browser download);
without Chrome they are skipped. The CI runs everything on macOS, Ubuntu and Windows. The project rules are in
`CLAUDE.md`, the history of changes in `CHANGELOG.md`.
