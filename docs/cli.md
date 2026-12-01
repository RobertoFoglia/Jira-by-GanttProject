# Command reference

```bash
uv run jira-by-ganttproject COMMAND [OPTIONS] [ARGUMENTS]     # or: uv run jira-gantt …, uv run python -m jira_gantt …
uv run jira-by-ganttproject --help                            # every command
uv run jira-by-ganttproject COMMAND --help                    # one command
uv run jira-by-ganttproject --version
```

Every stream command accepts `--streams-dir PATH`: the folder of the streams for that run, instead of
`JIRA_GANTT_STREAMS_DIR` or `./streams` (see [Configuration](configuration.md)).

## token

| Command | Does |
|---|---|
| `token set` | asks for the Jira token (hidden input), checks it on Jira and saves it in the system keyring |
| `token check` | tries the saved token on Jira and shows your Jira name, never the token |
| `token delete` | removes the token from the system keyring |

## stream

### `stream create NAME`

Creates a stream and its first version `v001`. See [Streams](streams.md).

| Option | Meaning |
|---|---|
| `--ticket`, `-t KEYS` | Jira tickets, repeatable or comma-separated; each with everything below it |
| `--jql QUERY` | a JQL query in the perimeter, repeatable |
| `--slug SLUG` | the identifier; derived from the name by default |
| `--description TEXT` | the description |
| `--start-date YYYY-MM-DD` | when the work to do starts; today by default |

```bash
jira-by-ganttproject stream create "Customer portal" -t CP-1,CP-10 --jql 'labels = portal' --start-date 2026-11-18
```

### `stream show SLUG`

The definition: name, description, tickets, JQL queries, exclusions, and the history of the perimeter.

### `stream add SLUG` / `stream remove SLUG`

Add or remove tickets (`--ticket`, `-t`) and JQL queries (`--jql`). The issues enter or leave the Gantt at the next
pull.

```bash
jira-by-ganttproject stream add customer-portal -t CP-30 --jql 'labels = portal-security'
jira-by-ganttproject stream remove customer-portal -t CP-20
```

### `stream exclude SLUG KEYS…` / `stream include SLUG KEYS…`

Leave issues out of the stream (with their sub-tasks), even if a ticket or a JQL finds them; or bring them back.

```bash
jira-by-ganttproject stream exclude customer-portal CP-13 CP-24
jira-by-ganttproject stream include customer-portal CP-13
```

## pull SLUG

Adds a new version with the updates from Jira. See [Pull](pull.md).

| Option | Meaning |
|---|---|
| `--merge` | keep the planning changes not yet pushed to Jira and pull anyway |

## push SLUG

Writes the planning of the latest version to Jira: the preview first. See [Push](push.md).

| Option | Meaning |
|---|---|
| `--apply` | write, after the preview and a confirmation |
| `--yes` | with `--apply`: no confirmation, unless there are points of attention (blocked, late, at risk, moves) |

## status SLUG

Writes the progress report of the latest version. See [Baselines and progress](progress.md).

| Option | Meaning |
|---|---|
| `--baseline NAME` | the baseline to compare with; by default the latest weekly one before this week |

## versions SLUG

Lists the versions: date, origin (create, pull, rollback), tasks, baselines and pushes to Jira.

## rollback SLUG VERSION

Adds a new version identical to an older one (`v003`). Nothing is deleted.

## open [TARGETS…]

Opens each Gantt in its own GanttProject instance. Targets are stream slugs or `.gan` files; every stream by default.
See [Planning in GanttProject](planning.md).

```bash
jira-by-ganttproject open
jira-by-ganttproject open customer-portal streams/customer-portal/history/customer-portal-v001-2026-11-02.gan
```

## view [TARGETS…]

The browser viewer. Targets are stream slugs, `.gan` files, or **one folder** (its `.gan` files, without pull or
push); every stream by default. See [The viewer](viewer.md).

| Option | Meaning |
|---|---|
| `--port N` | the local port (127.0.0.1 only); by default the first free one from 8765 |
| `--browser` / `--no-browser` | open the page in the browser (default) or not |

```bash
jira-by-ganttproject view
jira-by-ganttproject view ~/plans/new-product
jira-by-ganttproject view --streams-dir docs/demo/streams
```

## Exit codes

`0` when the command did its work, `1` on an error (with a message, never a traceback) or when you answer no to a
confirmation.
