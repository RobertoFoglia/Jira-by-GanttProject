# Changelog

Formato [Keep a Changelog](https://keepachangelog.com/it/1.1.0/), versioni [SemVer](https://semver.org/lang/it/).

## [Non rilasciato]

### Aggiunto

- Funzionalità 1, **creazione di uno stream** (`jira-gantt stream crea`): da una lista di ticket o da una JQL si
  legge Jira e si scrive la prima versione `v001` del `.gan`, convalidata con `ganttproject-3.4.xsd`, con la
  fotografia di Jira (`.export.json`) e il report (`.diff.md`). L'inizio dei task già iniziati o chiusi è la data del
  primo passaggio a «In corso», letta dallo storico di Jira (colonna «In corso dal»). La `v001` contiene la baseline
  «Creazione stream», con le date di partenza di tutti i task.
- Gestione del token Jira nel Portachiavi: `jira-gantt token imposta | verifica | cancella`.
- Client REST v2 di Jira limitato agli endpoint di lettura ammessi.

### Cambiato

- Il colore delle barre dipende dallo **stato della issue**: verde chiusa, rosso bloccata o in ritardo, blu in corso,
  grigio da fare. Le issue a rischio (da stimare, scadenza Jira vicina) hanno una **nota** con il motivo. Il report
  `.diff.md` ha la legenda, le issue rosse e quelle a rischio.
- L'URL di Jira non ha più un valore predefinito: si imposta in `JIRA_GANTT_JIRA_URL` (file `.env`). Se manca, i
  comandi lo spiegano invece di fallire.
- La colonna «Chiave Jira» del `.gan` si chiama ora «ID Jira» (stesso contenuto, stesso id `tpc0`). I `.gan` già
  generati restano validi: il vecchio nome si riconosce ancora in lettura.

### Corretto

- Ricerca per chiave su Jira Data Center: nella `POST /rest/api/2/search` Data Center accetta `validateQuery` solo come
  booleano; si invia `false` invece di `"warn"`, che dava errore 400.
