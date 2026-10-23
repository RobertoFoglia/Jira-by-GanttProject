
# GanttProject
sito web: https://www.ganttproject.biz/
git repository: https://github.com/bardsoftware/ganttproject
Versione in uso: **3.4.3396** (installata in `/Applications/GanttProject.app`; sorgente al tag `ganttproject-3.4.3396`).

# Scopo

L'applicazione serve a **seguire gli stream di progetto**. Uno **stream** (o topic) è un filone di lavoro che il team
porta avanti nel tempo, fatto di un insieme di epiche o di ticket Jira: per esempio «Firma digitale» o «Migrazione archivio».

Per ogni stream esiste **un file `.gan` che lo rappresenta** e che evolve per **versioni successive**:

1. **Si definisce lo stream** una volta: nome, descrizione e perimetro su Jira (chiavi di epica oppure una JQL).
2. **Ogni esecuzione aggiunge una versione nuova** del `.gan` dello stream, costruita sulla precedente. Prende da Jira
   ciò che manca (issue nuove) e aggiorna le informazioni descrittive. Le versioni precedenti non si toccano mai.
3. **Si pianifica a mano in GanttProject** sull'ultima versione: date, durate, dipendenze, task di sola pianificazione.
4. **Si confronta l'avanzamento settimana per settimana** con le **baseline**: sotto ogni barra compare la pianificazione
   di una settimana precedente, rossa se il task ora finisce più tardi e verde se finisce prima.
5. **Si riportano su Jira** scadenze e stime decise nel Gantt (import `.gan` → Jira).

## Fonte di verità: il file `.gan`

L'**ultima versione del `.gan` di uno stream è la fonte di verità** della pianificazione: struttura, date, durate,
dipendenze, nomi dei task e task manuali. Di conseguenza:

- **Da Jira verso il `.gan`** arrivano solo le **aggiunte** (issue nuove nel perimetro) e l'aggiornamento delle **colonne
  informative** (Stato, Assegnatario, Tipo, Story point, Scadenza Jira, % completamento = 100 per le issue in Done).
  Ciò che su Jira contraddice il `.gan` (stima, scadenza, titolo, epica di appartenenza) **non si applica**: finisce nel
  report delle differenze.
- **Dal `.gan` verso Jira** si scrivono scadenza e stime, e in caso di conflitto vince il `.gan`.

## Stream: nomenclatura e versioni

| Elemento | Regola | Esempio |
|---|---|---|
| Identificativo dello stream | slug in kebab-case, minuscolo, senza spazi né accenti; non cambia mai | `firma-digitale` |
| Definizione | `streams/<slug>/stream.toml`: `nome`, `descrizione`, `perimetro` (`ticket = [...]` oppure `jql = "..."`), `data_partenza` (facoltativa), `creato_il` | `streams/firma-digitale/stream.toml` |
| Versione del `.gan` | `streams/<slug>/<slug>-v<NNN>-<AAAA-MM-GG>.gan`: numero progressivo a tre cifre (ordine certo, anche più versioni nello stesso giorno) e data dell'esecuzione | `firma-digitale-v001-2026-10-22.gan` |
| Fotografia di Jira della versione | accanto al `.gan`, stesso nome: `.export.json` | `firma-digitale-v001-2026-10-22.export.json` |
| Report della versione | accanto al `.gan`: `.diff.md` | `firma-digitale-v001-2026-10-22.diff.md` |
| Registro di un import su Jira | `streams/<slug>/import-AAAA-MM-GG.md` | `import-2026-10-29.md` |
| Dentro il `.gan` | `<project name>` = nome dello stream; `<description>` = descrizione e perimetro; le epiche sono i task di primo livello | `name="Firma digitale"` |
| Baseline | `Creazione stream` (nella `v001`, alla creazione); poi `Settimana AAAA-Www` | `Settimana 2026-W43` |

- **Ogni esecuzione è in aggiunta**: crea sempre un file nuovo partendo dall'ultima versione dello stream e non
  sovrascrive né cancella le versioni precedenti, i report o le fotografie.
- La cartella `streams/` è lo **storico versionato** degli stream e sta nel repository git.

## Decisioni prese

