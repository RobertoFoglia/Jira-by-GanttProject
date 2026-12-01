# The viewer

A Gantt in the browser, with what GanttProject does not have: several baselines at once, every stream in one chart,
the load of each person across streams, filters, and pull and push in two clicks. It runs on your machine only
(127.0.0.1), works offline and needs no installation beyond the project.

```bash
jira-by-ganttproject view                                 # every stream of the streams folder
jira-by-ganttproject view customer-portal                 # some streams
jira-by-ganttproject view streams/customer-portal/history/customer-portal-v001-2026-11-02.gan   # a file
jira-by-ganttproject view ~/plans/new-product             # every .gan of a folder (no pull or push)
jira-by-ganttproject view --port 8800 --no-browser        # a port of your choice, without opening the browser
```

**Ctrl+C** in the terminal stops it.

![The viewer](images/viewer-tasks.png)

## Tabs

- **One tab per Gantt**, named after the stream and its version (`Customer portal v002`).
- The tabs **refresh as soon as a file is saved**: a save in GanttProject or a pull updates the page at once. A tab
  not in view gets a dot when it changes.
- **×** on a tab (or Delete) closes it. The last tab and All streams stay. **Open** shows a closed tab again.
- **Open** lists the streams of the streams folder; one more becomes a new tab and joins All streams.
- **←/→** move between tabs when the tab bar has the focus.

## All streams

The last tab puts every stream of the page in one Gantt: one row per stream (SPI and forecast end in its tooltip),
its tasks below, sub-tasks collapsed at first.

- **Baselines** are kept apart per stream and chosen from a tree, one branch per stream: up to 4 per stream, by
  default its latest weekly one. Each bar is compared only with the baselines of its stream.
- **Resources** merges people by name and sums their load over the streams: this is where cross-stream overload
  shows.
- **PULL** pulls every stream one after the other; one that stops does not stop the others.
- The column layout is a preference of the browser.

![All streams](images/viewer-all-streams.png)

## The toolbar

| Control | Key | What it does |
|---|---|---|
| **Open** | | adds a stream (or, on a folder, a file of the folder) as a new tab |
| **PULL** | | runs the pull of the stream; on All streams, of every stream |
| **PUSH** | | the push preview, then the writing after a confirmation |
| **Edit in GanttProject** | E | opens the latest version in a new GanttProject instance |
| **To do** | I | hides the closed issues (ready and released) with what is below them |
| **Under review** | U | only the tickets in review, with their ancestors dimmed |
| **Critical** | C | only the critical path |
| ⊟ / ⊞ | < / > | collapses or expands the whole tree; Alt+click on a caret does it for one branch |
| **Tasks / Resources** | R | the Gantt of the tasks, or the load of the people |
| **Zoom**: Fit, Day, Week, Month | F, + / − | the time scale; Day widens the days so every bar shows its Jira ID and % |
| **Today** | T | scrolls to today |
| **Baselines** | | the baselines to draw under the bars, several at once; × deletes one |
| **Columns** | | the columns to show |
| **Theme** | | auto, light, dark |
| **Legend** (status bar) | L | the meaning of every color and sign |
| | Esc | closes menus, tooltip and legend |

The three filters are grouped and filled with their color when on.

## The table

- **Columns** are those of the GanttProject table: order, names and widths as in the `.gan`; add others from the
  Columns menu.
- **Move** a column by dragging its header (or Alt+←/→), **resize** it by dragging its border, show or hide it from
  Columns. On the latest version the layout is **saved in the `.gan`**, so GanttProject shows the same table (reopen
  the file there if it is open). On older versions it is kept in the browser only.
- **Sort** by clicking a header, inside the hierarchy; Shift+click adds more columns.
- **Filter** with the field under each header; the ancestors of the matches stay, dimmed:

  | Column | Filter | Matches |
  |---|---|---|
  | text | `login` | contains "login" |
  | text | `=Anna Verdi` | exactly |
  | text | `!Done` | does not contain |
  | number | `>5`, `<3`, `2..5` | greater, smaller, between |
  | date | `2026-11`, `2026-11-16..2026-11-30` | in the month, between two days |

- **Rows** are tinted with the status color; the Jira ID cell turns red or orange when the issue needs action. See
  [Colors and signs](colors.md).
- Hover a row or its bar for the details: dates, status, assignee, note, flag comment. Click to select it in both the
  table and the chart.

Sort, filters, collapsed branches and mode are remembered per file in the browser.

## The chart

- Every bar shows its Jira ID and % complete; the strip inside is the % complete.
- Dependencies are drawn as arrows; critical links are thicker.
- Under each bar, the selected **baselines**: red if the task now ends later, green if earlier.
- Tickets in review show development, the wait for the test (dashed) and the test.
- Weekends and holidays are shaded; the dashed red line is today.
- The status bar shows the number of tasks, how many issues are complete, SPI and forecast end of the stream, and when
  Jira was read.

## Resources

**Resources** (R) shows each person with the load per working day, like GanttProject: light green under 100%, green
at 100%, red overloaded. Expand a person to see the tasks, with their bars. **Only allocated people** hides those
without work. On All streams the load is summed over every stream.

![Resources](images/viewer-resources.png)

## Pull and push from the page

- **PULL** runs the same pull as the command and shows its output in a panel, with Copy. If there are changes not yet
  pushed, the page offers to push them or to pull keeping them (merge).
- **PUSH** shows the preview: nothing is written. **Write N issues to Jira…** writes that same preview after a
  confirmation, always asked, with the points of attention. It is refused if the file changed after the preview or
  the preview is older than 15 minutes.

See [Pull](pull.md) and [Push](push.md).

## Edit in GanttProject

Opens the latest version in a new GanttProject instance. If an instance was already started on that file, the page
asks first: two instances on one file overwrite each other's saves. Older versions cannot be edited.

## What the viewer writes

Only into the **latest version**, and only:

- the task table (order, widths, visible columns), as GanttProject does when it saves;
- the deletion of a baseline (× in the Baselines menu, after a confirmation, never "Stream created").

Only if the file did not change since the page read it, so a save in GanttProject is never overwritten; validated
and written atomically. The planning is never touched, so these writes never look like changes not yet pushed.

## A folder of `.gan` files

```bash
jira-by-ganttproject view ~/plans/new-product
```

- One tab per `.gan` at the top level of the folder (not below), named after the file, plus **All files**.
- **No pull or push**, and no Jira configuration needed.
- A `.gan` that appears in the folder becomes a tab by itself; **Open** lists the files of the folder.
- Files outside the streams are colored from their Status, dates and % complete: see
  [Colors and signs](colors.md#files-outside-the-streams).

## Several viewers at once

Each viewer answers on a port from 8765 to 8784. A new `view`:

- finds the viewers already running, without touching them;
- if one already shows the same folder or the same files, opens the browser on it and stops;
- otherwise starts on the first free port and lists the others.

```text
  viewer running on http://127.0.0.1:8765/: streams and files
  plan-a.gan v001: /Users/me/plans/new-product/plan-a.gan
Viewer on http://127.0.0.1:8766/ (files of /Users/me/plans/new-product: no pull or push) — the tabs refresh when a file is saved. Ctrl+C to stop.
```

`--port` forces a port.

## Security

The viewer listens on 127.0.0.1 only. Every write needs the session token of the page and a local Host and Origin, so
another web page cannot trigger a pull, a push or a save.
