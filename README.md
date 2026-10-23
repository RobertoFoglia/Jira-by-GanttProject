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
```

The result is in `streams/<slug>/`:

| File | Content |
|---|---|
| `stream.toml` | name, description, Jira perimeter, start date |
| `<slug>-v001-YYYY-MM-DD.gan` | the first version of the Gantt, to open with GanttProject (Project → Open) |
| `<slug>-v001-YYYY-MM-DD.export.json` | the Jira snapshot used for that version |
| `<slug>-v001-YYYY-MM-DD.diff.md` | the report: color legend, blocked, late and at-risk issues, issues to estimate, external dependencies, warnings |

Jira data (issue types, statuses, summaries) can be in any language; the application itself is in English.

## Development

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run mypy src
```

The project rules are in `CLAUDE.md`; Jira access is described in `docs/jira-access.md`.
