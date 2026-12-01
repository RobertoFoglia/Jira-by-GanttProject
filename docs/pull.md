# Pull

```bash
jira-by-ganttproject pull SLUG [--merge] [--streams-dir PATH]
```

A pull reads the perimeter of the stream from Jira and adds a **new version** built on the latest one. The latest
version is copied whole: your dates, durations, dependencies, own tasks, notes, colors, resources, views and
baselines all stay.

## What comes from Jira

| Change on Jira | In the new version |
|---|---|
| a new issue in the perimeter | a new task under its story or epic, planned like at creation (see [Streams](streams.md)) |
| summary, status, type, assignee, story points, Jira due date | updated in the task and its columns |
| an issue started, closed or released | its dates follow the history: start at the first transition to in progress or in review, end at the first transition to ready |
| an issue in progress | from its start until today plus the remaining estimate |
| an issue moved to another epic or story | the **same task** moves under its new parent, with its id (so its baselines), dates, notes, dependencies, allocations and the tasks below it |
| an issue gone from the perimeter | deleted from the new version, with everything below it; the report says why |
| a flag added or removed | the ⚑ appears or disappears; the note says since when and the flag comment |
| a suspension (suspended status) | the task splits into segments, with the pause empty (see [Planning](planning.md#suspensions)) |
| a closed issue | % complete = 100 |
| new people assignable in the projects | new GanttProject resources (never removed) |

## What a pull never changes

- **The dates of issues still to do**: they are your planning.
- Dependencies, your own tasks (without a Jira ID), colors you chose by hand, your text in the notes.
- % complete you changed in the Gantt and did not push yet.

When Jira disagrees with the plan (a new estimate, a due date), the new version keeps the plan and the report lists
the difference under **Jira values not applied**.

## The tree follows Jira

At every pull each issue goes under its Jira parent: sub-task → story, story or task → epic, otherwise the "No epic"
group. The order of the children is the one of the `.gan`; a moved issue goes last under its new parent.

If **you** moved an issue in GanttProject (its parent differs from the one recorded by the application), the Gantt
wins, even if the issue also moved on Jira. The report lists it as "Moved by hand in the Gantt, kept", and the next
push writes its Epic Link.

## When a pull stops

**Changes not yet pushed.** Before pulling, the latest `.gan` is compared with what Jira knows of the plan (the last
push, else what the application wrote). If start, duration, % complete or the allocated resource changed by hand and
were never pushed, the pull stops and lists them:

```text
Error: the latest .gan has planning changes not written to Jira: CP-12: duration 5 → 7. Run
`jira-by-ganttproject push` first, or `jira-by-ganttproject pull --merge` to keep them in the new version
```

- `push` first, then `pull`: Jira gets your plan, then the pull runs.
- `pull --merge`: the new version keeps your changes and the report lists them as "kept, not yet pushed".

**Incomplete read.** Every issue of the previous version must come back from Jira or have a reason to be gone (moved,
out of the perimeter, deleted). If one is missing while its parent's children were read, Jira answered only in part:
the pull stops without writing anything. Run it again.

## Baselines added by a pull

- **`Before pull YYYY-MM-DD HH:MM`**, with the dates of the previous version, at every pull that moves some date.
  Select it in GanttProject to see what moved.
- **`Week YYYY-Www`** at the first pull of each ISO week, when the dates differ from the latest weekly baseline: the
  reference for the weeks after.
- A pull that moves no date adds no baseline; the report says so.

## The terminal and the report

The terminal shows a summary, then what needs you, at most 15 issues per section:

```text
Stream Customer portal: v002 built on v001.
  new: 0, dates moved: 3, status changes: 2, renamed: 0, moved in the tree: 0, removed: 0, Jira values not applied: 0
  baseline: Before pull 2026-11-16 09:00

To check: blocked or late (1)
  late  CP-3 — Two-factor authentication
Flagged (1)
  CP-4 — Session timeout policy: Flagged (Impediment) since 2026-11-13: Waiting for the sign-off of the security team
At risk (3)
  CP-4 — Session timeout policy: behind schedule: 14% complete, 44% expected by today, ends on 2026-11-20
  ...
Check the report: streams/customer-portal/customer-portal-latest.diff.md
```

The report `<slug>-latest.diff.md` (and `history/<version>.diff.md`) has every detail: new issues, dates moved,
status changes, assignees, renames, flags added and removed, moves in the tree, removals with their reason, Jira
values not applied, the color legend and warnings.

After a pull, **reopen the file in GanttProject** (Project → Open) if it was open: the link now points to the new
version.

## Pulling from the viewer

The **PULL** button of a tab runs the same pull and shows the same output in the page; on the All streams tab it
pulls every stream one after the other. See [The viewer](viewer.md#pull-and-push-from-the-page).
