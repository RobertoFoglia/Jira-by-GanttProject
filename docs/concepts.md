# Concepts

## Stream

A **stream** (or topic) is a line of work the team carries on over time: *Customer portal*, *Data platform
migration*. It is made of Jira epics or tickets, its **perimeter**. A stream has:

- a **name** ("Customer portal") and a **slug**, its identifier: lowercase kebab-case, never changes
  (`customer-portal`);
- a **perimeter**: tickets, JQL queries and exclusions (see [Streams](streams.md));
- a **workflow** map: which Jira statuses mean to do, in progress, in review, ready, released, suspended, discarded;
- one **`.gan` file** representing it, which evolves through **versions**.

## Versions

Every run that reads Jira adds a **new version** of the stream's `.gan`, built on the previous one:
`v001`, `v002`, `v003`… **Previous versions are never touched**: they are the history of the stream.

- `stream create` writes `v001`, entirely from Jira.
- `pull` copies the latest version, takes from Jira what changed, and writes the next one.
- `rollback <slug> v003` adds a new version identical to `v003`. Nothing is deleted.

## The `.gan` is the source of truth

The **latest version** holds the plan: dates, durations, dependencies, your own tasks, notes and colors.

| From Jira to the `.gan` (pull) | From the `.gan` to Jira (push) |
|---|---|
| new issues of the perimeter | due dates, Target start/end, Start Date |
| issues gone from the perimeter (removed from the new version) | remaining and original estimates |
| the tree: an issue moved to another epic or story moves in the Gantt | the assignee (the resource allocated in the Gantt) |
| summary, status, type, assignee, story points, Jira due date | the Epic Link of stories moved by hand to another epic |
| dates of issues already started, closed or released (facts of the history) | |
| % complete = 100 for closed issues | |

What Jira says against the plan (a different estimate, a due date) **is not applied**: it goes into the report.
On a push, the `.gan` wins.

## Planning: by hand, in GanttProject

The application builds and updates the `.gan`; **you plan**: move bars, change durations, add dependencies and tasks
of your own. Then `push` writes the dates and estimates you decided to Jira.

A pull **stops** if you changed the planning and did not push it yet, so nothing is lost by mistake:
push first, or `pull --merge` to keep your changes and pull anyway.

## Baselines

A baseline is a frozen copy of the dates of every task. GanttProject draws it under each bar; the viewer draws
several at once.

| Baseline | Added |
|---|---|
| `Stream created` | at creation: the starting reference, never deleted |
| `Week YYYY-Www` | at creation, then at the first pull of each ISO week whose dates differ from the latest weekly one |
| `Before pull YYYY-MM-DD HH:MM` | at every pull that moves some date: the dates of the previous version |

See [Baselines and progress](progress.md).

## Files of a stream

```text
streams/
└── customer-portal/
    ├── stream.toml                       definition: name, perimeter, workflow (the only file you may edit)
    ├── customer-portal-latest.gan        link to the latest version: open this one in GanttProject
    ├── customer-portal-latest.diff.md    report of the latest version
    ├── customer-portal-latest.push.md    log of the latest push
    ├── customer-portal-latest.status.md  latest progress report
    └── history/
        ├── customer-portal-v001-2026-11-02.gan          version 1
        ├── customer-portal-v001-2026-11-02.export.json  what was read from Jira for it
        ├── customer-portal-v001-2026-11-02.plan.json    the planning the application wrote
        ├── customer-portal-v001-2026-11-02.diff.md      its report
        ├── customer-portal-v002-2026-11-16.gan          version 2, and so on
        ├── push-2026-11-18-v002.md / .json              push logs and the planning written
        └── status-2026-11-16.md                         progress reports
```

- Version files are named `<slug>-v<NNN>-<YYYY-MM-DD>`: a three-digit number (a sure order, even with several versions
  on one day) and the day of the run.
- `<slug>-latest.gan` is a symbolic link: saving in GanttProject writes into the version it points to. Where links
  cannot be made (Windows without Developer Mode) it is not created, and `open` and `view` take the latest version
  directly.
- The `streams/` folder contains real Jira data: it is ignored by git and stays on your machine.

## Inside the `.gan`

- Project name = stream name; project description = description and perimeter.
- Epics are the top-level tasks; stories and tasks below; sub-tasks below stories. Issues without an epic go in a
  "No epic" group.
- Each issue task has a **Jira ID** column (`CP-11`), the link between task and issue. Task ids never change, because
  baselines refer to them.
- Jira data go into extra columns (Type, Status, Assignee, Story points, …): see [Planning in GanttProject](planning.md).
- The note of a task has an application section between `[jira-gantt]` and `[/jira-gantt]`, rewritten at every run
  (risks, flag, suspensions); whatever you write outside it is never touched.
- Calendar: Monday to Friday, with the Italian national holidays.

## Languages

The application speaks English. Jira data can be in any language: issue types (`Epic`/`Epica`), status names
(`Blocked`/`Bloccato`), priorities and summaries are recognised in English and Italian.
