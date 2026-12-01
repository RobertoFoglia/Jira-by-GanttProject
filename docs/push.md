# Push

```bash
jira-by-ganttproject push SLUG                  # preview: nothing is written
jira-by-ganttproject push SLUG --apply          # writes, after your confirmation
jira-by-ganttproject push SLUG --apply --yes    # no question, unless there are points of attention
```

The push writes the planning of the **latest version** to Jira. It always has **two steps**: the preview, then the
writing, which asks for confirmation.

## What is written

For every task with a Jira ID whose issue is not ready, released or discarded:

| From the Gantt | To Jira |
|---|---|
| start | **Target start** and **Start Date** |
| end (the last working day: in GanttProject the end is exclusive) | **Due date** and **Target end** |
| working days (sum of the segments) × (100 − % complete) / 100 × 8 h, for issues without child issues | **remaining estimate** |
| working days × 8 h, only if empty on Jira | **original estimate** (it stays the initial reference) |
| the resource allocated to the work, when different | **assignee**, among the users assignable to the issue |
| the epic of a story or task you moved by hand | **Epic Link** (removed if you moved it outside every epic) |

Rules:

- **Only values different from those on Jira are written.**
- Stories with sub-tasks get dates only: Jira sums the sub-task estimates.
- Issues still "to estimate" with the provisional duration are skipped: estimates are never invented.
- An unknown or ambiguous resource name is skipped; a task without resources never unassigns.
- A sub-task moved by hand is listed "to move by hand on Jira": Jira Data Center cannot change the parent of a
  sub-task through its API.
- Estimates are written in hours, so they do not depend on how many hours a day is worth in your Jira.
- **The `.gan` wins**, even if the issue changed on Jira after the last pull: the preview marks the values it
  overwrites.

Nothing else is ever written: no new issues, summaries, statuses, links, comments, transitions or attachments.

## The preview

```text
Push of v002 to Jira

  Issue   Field              On Jira   From the Gantt   Note
  CP-1    Due date           –         2026-11-20
  CP-1    Target start       –         2026-10-26
  CP-3    Remaining estimate 8h        19h
  CP-3    Original estimate  –         96h
  CP-11   Due date           2026-11-20 2026-11-25      changed on Jira after the last pull
  ...

To check: blocked or late (1)
  late  CP-3 — Two-factor authentication
...
Preview only: nothing written. Run again with --apply to write to Jira.
```

## Points of attention

Blocked or late issues, issues at risk and moves in the tree are **points of attention**. When there are some, the
confirmation is **always asked**, even with `--yes`:

```text
5 points of attention listed above. Push anyway? Write 13 issues to Jira? [y/N]:
```

Flagged issues are listed but are not points of attention.

## The log

Every push that writes leaves:

- `history/push-YYYY-MM-DD-vNNN.md`: issue, field, value on Jira before, value written, outcome; copied to
  `<slug>-latest.push.md` and shown in the terminal;
- `history/push-YYYY-MM-DD-vNNN.json`: the planning written, so the next pull knows Jira has it.

## Pushing from the viewer

The **PUSH** button shows the same preview in the page; **Write N issues to Jira…** writes that same preview after a
confirmation in the page. It is refused if the file changed after the preview or the preview is older than 15
minutes: make it again.

![The push preview in the viewer](images/viewer-push-preview.png)

## The fields on your Jira

The push needs the fields Due date, Target start and Target end (Advanced Roadmaps), Start Date, Time tracking,
Assignee and Epic Link on the edit screen of the issues. A field missing from the screen fails for that issue only;
the log says which. See [Jira access](jira-access.md).
