# Jira access

The project calls Jira **Data Center** itself: REST API v2, Personal Access Token in the `Authorization: Bearer`
header. The URL is set in `JIRA_GANTT_JIRA_URL` (`.env` file, ignored by git; template in `.env.example`). Two rules
apply.

Data read from Jira can be in any language (issue types, status and field names, priorities, summaries): the client
relies on stable identifiers (status category, field schema, sub-task flag) and accepts the known names in every
language where a name is unavoidable.

## Rule 1: Jira is read for the `.gan` and written only by the push, and only planning fields

- **Read**: to generate the `.gan` (`stream create`, `pull`).
- **Write**: only with `jira-by-ganttproject push --apply` (or the PUSH button of the viewer, after its preview and a
  confirmation), which writes back to Jira the planning decided in the Gantt for
  issues already in the `.gan` ("Jira ID" column). Issues, summary, status, links, comments, transitions and
  attachments stay untouched. Manual tasks, without a key, stay only in the Gantt.
- The `src/jira_gantt/jira/` package exposes only the reads below and one write function,
  `JiraClient.update_planning(key, update, fields)`, which builds the `PUT` body itself and rejects any other field.

### The push (`.gan` → Jira)

1. **Preview** (`jira-by-ganttproject push <slug>`, no writes): for every task with a Jira ID whose issue is not ready,
   released or discarded (stream workflow), the values the Gantt would write against the current ones on Jira:

   | Gantt | Jira |
   |---|---|
   | start | Target start and Start Date |
   | end: last working day (in GanttProject the end is exclusive) | Due date and Target end |
   | working days (sum of the segments) × (100 − % complete) / 100 × 8h, only for issues without child issues | `remainingEstimate` |
   | working days × 8h, only if empty on Jira | `originalEstimate` |
   | resource allocated to the work of the issue (Jira display name), when different | `assignee`, resolved among the users assignable to the issue; unknown or ambiguous names are skipped, a task without resources never unassigns |
   | epic of a story or task moved by hand in the Gantt (its parent differs from the one recorded in the `.plan.json`) | Epic Link (the epic key; `null` outside every epic) |

   A sub-task moved by hand is only listed "to move by hand on Jira": the REST API of Jira Data Center cannot change
   the parent of a sub-task. Moves are points of attention, so the confirmation is always asked.

   Stories with sub-tasks get dates only, because Jira sums the sub-task estimates. Issues still "to estimate" with
   the provisional duration are skipped: estimates are never invented. Values changed on Jira after the last pull are
   marked; the `.gan` wins anyway.
2. **Apply** (`--apply`, after confirmation): one issue at a time; then the log `streams/<slug>/push-YYYY-MM-DD-vNNN.md`
   and the planning written (`.json`), which the next pull uses to know these changes are on Jira. A failed issue
   stays a change not pushed.

| Write endpoint | Allowed body |
|---|---|
| `PUT /rest/api/2/issue/{key}` | `{"fields": {"duedate": "YYYY-MM-DD", "<Target start>": "…", "<Target end>": "…", "<Start Date>": "…", "timetracking": {"remainingEstimate": "<n>h", "originalEstimate": "<n>h"}, "assignee": {"name": "<username>"}, "<Epic Link>": "<epic key>" \| null}}`, each only when it changes; `originalEstimate` only if empty on Jira |

| Read endpoint | Why |
|---|---|
| `GET /rest/api/2/myself` | token check (`jira-by-ganttproject token check`) |
| `GET/POST /rest/api/2/search` | JQL: epics, stories and tasks, sub-tasks; `maxResults` 50 with `startAt`. In the POST body Data Center accepts `validateQuery` only as a boolean: `false` for lenient searches by key |
| `GET /rest/api/2/field` | ids of "Story Points", "Epic Link", "Flagged", "Target start", "Target end", "Start Date" in this instance |
| `GET /rest/api/2/status` | statuses with their category: which ones are "In Progress" |
| `GET /rest/api/2/user/assignable/search` | users assignable in each project of the stream (`project=…`, paged with `startAt`): the resources of the Gantt; or to one issue (`issueKey=…`): the username of a resource, on push. Only display name and username are kept |
| `GET /rest/api/2/project/{key}` | issue types of the project (Epic, Story, Task, Sub-task) |

- **Requested fields, only these**: `summary, status, issuetype, priority, parent, subtasks, issuelinks, assignee,
  duedate, resolutiondate, timeoriginalestimate, timeestimate, timespent`, plus the ids of Story Points, Epic Link and
  Flagged; the push also reads the current Target start/end and Start Date. No description or attachments.
- **Comments**: only for open flagged issues, and only the comment written together with the flag is kept.
- **Status history** (`expand=changelog`, `status` field): only for issues already started or closed, to read the date
  of the first transition to a status of the "In Progress" category, which becomes the start of the task.
- **Hierarchy** (Data Center):
  1. epics: `key in (EPIC-1, …)`;
  2. stories and tasks: `"Epic Link" in (…) ORDER BY Rank ASC`;
  3. sub-tasks: `parent in (…) ORDER BY Rank ASC`;
  4. with a free JQL: the results, plus the missing ancestors and the sub-tasks.

## Rule 2: token only in the macOS Keychain

- It is saved and read with `keyring`: service `jira-gantt`, username = Jira URL.

  ```python
  import getpass, keyring

  keyring.set_password("jira-gantt", jira_url, getpass.getpass("Jira token: "))  # jira-gantt token set
  token = keyring.get_password("jira-gantt", jira_url)  # only inside jira/, at call time
  ```

- Never in the repository, in `export.json`, in `.env`, in logs, in error messages, on the command line or in an
  environment variable.
- `repr()` and logs of the client objects do not show the token. A 401/403 error says "rejected the token", with no
  values.
- Claude does not read or print the token. To try it, it uses `jira-by-ganttproject token check`, which shows only the name and
  the outcome.

## Call strategy: C, REST with httpx (decided on 2026-10-22)

The client lives in `src/jira_gantt/jira/` and contains only the endpoints of the tables above. In tests the Jira
responses are faked with `respx`, without real calls. The alternatives considered:

| Option | How | Pros | Cons |
|---|---|---|---|
| A. our own mcp-atlassian | we start it as an MCP server (version 0.23.1) and the core is an MCP client (`mcp.client.stdio`) | ready-made MCP server | one more process; the token must be passed in `JIRA_PERSONAL_TOKEN` to the child process |
| B. atlassian-python-api | `Jira(url=jira_url, token=token)`, then `jira.jql(...)`, `jira.issue(...)` | the library under mcp-atlassian; little code | exposes every write method: they must be hidden behind `jira/` |
| C. REST with httpx (chosen) | `httpx` client with Bearer towards only the endpoints of the tables above | full control; writes limited to due dates and estimates by construction | a few more lines (pagination, errors) |
