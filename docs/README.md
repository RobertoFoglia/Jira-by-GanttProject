# Jira by GanttProject: the guide

Everything the tool does, with examples. New here? Start from **[Installation](installation.md)**, then
**[Getting started](getting-started.md)**.

## First steps

1. [Installation](installation.md): uv, GanttProject and the Jira token on macOS, Linux and Windows.
2. [Getting started](getting-started.md): the demo without Jira, then your first stream.
3. [Concepts](concepts.md): streams, versions, the `.gan` as source of truth, where the files are.

## Working with a stream

| Guide | You will learn |
|---|---|
| [Streams](streams.md) | creating a stream from epics, tickets or JQL; changing its perimeter; mapping the statuses of your workflow |
| [Pull](pull.md) | what each pull brings from Jira (new issues, statuses, moves, dates of started work) and what it never touches |
| [Planning in GanttProject](planning.md) | where to plan, the Jira columns, the testing phase, suspensions, notes, your own tasks |
| [Push](push.md) | writing dates, estimates, assignees and epics back to Jira, safely |
| [Baselines and progress](progress.md) | baselines, the weekly status report, SPI and forecast end, chronic slips, critical path, risks |

## The browser viewer

| Guide | You will learn |
|---|---|
| [The viewer](viewer.md) | tabs, All streams, filters, columns, resources, baselines, pull and push from the page, folders of `.gan` files, several viewers at once |
| [Colors and signs](colors.md) | what every bar color, row tint, flag and line means |

## Reference

| Guide | Content |
|---|---|
| [Configuration](configuration.md) | the `.env` settings, the streams folder, GanttProject location |
| [Command reference](cli.md) | every command with its options and examples |
| [Troubleshooting](troubleshooting.md) | common questions and error messages |
| [Jira access](jira-access.md) | the only endpoints and fields read and written |

## Conventions in this guide

- Commands are written `jira-by-ganttproject …` and run from the project folder with `uv run`:
  `uv run jira-by-ganttproject pull customer-portal`. `jira-gantt` is a shorter name for the same command.
- The examples use the demo streams of `docs/demo/streams` (*Customer portal*, keys `CP-…`, and
  *Data platform migration*, keys `DP-…`) and the made-up Jira at `https://jira.example.com`.
