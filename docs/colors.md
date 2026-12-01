# Colors and signs

The viewer opens this legend with the **Legend** button of the status bar, or **L**.

![The legend in the viewer](images/viewer-legend.png)

## Status: bars and rows

Every bar has the color of the **status** of its issue, from the workflow of the stream. The rows of the table
always show it too, as a light tint and an accent at their start, so the status is visible at a glance.

| Color | Code | Status |
|---|---|---|
| 🟩 Green | `#43A047` | closed: ready or released (Approved, Done, Released…) |
| 🟪 Purple | `#8E24AA` | in review: test and validation |
| 🟦 Blue | `#1E88E5` | in progress |
| ⬜ Grey | `#9E9E9E` | to do, or suspended |
| Light grey | `#CFD8DC` | a group without an issue, a discarded issue, or one no longer in Jira |

## Alerts: bars and Jira ID only

Red and orange need action. They show **only on the bar and on the Jira ID cell**, tinted more strongly; the rest of
the row keeps the status color, so the status never disappears.

| Color | Code | Meaning |
|---|---|---|
| 🟥 Red | `#E53935` | **blocked**: a blocked status (Blocked, Bloccato, Impedito), or in progress with an open "is blocked by" in the stream; or **late**: its last day is after the Jira due date, or already past |
| 🟧 Orange | `#FB8C00` | **behind schedule**: started, not in review, ends within 5 working days, and its % complete is more than 15 points below the share of its days already gone |

The first matching rule wins: green (closed, always wins) → red → orange → purple → blue → grey.

For a to-do issue, an "is blocked by" link is just a dependency: it is already in the dates, so it is not red.

## Signs

| Sign | Meaning |
|---|---|
| ⚑ before the name | **flagged on Jira** (an impediment): the flag comment is in its tooltip. The issue keeps its status color: a flag does not mean the work stopped |
| green bar, dashed line, purple end | **in review**: development, the wait for the test, the test (red or orange if late or behind) |
| outlined bar, thicker links | **critical path**: an open task without float |
| dark bar with pointed ends | **summary**: an epic, a story with sub-tasks or a group |
| diamond | a **milestone** |
| strip inside the bar | **% complete**; the bar also shows the Jira ID and the % |
| dashed red vertical line | **today** |
| dimmed row | an ancestor kept as context of the rows a filter shows |

## Baselines

| Line under the bar | Meaning |
|---|---|
| red | the task now ends **later** than in the baseline |
| green | it now ends **earlier** |
| grey | same end |

## Resources

The load of a person per working day, over every task (on All streams, over every stream):

| Color | Load |
|---|---|
| light green | under 100% |
| green | 100% |
| red | overloaded |

## Colors in GanttProject

The same colors are written into the `.gan`, so GanttProject shows them too. At every pull a bar is recolored only if
it still has a color of the palette: **a color you chose by hand wins**.

## Files outside the streams

For a `.gan` that is not a version of a stream (a folder or a path opened in the viewer), the application never wrote
its colors, which may mean something else. The viewer recolors each task, without changing the file:

1. a **Status** column with a status the default workflow knows gives the phase color, with the alerts from the dates:
   closed wins, then a blocked status (red), then red past the last day, then orange behind schedule while in
   progress;
2. otherwise **dates and % complete** alone: green at 100%, red past the last day, grey before the start, orange behind
   schedule, blue otherwise.

100% (or a closed status) counts as closed for the **To do** filter.
