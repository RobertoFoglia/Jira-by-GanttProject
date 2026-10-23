# jira-gantt

Segue gli **stream di progetto**: insiemi di epiche o ticket Jira che il team porta avanti nel tempo. Ogni stream è
rappresentato da un file `.gan` di GanttProject 3.4, che evolve per versioni successive (`v001`, `v002`, …).

## Installazione

Servono macOS, [uv](https://docs.astral.sh/uv/) (`brew install uv`), un Jira Data Center raggiungibile (VPN, se serve) e un
Personal Access Token di Jira.

```bash
uv sync
cp .env.example .env                # poi imposta JIRA_GANTT_JIRA_URL con l'URL del tuo Jira
uv run jira-gantt token imposta     # incolla il token: resta nel Portachiavi, mai su file
uv run jira-gantt token verifica
```

## Creare uno stream

```bash
# da una lista di ticket: ogni ticket con tutto ciò che sta sotto (epica → storie e task → sotto-task)
uv run jira-gantt stream crea "Firma digitale" --ticket FD-1,FD-40

# da una JQL: i risultati, i loro sotto-task e gli antenati
uv run jira-gantt stream crea "Firma digitale" --jql 'project = FD AND labels = firma' --data-partenza 2026-11-02
```

Il risultato sta in `streams/<slug>/`:

| File | Contenuto |
|---|---|
| `stream.toml` | nome, descrizione, perimetro Jira, data di partenza |
| `<slug>-v001-AAAA-MM-GG.gan` | la prima versione del Gantt, da aprire con GanttProject |
| `<slug>-v001-AAAA-MM-GG.export.json` | la fotografia di Jira usata per quella versione |
| `<slug>-v001-AAAA-MM-GG.diff.md` | il report: issue da stimare, dipendenze esterne, avvisi |

## Sviluppo

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

Le regole del progetto sono in `CLAUDE.md`; l'accesso a Jira è descritto in `docs/jira-accesso.md`.
