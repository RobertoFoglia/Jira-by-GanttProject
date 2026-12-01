# Streams

## Creating a stream

```bash
jira-by-ganttproject stream create NAME [--ticket KEYS] [--jql QUERY] [--slug SLUG] [--description TEXT]
                                        [--start-date YYYY-MM-DD] [--streams-dir PATH]
```

At least one ticket or one JQL query is needed.

```bash
# from epics: each with its stories and tasks, and their sub-tasks
jira-by-ganttproject stream create "Customer portal" --ticket CP-1,CP-10,CP-20

# from a JQL query: the results and their sub-tasks, plus their ancestors as containers
jira-by-ganttproject stream create "Payments" --jql 'project = CP AND labels = payments'

# both, several of each, with a description and the day the work to do starts
jira-by-ganttproject stream create "Customer portal" -t CP-1 -t CP-10 --jql 'labels = portal' \
    --description "The new self-service portal" --start-date 2026-11-18

# a slug of your choice (by default it comes from the name: "Customer portal" → customer-portal)
jira-by-ganttproject stream create "Customer portal (phase 2)" -t CP-30 --slug portal-phase-2
```

What happens:

1. The perimeter is read from Jira. A ticket that does not exist stops the creation: nothing is written.
2. Everyone assignable in the Jira projects of the stream becomes a GanttProject resource (display name only, never
   e-mails).
3. `v001` is written: the tree, the Jira columns, the dates (see below), colors and notes, and the baselines
   `Stream created` and `Week YYYY-Www`.
4. The terminal lists the issues to check and at risk; the report is `<slug>-latest.diff.md`.

### Dates of the first version

| Issue | Start | Duration |
|---|---|---|
| closed (ready, released) | first transition to an in-progress or in-review status | until the first transition to a ready status (Approved), else released, else the resolution date |
| in progress or in review | first transition to an in-progress or in-review status | until today plus the remaining estimate |
| to do | the start date of the stream, or after the issues that block it ("blocks" links become finish-to-start dependencies) | the estimate (8 hours = 1 working day); without an estimate 1 day, marked "to estimate" |

Estimates are never invented: an issue without one keeps the provisional day, and "Estimate source" says so.

## Looking at a stream

```bash
jira-by-ganttproject stream show customer-portal
```

```text
Customer portal (customer-portal)
  The new self-service portal
  tickets: CP-1, CP-10, CP-20
  excluded: -
  file: streams/customer-portal/stream.toml
  2026-11-20 10:12 added ticket CP-30
```

## Changing the perimeter

The changes are recorded in `stream.toml` (with their history) and reach the Gantt at the next `pull`.

```bash
jira-by-ganttproject stream add customer-portal --ticket CP-30 --jql 'labels = portal-security'
jira-by-ganttproject stream remove customer-portal --ticket CP-20     # its issues leave the Gantt at the next pull
jira-by-ganttproject stream exclude customer-portal CP-13 CP-24       # left out even if a ticket or a JQL finds them
jira-by-ganttproject stream include customer-portal CP-13             # brought back
```

The perimeter is the **union** of the tickets (each with everything below it) and of the JQL results (with their
sub-tasks), plus their ancestors as containers, **minus the excluded issues** with their sub-tasks. Excluding an epic
leaves its stories in the stream, without the epic.

## The workflow of the stream

Each stream maps the names of the Jira statuses to **phases**, in the `[workflow]` section of `stream.toml`. The
phases decide colors, dates, % complete and what the push writes.

| Phase | Meaning | Default statuses (English and Italian) |
|---|---|---|
| `to_do` | not started | Open, To Do, Backlog, Selected for Development, Reopened, Aperto, Da iniziare… |
| `in_progress` | being developed | In Progress, In corso, Analysis, Working… |
| `in_review` | test and validation | Under Review, In Review, In Testing, Ready To Test, UAT, Da Testare |
| `ready` | done, approved | Approved, Done, Tested, Completed, Closed, Fatto, Chiuso |
| `released` | in production | Released |
| `suspended` | paused | Suspended, StandBy, Sospeso, In Sospeso… |
| `discarded` | will not be done | Cancelled, Rejected |

```toml
[workflow]
in_review = ["Under Review", "In Review", "Code Review", "QA"]
ready = ["Approved", "Done", "Accepted"]
```

Edit it by hand for your Jira. A status missing from the map falls back to its Jira category (to do, in progress,
done), and the report lists the missing or contradicting statuses. The Jira category alone is not trusted, because
real workflows put "Approved" and "Released" both under *done*.

## Streams in another folder

Streams live in `./streams` by default. Another folder, for one command:

```bash
jira-by-ganttproject stream create "Customer portal" -t CP-1 --streams-dir ~/projects/streams
jira-by-ganttproject pull customer-portal --streams-dir ~/projects/streams
```

Every command of that stream needs the same `--streams-dir`; or set `JIRA_GANTT_STREAMS_DIR` in `.env` to change the
default (see [Configuration](configuration.md)).

## Versions and rollback

```bash
jira-by-ganttproject versions customer-portal
```

```text
v001 2026-11-02  create           tasks: 15   pushed: never
     baselines: Stream created, Week 2026-W45
v002 2026-11-16  pull             tasks: 15   pushed: 2026-11-18 10:02
     baselines: Stream created, Week 2026-W45, Before pull 2026-11-16 09:00, Week 2026-W47
```

```bash
jira-by-ganttproject rollback customer-portal v001    # adds v003, identical to v001
```

A rollback never deletes anything: it adds a new version with the content of an older one.
