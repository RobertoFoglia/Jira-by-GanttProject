# Jira access

The project calls Jira **Data Center** itself: REST API v2, Personal Access Token in the `Authorization: Bearer`
header. The URL is set in `JIRA_GANTT_JIRA_URL` (`.env` file, ignored by git; template in `.env.example`). Two rules
apply.

Data read from Jira can be in any language (issue types, status and field names, priorities, summaries): the client
relies on stable identifiers (status category, field schema, sub-task flag) and accepts the known names in every
language where a name is unavoidable.

## Rule 1: Jira is read for the `.gan` and written only by the import, and only due dates and estimates

- **Read**: to generate the `.gan`.
- **Write**: only with `jira-gantt import`, which writes back to Jira the changes made by hand in the Gantt, limited to
  `duedate` and estimates of issues already in the `.gan` ("Jira ID" column). Issues, summary, status, assignee, links,
  comments, transitions and attachments stay untouched. Manual tasks, without a key, stay only in the Gantt.
- The `src/jira_gantt/jira/` package exposes only the reads below and one write function,
  `update_planning(key, duedate, estimates)`, which builds the `PUT` body itself and rejects any other field.

### The `.gan` → Jira import

1. The latest `.gan` version of the stream is compared with its snapshot `<slug>-vNNN-YYYY-MM-DD.export.json`. For each
   task with a Jira key and not Done:
   - **due date** = last working day of the task (in GanttProject the end is exclusive);
   - **estimate** = duration in working days × 8h.
2. Only what changed compared to the export is written. If the issue changed on Jira in the meantime too, **the `.gan`
   wins**, and the overwritten Jira value goes into the report.
3. Without `--apply` it is only a **preview**: a table with issue, field, value on Jira, new value. With `--apply`,
   after the user's confirmation, issues are written one at a time and the log `streams/<slug>/import-YYYY-MM-DD.md` is
   saved.
4. Estimate: the **remaining** one is updated; the **original** one is written only if empty on Jira, so it stays the
   initial reference (decided on 2026-10-22).

| Write endpoint | Allowed body |
|---|---|
| `PUT /rest/api/2/issue/{key}` | `{"fields": {"duedate": "YYYY-MM-DD", "timetracking": {"remainingEstimate": "<n>h"}}}`; `originalEstimate: "<n>h"` is added only if empty on Jira |

| Read endpoint | Why |
|---|---|
| `GET /rest/api/2/myself` | token check (`jira-gantt token check`) |
| `GET/POST /rest/api/2/search` | JQL: epics, stories and tasks, sub-tasks; `maxResults` 50 with `startAt`. In the POST body Data Center accepts `validateQuery` only as a boolean: `false` for lenient searches by key |
| `GET /rest/api/2/issue/{key}` | an ancestor (story or epic) missing from the results of a JQL |
| `GET /rest/api/2/field` | ids of "Story Points" and "Epic Link" in this instance |
| `GET /rest/api/2/status` | statuses with their category: which ones are "In Progress" |
| `GET /rest/api/2/project/{key}` | issue types of the project (Epic, Story, Task, Sub-task) |

- **Requested fields, only these**: `summary, status, issuetype, priority, parent, subtasks, issuelinks, assignee,
  duedate, resolutiondate, timeoriginalestimate, timeestimate, timespent`, plus the ids of Story Points and Epic Link.
  No description, comments, attachments.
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
- Claude does not read or print the token. To try it, it uses `jira-gantt token check`, which shows only the name and
  the outcome.

## Call strategy: C, REST with httpx (decided on 2026-10-22)

The client lives in `src/jira_gantt/jira/` and contains only the endpoints of the tables above. In tests the Jira
responses are faked with `respx`, without real calls. The alternatives considered:

| Option | How | Pros | Cons |
|---|---|---|---|
| A. our own mcp-atlassian | we start it as an MCP server (version 0.23.1) and the core is an MCP client (`mcp.client.stdio`) | ready-made MCP server | one more process; the token must be passed in `JIRA_PERSONAL_TOKEN` to the child process |
| B. atlassian-python-api | `Jira(url=jira_url, token=token)`, then `jira.jql(...)`, `jira.issue(...)` | the library under mcp-atlassian; little code | exposes every write method: they must be hidden behind `jira/` |
| C. REST with httpx (chosen) | `httpx` client with Bearer towards only the endpoints of the tables above | full control; writes limited to due dates and estimates by construction | a few more lines (pagination, errors) |
