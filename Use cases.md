Dei seguenti use cases, fammi un'analisi funzionale per capire al meglio come gestire Jira attraverso l'applicazione GanttProject, senza perdersi aggiornamenti o sovrascrivere dati importanti.

L'obiettivo è quello di usare GanttProject per gestire al meglio, tramite timeline, i vari task JIRA e dare una visione corretta degli avanzamenti dei progetti e una visione chiara ai progetti manager e agli sviluppatori.

Se hai bisogno fammi delle ulteriori domande per definire meglio il dominio.
Suggerisci altri use cases.

# Importazione degli aggiornamenti da JIRA
Come utente dell'applicativo, devo portare importare gli aggiornamenti fatti in JIRA senza perdere le informazioni importanti.

Prima dell'importazione, crea una nuova versione del file e lavora sulla nuova versione e crea uno stato dell'arte. La nuova versione del file, cioè un nuovo file, mi consentirà di fare il rollback per cominciare il processo da capo.


Prima dell'importazione controlla se sono stati esportati i dati dal .gan a JIRA, se mai controllando qualche dato sul file .gan. Se non sono stati esportati, pensa a una strategia di merge di informazioni.

Fai un'analisi su quali campi dovrebbero cambiare e quali stati fanno cambiare la data di fine dell'attività. Per i ticket JIRA e storie, lo sviluppatore ha portato sull'ambiente DEV per il testing quando lo stato è in UNDER_REVIEW e il tester ha finito di testare approvando la storia con lo stato APPROVED; quando la storia è in produzione lo stato è in RELEASED. Fai un'analisi di come gestire il tempo da APPROVED e RELEASED, perchè a noi serve un focus fino a APPROVED per capire che cosa è pronto, mentre lo stato RELEASED può essere messo anche dopo molti mesi.

Ogni volta che fai un'importazione, controlla se ci sono delle nuove storie o sotto task controllando gli ID Jira o le JQL.

Quando la storia ha un flag rosso, cerca di segnarlo e aggiungi il commento nella nota, se il flag rosso è stato rimosso, togli anche dalle note il commento. Tieni le note come uno strumento per segnare i problemi e gli impedimenti da gestire, oltre a dare informazioni importanti.

è possibile gestire la sospensione delle attività, se mai spezzando la riga sulle barre?

Hai qualche domanda o dubbio da rispondere prima dell'implementazione?


# Esportazione nuovi dati in JIRA
Come utente dell'applicativo, devo porter portare gli aggiornamenti fatti sul .gan in JIRA, segnando che è stata fatta l'esportazione di quella versione del .gan e la data di esportazione. 

Fai l'analisi dei campi che possiamo esportare, dando focus alle date e alle stime e alle traslazioni dei task nel tempo, aggiustando di conseguenza percentuali di completamento e stime. 


# Gestire l'insieme dei ticket JIRA all'interno dello stream creato
Devo avere la possibilità di aggiungere o eliminare JIRA ticket o JQL all'interno dello stream creato. 

Dimmi il file all'interno della cartella dello stream dove l'applicazione legge ogni volta i ticket e permettimi di modificarlo e inserire o nuovi ID JIRA o nuove JQL, avendo un'insieme di ID JIRA e JQL.

Hai qualche domanda o dubbio da rispondere prima dell'implementazione?