| Tema | Decisione |
|---|---|
| Perimetro dello stream | **lista di ticket** (qualsiasi tipo): ogni ticket con tutto ciò che sta sotto (epica → storie e task → sotto-task), più gli antenati come contenitori; oppure **JQL**: i risultati, i loro sotto-task e gli antenati. Un ticket inesistente blocca la creazione |
| Output | solo `.gan` nativo. MSPDI e MPX non portano le baseline, né in import né in export (verificato nel codice) |
| Base di ogni versione | l'ultima versione dello stream: si conserva tutto (task manuali, note, colori, risorse, viste, baseline, date, durate) |
| Issue già presenti | il `.gan` vince: restano date, durate, nome, posizione e dipendenze. Si aggiornano solo le colonne informative e il 100% per le issue in Done; le divergenze di Jira vanno nel report |
| Issue nuove | si annidano sotto storia o epica; durata dalla stima (28.800 s = 1 giorno); FS dai link «blocks»; partono dalla `data_partenza` dello stream (se assente: dal giorno dell'esecuzione) o dopo i loro predecessori; senza stima durano 1 giorno con «Fonte stima» = «da stimare» |
| Issue sparite dal perimetro | restano nel file, con Stato = «non più in Jira (data)» |
| Prima versione di uno stream | si genera tutta da Jira, con le stesse regole delle issue nuove, e contiene già una baseline **«Creazione stream»** con le date di tutti i task (riassuntivi compresi) così come sono stati creati: è il riferimento di partenza dello stream |
| Date dallo storico di Jira | inizio = **primo passaggio a uno stato di categoria «In corso»** (conta la categoria, non il nome: vale anche «In revisione»). Issue in corso: da quel giorno fino alla partenza più la stima rimanente. Issue chiuse: da quel giorno alla data di risoluzione. Le dipendenze non spostano issue già iniziate o chiuse. Senza storico valgono le regole delle issue nuove (chiuse: tempo registrato prima della risoluzione). La data va nella colonna «In corso dal» |
| Baseline | si conservano sempre, compresa «Creazione stream»; una nuova si crea dalla versione precedente, su richiesta, con nome `Settimana AAAA-Www` (da confermare se automatica al primo export della settimana) |
| Colonne Jira nel `.gan` | ID Jira (la chiave della issue, es. PROJ-123; fino al 2026-10-23 si chiamava «Chiave Jira», nome da riconoscere ancora in lettura), Tipo, Stato, Assegnatario, Story point, Scadenza Jira, Fonte stima, Stima Jira (gg), In corso dal: `tpc0`…`tpc8`. Le colonne nuove si aggiungono **in fondo**, così gli id esistenti non cambiano. Visibili di default, in quest'ordine: ID Jira, Nome, inizio, fine, Stato, Assegnatario |
| Colore delle barre | dallo **stato della issue** (`gan/colors.py`), prima regola vera: **verde** `#43A047` chiusa (vince sempre) → **rosso** `#E53935` bloccata (stato «bloccato/blocked/impedito», oppure issue in corso con un «is blocked by» aperto nello stream; per una issue da fare quel link è solo la dipendenza) o in ritardo (ultimo giorno dopo la scadenza Jira, o già passato) → **blu** `#1E88E5` in corso → **grigio** `#9E9E9E` da fare. Grigio chiaro `#CFD8DC` per gruppi senza issue e issue non più in Jira. «Oggi» = data della versione. **A rischio non ha un colore**: i motivi (da stimare; scadenza Jira entro 5 giorni lavorativi) vanno nella **nota del task**, che inizia con «A rischio (calcolato il AAAA-MM-GG):». Legenda, issue rosse e issue a rischio con i motivi nel `.diff.md`. In `aggiorna` il colore si ricalcola solo se è ancora un colore della palette: uno scelto a mano in GanttProject vince |
| Calendario | lun–ven, festività nazionali italiane scritte anche nel `.gan` |
| Import `.gan` → Jira | riporta su Jira **solo scadenza e stima** dei task con «ID Jira»: fine del task → `duedate`, durata → stima. Si confronta il `.gan` con la sua `.export.json`; si scrive solo ciò che è cambiato |
| Task manuali (senza chiave) | restano solo nel Gantt; l'import non crea issue |
| Conflitti all'import | **vince il `.gan`**, anche se la issue è cambiata su Jira dopo l'export; il report elenca i valori Jira sovrascritti |

## Stato delle funzionalità

| # | Funzionalità | Comando | Stato |
|---|---|---|---|
| 1 | Creazione di uno stream da lista di ticket o JQL, con la versione `v001` | `stream crea` | fatta (2026-10-22), testata con Jira simulato; da provare sul Jira reale |
| – | Token nel Portachiavi | `token imposta / verifica / cancella` | fatta |
| – | Nuova versione di uno stream esistente, con fusione dalla precedente | `aggiorna` | da fare |
| – | Elenco delle versioni, baseline settimanali, import `.gan` → Jira | `versioni`, `--baseline`, `importa` | da fare |

# Stack tecnologico

| Esigenza | Scelta |
|---|---|
| Linguaggio | Python ≥ 3.12 (sul Mac c'è 3.13 come `python3`) |
| Progetto, dipendenze, lock, avvio | **uv** con `pyproject.toml` e `uv.lock` (`brew install uv`) |
| CLI | **Typer** + **Rich** |
| Modello e convalida di `export.json` | **Pydantic v2** (genera anche il JSON Schema) |
| Configurazione | **pydantic-settings** (variabili `JIRA_GANTT_*` e `.env`) |
| Lettura, modifica e convalida del `.gan` | **lxml**, con `ganttproject-3.4.xsd` |
| Giorni lavorativi | **holidays** (`holidays.country_holidays("IT")`) |
| Ordine topologico e cicli | `graphlib.TopologicalSorter` (libreria standard) |
| Report delle differenze | **Jinja2** (template in `src/jira_gantt/templates/`) |
| Test | **pytest**, **syrupy** (snapshot dei `.gan`), pytest-cov |
| Qualità | **ruff** (lint e formattazione), **mypy** |
| Server MCP nostro (fase 2) | **FastMCP**, incluso nell'SDK Python `mcp` |
| REST API (fase 3) | **FastAPI** (OpenAPI generata, stessi modelli Pydantic), SSE per le operazioni lunghe |
| Accesso a Jira | **httpx**: client REST v2 nostro, con i soli endpoint ammessi (letture, più la scrittura di scadenza e stime all'import) |
| Test del client Jira | **respx** (simula le risposte di httpx: nessuna chiamata reale a Jira nei test) |
| Custodia del token Jira | **keyring**, che su macOS usa il Portachiavi |

- Uno script bash, se serve, si limita a chiamare `uv run jira-gantt <comando>`.

# Architettura: un nucleo, tre ingressi

```
                          ┌── CLI (Typer)              fase 1   jira_gantt/cli/
nucleo jira_gantt/      ──┼── server MCP (FastMCP)     fase 2   jira_gantt/mcp_server/
 services/ + models/      └── REST API (FastAPI) + UI  fase 3   jira_gantt/api/
```

- **Regola: nessuna logica negli ingressi.** CLI, server MCP e REST API sono gusci sottili: convertono input e output,
  chiamano un servizio del nucleo e gestiscono gli errori. Calcoli, fusione, baseline, convalida e report stanno solo
  nel nucleo, che non importa mai Typer, FastMCP o FastAPI.
- Ogni funzionalità nasce come **funzione di servizio** con modelli Pydantic in ingresso e in uscita, testata con pytest.
  Poi la si espone dagli ingressi che servono, senza duplicarla.
- **Fase 1, CLI**: ingresso unico, `uv run jira-gantt <comando>`. Il nucleo legge Jira da sé (pacchetto `jira/`) e
  salva quanto scaricato nella `.export.json` della versione: è la fotografia della lettura, e serve all'import per
  capire che cosa è cambiato nel `.gan`.
- **Fase 2, server MCP**: gli stessi servizi diventano strumenti che Claude chiama direttamente (es. `scarica_da_jira`,
  `genera_versione`, `crea_baseline`, `elenca_versioni`, `report_differenze`, `anteprima_import`); l'applicazione
  dell'import su Jira resta sempre un'azione confermata dall'utente.
- **Fase 3, REST API + UI**: FastAPI espone i servizi (es. `GET /streams`, `POST /streams`, `POST /streams/{slug}/versioni`,
  `GET /streams/{slug}/versioni`, `GET /streams/{slug}/versioni/{data}/report`, `GET /streams/{slug}/versioni/{data}/gan`,
  `POST /streams/{slug}/import`). La UI (React, Vue o HTMX) usa un client TypeScript
  generato dall'OpenAPI e riceve l'avanzamento delle operazioni lunghe con SSE. Valore aggiunto: un Gantt nel browser
  con **più baseline sovrapposte**, che GanttProject non mostra (es. frappe-gantt, licenza MIT).

## Struttura del progetto (layout standard Python, «src layout» PyPA)

```
.
├── pyproject.toml              PEP 621: metadati, dipendenze, [project.scripts] jira-gantt = "jira_gantt.cli:app",
│                               [dependency-groups] dev, configurazione di ruff, mypy, pytest, coverage
├── uv.lock                     dipendenze bloccate (nel repository)
├── .python-version             3.13 (letto da uv)
├── README.md                   installazione e uso
├── CHANGELOG.md                Keep a Changelog, versioni SemVer
├── .gitignore                  .venv/, __pycache__/, .pytest_cache/, .mypy_cache/, .ruff_cache/, .coverage
├── .env.example                variabili di configurazione, senza segreti (il .env vero è ignorato da git)
├── CLAUDE.md
├── docs/                       jira-accesso.md, gan-format.md, jira-lettura.md, mappatura.md
├── src/
│   └── jira_gantt/
│       ├── __init__.py         __version__
│       ├── __main__.py         python -m jira_gantt → CLI
│       ├── py.typed            pacchetto tipizzato (PEP 561)
│       ├── config.py           impostazioni con pydantic-settings (env JIRA_GANTT_*)
│       ├── models/             modelli Pydantic: export Jira, issue, versione, report
│       ├── services/           NUCLEO: fetch, plan, streams, create_stream, report (poi merge, baseline, jira_import)
│       ├── gan/                lettura, scrittura e convalida XSD del .gan (lxml)
│       ├── workdays.py         giorni lavorativi e festività IT (holidays)
│       ├── clock.py            ora corrente (sostituibile nei test)
│       ├── jira/               accesso a Jira in sola lettura e token nel Portachiavi (keyring)
│       ├── resources/          dati del pacchetto, letti con importlib.resources:
│       │   ├── ganttproject-3.4.xsd
│       │   └── templates/      template Jinja2 del report
│       ├── cli/                fase 1: Typer, senza logica
│       ├── mcp_server/         fase 2: FastMCP, senza logica
│       └── api/                fase 3: FastAPI, senza logica
├── tests/
│   ├── conftest.py             fixture comuni
│   ├── fixtures/               export.json e .gan d'esempio
│   ├── unit/                   un file di test per modulo del nucleo (test_merge.py, …)
│   ├── integration/            CLI con typer.testing.CliRunner, poi MCP e API
│   └── __snapshots__/          snapshot syrupy dei .gan generati
├── .claude/skills/jira-gantt/  skill /jira-gantt <slug-stream> [baseline]
└── streams/                    uno per stream, nel repository git (storico versionato)
    └── <slug>/
        ├── stream.toml         nome, descrizione, perimetro Jira, data di partenza
        ├── <slug>-vNNN-AAAA-MM-GG.gan          versioni, una per esecuzione, mai sovrascritte
        ├── <slug>-vNNN-AAAA-MM-GG.export.json  fotografia di Jira usata per quella versione
        ├── <slug>-vNNN-AAAA-MM-GG.diff.md      report della versione
        └── import-AAAA-MM-GG.md             registro degli import su Jira
```

Convenzioni:

- Nomi di pacchetti, moduli e identificatori in **inglese**, secondo PEP 8. Docstring, messaggi all'utente e documentazione in **italiano**.
- **Import assoluti** (`from jira_gantt.services import merge`). Il nucleo (`models/`, `services/`, `gan/`, `jira/`, `workdays.py`) non importa mai `cli/`, `mcp_server/` o `api/`.
- Annotazioni di tipo ovunque; mypy in modalità `strict` su `src/`.
- Le risorse (XSD, template) stanno **dentro il pacchetto** e si leggono con `importlib.resources`, così funzionano anche a pacchetto installato. Il file `ganttproject-3.4.xsd` nella radice si sposterà in `src/jira_gantt/resources/` alla creazione dello scheletro.
- Configurazione solo da variabili d'ambiente o da `.env` (pydantic-settings); nessun segreto nel repository.
- Versione in `pyproject.toml` (SemVer) ed esposta in `jira_gantt.__version__`.

## Comandi

```bash
uv sync                                    # crea l'ambiente e installa le dipendenze bloccate
uv run jira-gantt token imposta            # chiede il token (input nascosto) e lo salva nel Portachiavi
uv run jira-gantt token verifica           # prova il token su /rest/api/2/myself, senza mostrarlo
uv run jira-gantt stream crea "Firma digitale" --ticket PROJ-12,PROJ-40   # oppure --jql "…"; [--slug] [--descrizione] [--data-partenza AAAA-MM-GG]
uv run jira-gantt stream elenca
uv run jira-gantt aggiorna firma-digitale [--baseline "Settimana 2026-W43"]   # legge Jira e aggiunge una versione
uv run jira-gantt versioni firma-digitale  # elenco delle versioni con data, task, baseline, problemi
uv run jira-gantt verifica streams/firma-digitale/firma-digitale-2026-10-22.gan   # buona forma e XSD
uv run jira-gantt importa firma-digitale   # anteprima verso Jira dell'ultima versione (nessuna scrittura)
uv run jira-gantt importa firma-digitale --applica   # scrive scadenze e stime, dopo conferma
uv run python -m jira_gantt --help         # equivalente al comando jira-gantt
uv run pytest                              # test (--snapshot-update solo per cambi voluti)
uv run pytest --cov=jira_gantt             # copertura
uv build                                   # wheel e sdist in dist/
uv run ruff check --fix . && uv run ruff format . && uv run mypy src
```

# Regole

- **Jira si legge per generare il `.gan` e si scrive solo con l'import**, e solo `duedate` e stime delle issue già
  presenti nel `.gan`. Nessun'altra scrittura: né issue nuove, né summary, stato, assegnatario, link, commenti,
  transizioni o allegati. Solo gli endpoint e i campi elencati in «Accesso a Jira».
- **L'import è sempre in due tempi**: prima l'anteprima, senza scritture (`jira-gantt importa F.gan`), poi l'applicazione
  solo con `--applica`, dopo la conferma dell'utente. Ogni applicazione lascia un registro `streams/<slug>/import-AAAA-MM-GG.md`
  (issue, campo, valore Jira prima, valore scritto).
- **Il `.gan` è la fonte di verità**: un dato di Jira che contraddice la pianificazione del `.gan` non lo modifica mai,
  finisce nel report.
- **Il token Jira sta solo nel Portachiavi macOS**, tramite `keyring`. Mai nel repository, in `export.json`, in `.env`,
  nei log, nei messaggi di errore o nella riga di comando. Claude non lo legge e non lo stampa.
- **Mai sovrascrivere né cancellare** file in `streams/`: ogni esecuzione aggiunge una versione nuova dello stream.
- **Gli `id` dei task restano stabili** fra le versioni: le baseline si legano ai task per `id`. Il legame fra task e issue è la colonna «ID Jira».
- Ogni `.gan` prodotto deve passare la convalida con `ganttproject-3.4.xsd` prima di essere consegnato.
- Le date di Jira che mancano (stime) non si inventano: si propongono all'utente e si marcano in «Fonte stima».

# Formato .gan: fatti essenziali (dettagli in `ganttproject-3.4.xsd`)

- I task sono annidati per gerarchia; `start` è `AAAA-MM-GG`; `duration` è in **giorni lavorativi**; `meeting="true"` indica una milestone.
- `<depend>` sta **nel task predecessore**, con `id` = successore; `type` 1=SS 2=FS 3=FF 4=SF; `hardness` Strong o Rubber.
- `priority`: 3 lowest, 0 low, 1 normal, 2 high, 4 highest. `webLink` va scritto URL-encoded.
- Colonne custom: `<taskproperty id="tpcN" type="custom" valuetype=…>`, con i valori in `<customproperty>`.
- Baseline: `<previous><previous-tasks name><previous-task id start duration meeting super/>`. In GanttProject se ne vede **una alla volta**, e il confronto è solo sulla **data di fine** (se coincide, la barra non si disegna).
- In `<view>` GanttProject legge solo l'**ultima serie consecutiva** di `<option>`: vanno scritte tutte di seguito.
- L'export senza interfaccia (`-export`) su macOS **non funziona** (apre l'interfaccia e va in errore): la verifica si fa con XSD più apertura manuale.

# Accesso a Jira (dettagli in `docs/jira-accesso.md`)

Il progetto chiama Jira **da sé**, con un client REST proprio.

- **Jira Data Center**, REST API **v2**. L'URL non è nel codice né nel repository: si imposta in `JIRA_GANTT_JIRA_URL`,
  nel file `.env` (ignorato da git; modello in `.env.example`). Se manca, i comandi si fermano con un messaggio chiaro.
- **Nessun riferimento all'organizzazione** nei file del repository (URL, host, chiavi di ticket reali): negli esempi si
  usano `https://jira.example.com` e chiavi fittizie come `PROJ-123`. I dati reali stanno solo in `.env` e in `streams/`,
  entrambi ignorati da git.
- **Autenticazione**: Personal Access Token nell'header `Authorization: Bearer <token>`. Si verifica con `GET /rest/api/2/myself`
  (200 valido, 401/403 rifiutato, nessuna risposta = rete o VPN non raggiungibile).
- **Token nel Portachiavi**: `keyring.set_password("jira-gantt", <url Jira>, token)` e `keyring.get_password(...)`. Si inserisce
  con `jira-gantt token imposta` (input nascosto con `getpass`) e si legge solo dentro `jira/`, al momento della chiamata.
- **Endpoint ammessi**, ed è il pacchetto `jira/` a garantirlo: espone solo queste funzioni, nient'altro.
  - Letture:
    - `GET /rest/api/2/myself`: verifica del token;
    - `GET/POST /rest/api/2/search`: JQL, a pagine di 50 con `startAt`;
    - `GET /rest/api/2/issue/{key}`: un antenato mancante, o il valore attuale prima di un import;
    - `GET /rest/api/2/field`: id dei campi «Story Points» ed «Epic Link» dell'istanza;
    - `GET /rest/api/2/status`: stati con la loro categoria, per riconoscere «In corso»;
    - `GET /rest/api/2/project/{key}`: tipi di issue.
  - **Unica scrittura**: `PUT /rest/api/2/issue/{key}`, con il corpo limitato a `{"fields": {"duedate": "AAAA-MM-GG",
    "timetracking": {"remainingEstimate": "<n>h"}}}`, più `originalEstimate` solo se su Jira è vuota. Il client rifiuta
    qualsiasi altro campo. Le stime si scrivono in **ore** (giorni × 8h), così non dipendono da quante ore vale «1d» in Jira.
- **Corrispondenze dell'import**:
  - la scadenza è l'**ultimo giorno lavorativo** del task: in GanttProject la fine è esclusiva, quindi si toglie un giorno lavorativo;
  - stima: si aggiorna la **stima rimanente** (`remainingEstimate`); la **stima originale** si scrive solo se su Jira è vuota,
    così resta il riferimento iniziale;
  - le issue in Done non si toccano.
- **Campi scaricati, solo questi**: `summary, status, issuetype, priority, parent, subtasks, issuelinks, assignee, duedate,
  resolutiondate, timeoriginalestimate, timeestimate, timespent` più gli id di Story Points ed Epic Link. Niente description,
  commenti o allegati: al `.gan` non servono.
- **Storico degli stati**: solo per le issue già iniziate o chiuse, con `expand=changelog` e il solo campo `status`; se ne
  legge unicamente il primo passaggio a uno stato di categoria «In corso» (gli id degli stati da `GET /rest/api/2/status`).
- **Gerarchia** (Data Center): storie e task di un'epica con `"Epic Link" in (…)`, sotto-task con `parent in (…)`, in ordine `Rank ASC`.
- **Strategia di chiamata: REST v2 diretta con `httpx`** (decisa il 2026-10-22). Il pacchetto `jira/` contiene un client
  sincrono con Bearer, timeout, paginazione ed errori tradotti in eccezioni del dominio (token rifiutato, Jira
  irraggiungibile, issue non trovata), sempre senza il token nei messaggi. Scartate mcp-atlassian (un processo in
  più, token passato a un figlio) e atlassian-python-api (espone tutte le scritture).

## Prerequisiti (azioni dell'utente)

1. **URL di Jira**: copiare `.env.example` in `.env` e impostare `JIRA_GANTT_JIRA_URL`.
2. **Rete**: Jira raggiungibile (VPN accesa, se serve).
3. **Token**: su Jira, Profilo → Personal Access Tokens → Create token; poi `uv run jira-gantt token imposta`.
4. **Verifica**: `uv run jira-gantt token verifica` deve rispondere con il tuo nome.
