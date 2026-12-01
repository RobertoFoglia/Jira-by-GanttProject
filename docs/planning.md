# Planning in GanttProject

## Where to plan

Always on the **latest version**: `streams/<slug>/<slug>-latest.gan`. It is a link to the newest file in `history/`,
so saving writes into that version.

```bash
jira-by-ganttproject open customer-portal                 # one GanttProject instance for this stream
jira-by-ganttproject open                                 # one instance per stream
jira-by-ganttproject open customer-portal streams/customer-portal/history/customer-portal-v001-2026-11-02.gan
```

- Each file opens in its **own GanttProject instance**, so you can look at several streams at the same time.
- Never open the same file in two instances: they would overwrite each other's saves. `open` and the viewer never
  list a file twice, and the viewer's **Edit in GanttProject** asks before opening a file an instance already has.
- Older versions are history: look at them, never change them.
- After a pull, reopen the file (Project → Open): the link points to the new version.

## What you plan

| In GanttProject | Effect |
|---|---|
| move a bar, change a duration | the new dates and the remaining estimate go to Jira at the next push |
| add a dependency | kept forever; dependencies do not move issues already started or closed |
| change % complete | kept until the next push; the remaining estimate follows it |
| allocate a resource to a task | the person becomes the Jira assignee at the next push |
| move a story under another epic | the push writes its Epic Link |
| add a task without a Jira ID | stays only in the Gantt; the push never creates issues |
| choose a color by hand | kept: only colors of the application's palette are recomputed |
| write in the notes | kept: only the section between `[jira-gantt]` and `[/jira-gantt]` belongs to the application |

## The Jira columns

The `.gan` has these extra task columns. New columns are always added at the end, so the existing ones never change
id.

| Column | Content |
|---|---|
| Jira ID | the issue key (`CP-11`): the link between task and issue |
| Type, Status, Assignee | as on Jira (information only: the assignee that counts is the allocated resource) |
| Story points | as on Jira |
| Jira due date | as on Jira; a different date goes into the report, never into the plan |
| Estimate source | where the duration comes from, e.g. "to estimate" for the provisional 1-day duration |
| Jira estimate (days) | the estimate on Jira, in working days |
| In progress since, Under review since, Released on | dates from the Jira history |
| Segment of | for the parts of a suspended issue: the key of the issue |
| **Test planned on**, **Test days** | **filled by you**: the testing phase, below |

Visible by default: Jira ID, Name, Assignee, Duration, End date, Begin date, Status, Notes, Resources. Change them in
GanttProject or in the viewer: both save the table in the `.gan`.

## The testing phase

Testing has no sub-task on Jira: it is the **in review** phase, on the bar of the issue itself. The bar of an issue in
review spans:

1. **development**, until "Under review since";
2. the **wait for the test**;
3. the **test**: it starts on **Test planned on** (empty = when the issue entered review) and lasts **Test days**
   (default 1).

To plan a test later, fill "Test planned on" and "Test days" in GanttProject: the next pull ends the bar with the test.
Past the end of the test and not approved, the issue is late (red). The push writes the end of the test as due date,
and counts only development and test days in the remaining estimate, never the wait.

The viewer draws development in green, the wait as a dashed line and the test in purple (red or orange when late or
behind).

![A ticket in review in the viewer](images/viewer-under-review.png)

## Suspensions

When an issue spends time in a **suspended** status, its task becomes a summary of segments: "CP-11 part 1",
"part 2"… linked finish-to-start with a lag equal to the pause, so the pause stays empty. An open suspension lasts
until the day of the run, then the remaining work resumes. The note lists "Suspended since …" or
"Suspended … → …".

Segments belong to the application: every pull rewrites them. Allocations go on the segments.

## Notes

The application writes its own section in the note of a task, between `[jira-gantt]` and `[/jira-gantt]`, and
rewrites it at every run:

```text
Customer call on Friday: the scope of refunds may grow.

[jira-gantt]
At risk (computed on 2026-11-16):
- behind schedule: 33% complete, 67% expected by today, ends on 2026-11-19
Flagged (Impediment) since 2026-11-13: Waiting for the sign-off of the security team
[/jira-gantt]
```

Your text outside the section is never touched.

## Resources

At creation and at every pull, everyone assignable in the Jira projects of the stream becomes a resource, named with
the Jira display name, even before having work. Resources are never removed. The assignee of an issue in the Gantt is
the **resource allocated** to its work (the task or its segments, the responsible one first).

## Milestones and your own tasks

Tasks without a Jira ID (milestones, a "Go-live" date, internal work) are yours: kept at every pull, shown in the
viewer, never written to Jira.
