# Accesso a Jira

Il progetto chiama Jira **Data Center** da sé: REST API v2, Personal Access Token nell'header
`Authorization: Bearer`. L'URL si imposta in `JIRA_GANTT_JIRA_URL` (file `.env`, ignorato da git; modello in
`.env.example`). Valgono due regole.

## Regola 1: Jira si legge per il `.gan` e si scrive solo con l'import, e solo scadenza e stime

- **Lettura**: per generare il `.gan`.
- **Scrittura**: solo con `jira-gantt importa`, che riporta su Jira le modifiche fatte a mano nel Gantt, limitate a `duedate`
  e stime delle issue già presenti nel `.gan` (colonna «ID Jira»). Issue, summary, stato, assegnatario, link,
  commenti, transizioni e allegati restano intatti. I task manuali, senza chiave, restano solo nel Gantt.
- Il pacchetto `src/jira_gantt/jira/` espone solo le letture qui sotto e una funzione di scrittura,
  `aggiorna_pianificazione(key, duedate, stime)`, che costruisce da sé il corpo della `PUT` e rifiuta qualsiasi altro campo.

### L'import `.gan` → Jira

1. Si confronta l'ultima versione del `.gan` dello stream con la sua fotografia `<slug>-AAAA-MM-GG.export.json`. Per ogni task con chiave Jira e non in Done si
   calcola:
   - **scadenza** = ultimo giorno lavorativo del task (in GanttProject la fine è esclusiva);
   - **stima** = durata in giorni lavorativi × 8h.
2. Si scrive solo ciò che è cambiato rispetto all'export. Se nel frattempo la issue è cambiata anche su Jira,
   **vince il `.gan`**, e il valore Jira sovrascritto finisce nel report.
3. Senza `--applica` è solo un'**anteprima**: tabella con issue, campo, valore su Jira, valore nuovo. Con `--applica`,
   dopo la conferma dell'utente, si scrive una issue alla volta e si salva il registro `streams/<slug>/import-AAAA-MM-GG.md`.
4. Stima: si aggiorna la **rimanente**; la **originale** si scrive solo se su Jira è vuota, così resta il riferimento
   iniziale (decisione del 2026-10-22).

| Endpoint di scrittura | Corpo ammesso |
|---|---|
| `PUT /rest/api/2/issue/{key}` | `{"fields": {"duedate": "AAAA-MM-GG", "timetracking": {"remainingEstimate": "<n>h"}}}`; `originalEstimate: "<n>h"` si aggiunge solo se su Jira è vuota |

| Endpoint di lettura | Perché |
|---|---|
| `GET /rest/api/2/myself` | verifica del token (`jira-gantt token verifica`) |
| `GET/POST /rest/api/2/search` | JQL: epiche, storie e task, sotto-task; `maxResults` 50 con `startAt` |
| `GET /rest/api/2/issue/{key}` | un antenato (storia o epica) mancante nei risultati di una JQL |
| `GET /rest/api/2/field` | id di «Story Points» ed «Epic Link» in questa istanza |
| `GET /rest/api/2/status` | stati con la loro categoria: quali sono «In corso» |
| `GET /rest/api/2/project/{key}` | tipi di issue del progetto (Epic, Story, Task, Sub-task) |

- **Campi richiesti, solo questi**: `summary, status, issuetype, priority, parent, subtasks, issuelinks, assignee,
  duedate, resolutiondate, timeoriginalestimate, timeestimate, timespent`, più gli id di Story Points ed Epic Link.
  Niente description, commenti, allegati.
- **Storico degli stati** (`expand=changelog`, campo `status`): solo per le issue già iniziate o chiuse, per leggere la
  data del primo passaggio a uno stato di categoria «In corso», che diventa l'inizio del task.
- **Gerarchia** (Data Center):
  1. epiche: `key in (EPIC-1, …)`;
  2. storie e task: `"Epic Link" in (…) ORDER BY Rank ASC`;
  3. sotto-task: `parent in (…) ORDER BY Rank ASC`;
  4. con JQL libera: i risultati, più gli antenati mancanti (`/issue/{key}`) e i sotto-task.

## Regola 2: token solo nel Portachiavi macOS

- Si salva e si legge con `keyring`: servizio `jira-gantt`, utente = URL di Jira.

  ```python
  import getpass, keyring

  keyring.set_password("jira-gantt", jira_url, getpass.getpass("Token Jira: "))  # jira-gantt token imposta
  token = keyring.get_password("jira-gantt", jira_url)  # solo dentro jira/, alla chiamata
  ```

- Mai nel repository, in `export.json`, in `.env`, nei log, nei messaggi di errore, nella riga di comando o in una
  variabile d'ambiente.
- `repr()` e i log degli oggetti client non mostrano il token. Un errore 401/403 dice «token rifiutato», senza valori.
- Claude non legge e non stampa il token. Per provarlo usa `jira-gantt token verifica`, che mostra solo nome ed esito.

## Strategia di chiamata: C, REST con httpx (decisa il 2026-10-22)

Il client sta in `src/jira_gantt/jira/` e contiene solo gli endpoint delle tabelle sopra. Nei test le risposte di Jira
si simulano con `respx`, senza chiamate reali. Le alternative valutate:

| Strada | Come | Pro | Contro |
|---|---|---|---|
| A. mcp-atlassian nostro | lo avviamo come server MCP (versione 0.23.1) e il nucleo è client MCP (`mcp.client.stdio`) | server MCP già pronto | un processo in più; il token va passato in `JIRA_PERSONAL_TOKEN` al processo figlio |
| B. atlassian-python-api | `Jira(url=jira_url, token=token)`, poi `jira.jql(...)`, `jira.issue(...)` | la libreria sotto mcp-atlassian; poco codice | espone tutti i metodi di scrittura: vanno nascosti dietro `jira/` |
| C. REST con httpx (consigliata) | client `httpx` con Bearer verso i soli endpoint delle tabelle sopra | massimo controllo; scritture limitate a scadenza e stime per costruzione | qualche riga in più (paginazione, errori) |
