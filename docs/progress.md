# Baselines and progress

## Baselines

A baseline freezes the dates of every task at a moment. Under each bar a thin line shows where the task ended in
that baseline: **red** if the task now ends later, **green** if earlier, **grey** if the same. Only the end date is
compared.

| Baseline | Added by | Content |
|---|---|---|
| `Stream created` | `stream create` | the dates of the first version: the starting reference of the stream |
| `Week 2026-W45` | `stream create`, then the first pull of each ISO week whose dates differ from the latest weekly one | the dates of that week: the reference for the weeks after |
| `Before pull 2026-11-16 09:00` | every pull that moves some date | the dates of the previous version: what this pull moved |

A pull that moves no date adds no baseline.

**In GanttProject** one baseline is shown at a time: View → Baselines, then pick it.
**In the viewer** you can show several at once (the Baselines menu), and on All streams up to four per stream.

### Deleting a baseline

In GanttProject, or with the **×** next to its name in the viewer's Baselines menu: the baseline leaves the latest
version, after a confirmation. Older versions keep it. `Stream created` is never deleted.

## The progress report

```bash
jira-by-ganttproject status customer-portal
jira-by-ganttproject status customer-portal --baseline "Week 2026-W45"
```

It writes `history/status-YYYY-MM-DD.md` (a second one on the same day gets `-2`), copied to
`<slug>-latest.status.md`, and prints a summary. It is computed from the latest `.gan` only: no Jira call. The header
says when Jira was read for that version.

| Section | Content |
|---|---|
| Schedule index (SPI) | per epic and for the stream, with the forecast end |
| Ready this week | issues that reached a ready status this ISO week |
| Slipped since the baseline | issues that now end later, with the working days lost |
| Ahead of the baseline | issues that now end earlier |
| Blocked or late | red issues |
| Flagged | open issues with a flag, with the flag comment |
| Suspended | issues in a suspended status |
| At risk | issues with risk reasons (below) |
| Ending in the next two weeks | what is about to finish |
| Chronic slips | open issues later in each of the last two or more weekly baselines |
| Critical path | the open tasks without float |

The baseline compared is the latest weekly one before this week, otherwise `Stream created`; `--baseline` picks
another.

## Risk metrics

All computed from the `.gan` (closed = 100% complete); nothing is written to the file.

### Schedule index (SPI) and forecast end

**SPI = earned % / planned %** against the baseline, weighted by the baseline duration of each task:

- 1.00: on plan; below 1: behind; above 1: ahead.
- **Forecast end** = baseline start + baseline span / SPI, never before the end planned for the open tasks.

The viewer shows SPI and forecast end of the stream in the status bar, and of each epic in the tooltip of its name.

```text
SPI 0.77 · forecast end 2026-12-16 (against "Week 2026-W45")
```

### Critical path

The open tasks **without float**: a delay on any of them moves the end of the stream. Computed with a backward pass
from the end of the stream over every dependency type (finish-to-start, start-to-start, finish-to-finish,
start-to-finish) with their lag. A summary is critical when a task below it is.

In the viewer critical bars are outlined and their links thicker; **Critical** (C) shows only them.

![The critical path](images/viewer-critical.png)

### Chronic slips

Open issues that ended later in each of the last two or more weekly baselines, with the working days lost: the
tasks that keep slipping, week after week.

### At risk

The reasons go into the note of the task, after "At risk (computed on YYYY-MM-DD):", and into the reports:

| Reason | When |
|---|---|
| to estimate | no estimate on Jira: the 1-day duration is provisional |
| Jira due date within 5 working days | the due date on Jira is close |
| behind schedule | started, not in review, ends within 5 working days, and its % complete is more than 15 points below the share of its working days already gone |
| in test for N working days | in test for more than 5 working days, counted from the test start (a test planned later is a decision, not a risk) |

Only *behind schedule* has a color (orange); see [Colors and signs](colors.md).
