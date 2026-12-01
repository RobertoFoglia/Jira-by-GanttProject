# Troubleshooting

## Connection and token

**"Jira URL not configured: set JIRA_GANTT_JIRA_URL in the .env file"**
Copy `.env.example` to `.env` in the folder where you run the command and set the URL. See
[Configuration](configuration.md).

**"No Jira token in the system keyring: run `jira-by-ganttproject token set`"**
Save the token: `jira-by-ganttproject token set`. The token is saved per Jira URL: after changing the URL, set it
again.

**"Jira rejected the token (expired or revoked?)"**
Create a new Personal Access Token on Jira (Profile → Personal Access Tokens) and run `token set`.

**"Jira unreachable"**
Check the network and the VPN, and that the URL opens in the browser.

**Linux: `token set` fails with a keyring error**
There is no Secret Service. Install and unlock one (GNOME Keyring or KWallet); on a server, a keyring backend such as
`gnome-keyring` with a D-Bus session.

## Pull

**The pull stops: "the latest .gan has planning changes not written to Jira"**
You changed dates, durations, % complete or resources in GanttProject and did not push them. Either push first
(`push`, then `push --apply`), or pull keeping them: `pull --merge`. See [Pull](pull.md#when-a-pull-stops).

**The pull stops on an incomplete read**
Jira returned only part of the issues. Nothing was written: run the pull again.

**An issue disappeared from the Gantt**
It left the perimeter: moved under an issue outside the stream, excluded, removed with `stream remove`, or deleted on
Jira. The report of the version lists it with the reason, and the previous versions still have it.

**My dates were not updated by the pull**
That is by design: the dates of issues still to do are your planning. Only issues started, closed or released follow
the Jira history.

**GanttProject still shows the old plan after a pull**
The link now points to the new version: reopen the file in GanttProject (Project → Open).

## GanttProject

**"GanttProject not found: set JIRA_GANTT_GANTTPROJECT_APP in .env"**
GanttProject is not in its default place: set its path in `.env`. See
[Configuration](configuration.md#where-ganttproject-is-looked-for).

**Opening a `.gan` by double-click fails ("Unknown view with ID=0")**
GanttProject was still starting. Start GanttProject first, then Project → Open; or use `jira-by-ganttproject open`.

**Two windows saved over each other**
Two GanttProject instances were open on the same file. Keep one instance per file: `open` and the viewer never open
a file twice, and Edit in GanttProject asks first when an instance already has it.

## Windows

**"symbolic links are not available here (on Windows: turn on Developer Mode)"**
The version was written, but `<slug>-latest.gan` could not be updated. Turn on Developer Mode (Settings → System → For
developers), or open the latest version in `history/`; `open` and `view` find it by themselves.

## Push

**A field fails for one issue ("not on the screen")**
The field (Due date, Target start/end, Start Date, Time tracking, Assignee, Epic Link) is not on the edit screen of
that issue type on your Jira. The other fields and issues are written; the push log says which failed.

**An issue is skipped: "to estimate"**
It still has the provisional 1-day duration and no estimate on Jira: estimates are never invented. Estimate it on
Jira or plan its duration in the Gantt.

**A resource is skipped**
Its name does not match exactly one user assignable to the issue. Use the Jira display name.

**"the file changed after the preview" (viewer)**
The file was saved after the preview: make the preview again.

## Viewer

**"port 8765 not available"**
Only with `--port`: choose another port, or leave `--port` out and the viewer takes the first free one.

**The browser opened an existing viewer instead of a new one**
A viewer already shows the same folder or files: use it, or stop it with Ctrl+C in its terminal.

**The tab did not refresh**
The viewer refreshes when the file is saved. Check that GanttProject saved the latest version
(`<slug>-latest.gan`), not a copy elsewhere.

**PULL or PUSH answer with an error on the demo**
The demo streams are made up: there is no Jira behind them. Everything else works.

## Getting help

Run any command with `--help`. Look at the report of the version (`<slug>-latest.diff.md`): it explains what the
pull did and why.
