# Configuration

## The `.env` file

Settings come from environment variables `JIRA_GANTT_*` or from the `.env` file in the folder where you run the
command. Copy the template:

```bash
cp .env.example .env        # Windows: copy .env.example .env
```

| Variable | Default | Meaning |
|---|---|---|
| `JIRA_GANTT_JIRA_URL` | (required for Jira commands) | the URL of your Jira Data Center, e.g. `https://jira.example.com` |
| `JIRA_GANTT_STREAMS_DIR` | `streams` | the folder of the streams, relative to where you run the command, or absolute |
| `JIRA_GANTT_HOURS_PER_DAY` | `8` | hours in a working day, to turn estimates into durations and back |
| `JIRA_GANTT_JIRA_TIMEOUT_S` | `20` | seconds before a Jira call gives up |
| `JIRA_GANTT_JIRA_PAGE_SIZE` | `50` | issues per page of a Jira search |
| `JIRA_GANTT_GANTTPROJECT_APP` | found automatically | where GanttProject is, when it is not in the default place |

```ini
JIRA_GANTT_JIRA_URL=https://jira.example.com
JIRA_GANTT_STREAMS_DIR=/Users/me/projects/streams
# JIRA_GANTT_GANTTPROJECT_APP=/Applications/GanttProject.app                       (macOS)
# JIRA_GANTT_GANTTPROJECT_APP=/opt/ganttproject/ganttproject                       (Linux)
# JIRA_GANTT_GANTTPROJECT_APP=C:\Program Files\GanttProject-3.3\ganttproject.exe   (Windows)
```

The viewer and the demo need no `.env`: only commands that read or write Jira do, and they say so when it is missing.

## The Jira token

The token is **never** in `.env`, in files, in logs or on the command line. It lives in the system keyring:

| System | Keyring |
|---|---|
| macOS | Keychain |
| Windows | Credential Manager |
| Linux | Secret Service (GNOME Keyring, KWallet) |

```bash
jira-by-ganttproject token set       # asks for it (hidden), checks it on Jira, saves it
jira-by-ganttproject token check     # tries it: answers with your Jira name, never the token
jira-by-ganttproject token delete    # removes it
```

It is saved per Jira URL: changing `JIRA_GANTT_JIRA_URL` needs a `token set` for the new Jira.

## Where GanttProject is looked for

| System | Places, in order |
|---|---|
| macOS | `/Applications/GanttProject.app` |
| Linux | `ganttproject` on the PATH, `/opt/ganttproject/ganttproject`, `/usr/share/ganttproject/ganttproject` |
| Windows | `ganttproject.exe` (or `.bat`) in `%ProgramFiles%\GanttProject*\`, then `%ProgramFiles(x86)%\GanttProject*\`, the latest version first |

## Several streams folders

- `--streams-dir PATH` on any stream command uses that folder for that run: `stream …`, `pull`, `push`, `status`,
  `versions`, `rollback`, `open`, `view`.
- `JIRA_GANTT_STREAMS_DIR` changes the default.

A stream created in a folder is found only in that folder: pass the same `--streams-dir` to every command of it.

## The stream definition: `stream.toml`

The only file of `streams/` you may edit by hand (the `stream add/remove/exclude/include` commands edit it too):

```toml
name = "Customer portal"
description = "The new self-service portal"
start_date = 2026-11-18
created_at = 2026-11-02 09:30:00+01:00

[perimeter]
tickets = ["CP-1", "CP-10", "CP-20"]
jqls = ["labels = portal-security"]
exclude = ["CP-13"]

[workflow]
to_do = ["Open", "To Do", "Backlog"]
in_progress = ["In Progress", "Working"]
in_review = ["Under Review", "In Testing"]
ready = ["Approved", "Done"]
released = ["Released"]
suspended = ["Suspended", "StandBy"]
discarded = ["Cancelled", "Rejected"]
```

The `[workflow]` section maps the status names of your Jira to phases: see [Streams](streams.md#the-workflow-of-the-stream).
Streams created before the translation to English, with Italian keys (`nome`, `perimetro`, …), are still read.

## The calendar

Working days are Monday to Friday, without the Italian national holidays, which are also written into the `.gan` so
GanttProject skips them.
