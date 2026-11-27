# jira-gantt

Follows **project streams**: sets of Jira epics or tickets the team carries on over time. Each stream is represented by
a GanttProject 3.4 `.gan` file, which evolves through successive versions (`v001`, `v002`, …).

## Installation

You need macOS, [uv](https://docs.astral.sh/uv/) (`brew install uv`), a reachable Jira Data Center (VPN, if needed) and
a Jira Personal Access Token.

```bash
uv sync
cp .env.example .env                # then set JIRA_GANTT_JIRA_URL to the URL of your Jira
uv run jira-gantt token set         # paste the token: it stays in the Keychain, never in a file
uv run jira-gantt token check
```

## Creating a stream

```bash
# from a list of tickets: each ticket with everything below it (epic → stories and tasks → sub-tasks)
uv run jira-gantt stream create "Digital signature" --ticket PROJ-1,PROJ-40

# from a JQL: the results, their sub-tasks and the ancestors
uv run jira-gantt stream create "Digital signature" --jql 'project = PROJ AND labels = signature' --start-date 2026-11-02

# in another folder: then pass the same --streams-dir to every command of that stream (pull, push, view, status…)
uv run jira-gantt stream create "Digital signature" --ticket PROJ-1 --streams-dir ~/projects/streams
uv run jira-gantt pull digital-signature --streams-dir ~/projects/streams
```

The result is in `streams/<slug>/` (or `<streams-dir>/<slug>/`; `JIRA_GANTT_STREAMS_DIR` in `.env` changes the
default):

| File | Content |
|---|---|
| `stream.toml` | name, description, Jira perimeter, start date |
| `<slug>-v001-YYYY-MM-DD.gan` | the first version of the Gantt, to open with GanttProject (Project → Open) |
| `<slug>-v001-YYYY-MM-DD.export.json` | the Jira snapshot used for that version |
| `<slug>-v001-YYYY-MM-DD.diff.md` | the report: color legend, blocked, late and at-risk issues, issues to estimate, external dependencies, warnings |

## Following a stream

```bash
uv run jira-gantt pull digital-signature          # new version with the Jira updates ("Before pull" baseline)
uv run jira-gantt push digital-signature          # preview of the planning to write to Jira
uv run jira-gantt push digital-signature --apply  # write it, after confirmation
uv run jira-gantt status digital-signature        # progress report for project managers
uv run jira-gantt versions digital-signature      # versions, baselines, pushes
uv run jira-gantt rollback digital-signature v003 # a new version identical to v003
uv run jira-gantt stream add digital-signature -t PROJ-50 --jql "labels = signature"   # change the perimeter
```

## Several Gantts at the same time

```bash
uv run jira-gantt open                            # every stream, each in its own GanttProject instance (macOS)
uv run jira-gantt open digital-signature streams/digital-signature/history/digital-signature-v002-2026-10-29.gan
uv run jira-gantt view                            # every stream in the browser, one tab each (http://127.0.0.1:8765)
                                                  # plus "All streams": every tab together, with all the resources
uv run jira-gantt view ~/plans                    # every .gan of a folder, one tab each: no pull or push
# A second `view` starts on the next free port, next to the one running (or opens it, if it shows the same files)
# Ctrl+C in the same terminal stops the viewer; `pkill -f "jira-gantt view"` stops one left running elsewhere
```

`view` is read-only: the tabs refresh as soon as a file is saved in GanttProject, several baselines can be shown at
once under the bars, the PULL button of a tab runs the pull of that stream and PUSH its push (a preview first, then
the writing after your confirmation); both show the output of the command. **To do** (or I) hides the closed
issues, **Under review** (or U) shows only the tickets in review, **Critical** (or C) only the critical path, and a red
flag ⚑ marks the tickets flagged on Jira. Orange bars are behind schedule (ending soon with too little % complete),
purple bars are in review: development in green, the wait for the test dashed, the test in purple. To plan a test
later, fill "Test planned on" (and "Test days") in GanttProject: the next pull ends the bar with the test. The status
bar shows the SPI and forecast end of the stream; `jira-gantt status` adds SPI per epic, chronic slips and the
critical path. Click a column header to sort
(Shift+click for more columns), type in the field under a header to filter (`>5`, `2..5`, `2026-10`, `=x`, `!x`),
collapse or expand the whole tree with ⊟ and ⊞ (or `<` and `>`; Alt+click on a caret for one branch), switch to **Resources** for the load of each person, and use **Edit in GanttProject** to plan on the latest version.
Drag a header to move a column (or Alt+←/→), drag its border to resize it, show or hide columns from the Columns menu:
on the latest version the table is saved in the `.gan`, so GanttProject shows the same columns (reopen the file
there if it is open).

Plan in GanttProject on the latest version: `streams/<slug>/<slug>-latest.gan` (open it with Project → Open). The `.gan` is the source of truth: a pull
never overrides the planning of to-do issues, and a pull stops if planning changes were not pushed yet (`--merge` to
keep them). The tree follows Jira: an issue moved to another epic on Jira moves in the Gantt with its dates and notes,
issues gone from the stream leave the new version; a story you move to another epic in GanttProject stays there and
`push` writes its Epic Link.

Jira data (issue types, statuses, summaries) can be in any language; the application itself is in English.

## Development

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run mypy src
```

The viewer page tests drive the Google Chrome installed on the machine through Playwright (no browser download);
without Chrome they are skipped.

The project rules are in `CLAUDE.md`; Jira access is described in `docs/jira-access.md`.
