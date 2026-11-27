# Note sull'introduzione

## Piano del 27 novembre 2026

Revisione dell'introduzione Word esistente e creazione della sorgente `introduzione.md`. Modalità `revised_existing` per i passaggi ripresi; integrazioni richieste dall'autore per domande di ricerca, corpus e stato della valutazione. Il workflow 2.0.0 governa l'incarico; il workflow 1.6.0 è consultato come riferimento storico. I percorsi effettivi sono `docs/tesi/indice/indice.md` e `docs/tesi/introduzione/`, dopo lo spostamento dei file eseguito dall'autore.

La progressione prevista comprende il problema della consultazione documentale, il recupero e i suoi limiti, l'uso del grafo, gli obiettivi implementativi, le domande di ricerca e il metodo, infine la struttura dei sei capitoli. Il titolo generale della tesi resta nell'indice: il documento introduttivo comincia da "Introduzione".

Conservare le spiegazioni ancora pertinenti dell'introduzione precedente. Aggiornare la descrizione della sperimentazione: il corpus AI Act e le annotazioni sono disponibili; il confronto appaiato sulle cinque configurazioni e sulle risposte è pianificato. La prova manuale sull'articolo 53 riguarda un attraversamento predisposto, non dimostra un vantaggio generale sul recupero vettoriale. L'inferenza e le sintesi di comunità non vanno confuse con il recupero locale implementato.

Il Word precedente e la sua estrazione sono preservati in `audit/2026-11-27/`. Conservare anche il diff e gli hash. Il Markdown diventa la sorgente del DOCX allineato.

Skill selezionate: `umanizza-italiano` e relativo elenco completo dei segni, `docx`, `documents`. Revisione contestuale della precisione e della prosa in italiano; nessuna ricerca di punteggi di detection e nessuna doppia traduzione. Nessun campione autonomamente attestato della voce dell'autore: adottato registro accademico sobrio, coerente con terminologia e notazione dei capitoli. Le altre skill editoriali, i servizi di pulizia e i detector del workflow non sono attivati in catena.

Controllo S15 circoscritto alla coerenza dell'introduzione con i sei capitoli. La revisione completa delle fonti e della bibliografia dell'intera tesi resta fuori da questo incarico.

## Esito della revisione

Riviste cinque sezioni narrative, compresa l'apertura senza sottotitolo, e la bibliografia. Ripresi il problema documentale e i quattro riferimenti dell'introduzione precedente. Ridotti i dettagli implementativi che trovano spiegazione nel capitolo 4; aggiunte le domande di ricerca e aggiornato il metodo al corpus e al dataset dei capitoli 5–6. Rimosso il titolo generale della tesi dall'apertura del documento, perché già collocato nell'indice.

Il controllo con `umanizza-italiano` ha riguardato i 18 paragrafi narrativi: precisione del soggetto, verbi, ripetizioni e raccordi; eliminate le formulazioni generiche e le anticipazioni non sostenute di risultati. La ripetizione "prima/seconda/terza domanda" enumera le tre effettive domande del protocollo. Gli elenchi di categorie e dimensioni di valutazione descrivono i dati e non sono variati per ragioni stilistiche. I termini di dominio sono rimasti stabili. La verifica non attribuisce un'origine umana al testo e non produce punteggi.

Riscontrati nel codice la fusione RRF (`backend/app/services/retrieval.py`), l'attraversamento su uno o due hop (`backend/app/knowledge_graph/graph_retrieval.py`), l'approvazione con reindicizzazione (`backend/app/services/collection.py`) e gli stati del controllo (`backend/app/agents/context.py`). Per i restanti dettagli generali si è verificata la coerenza con i capitoli 3–4; non è stato eseguito un nuovo test end-to-end dell'applicazione.

Verificati direttamente hash e numero di pagine degli otto PDF del manifest, e la ripartizione 6/6/24 dei quesiti nelle sei categorie. Il controllo non rivalida la sufficienza semantica delle annotazioni. Il rapporto storico `capitolo-05/audit/dataset-qa.json`, richiamato dal README del dataset, non è presente: non è stato trattato come evidenza consultata. La prova manuale sull'articolo 53 è riferita a quanto documentato nel capitolo 4, senza rieseguirla.

Le quattro fonti bibliografiche sono state riaperte: per Lewis et al. e Edge et al. sono stati consultati abstract e metadati arXiv, senza dichiarare lettura integrale dei paper in questo incarico. Per RDF e OWL sono stati consultati i primer W3C. La numerazione dei riferimenti resta locale all'introduzione.

## Verifica documentale

Sorgente e DOCX coincidono nei 28 blocchi, comprendenti titoli, 18 paragrafi narrativi e quattro voci bibliografiche. Tutti i collegamenti richiesti sono attivi. Applicata la tipografia del profilo: A4, margini di 2,5 cm, Times New Roman 12 pt nel corpo, interlinea 1,35, titolo 17 pt, sezioni 14 pt e bibliografia 11 pt. Rimossi dai caratteri dei titoli i riferimenti al tema ereditati dal vecchio documento che prevalevano sul font esplicito.

`render_docx.py` non ha trovato `soffice.exe`; usata l'esportazione PDF di Microsoft Word in background e la rasterizzazione con il Poppler bundled. Ispezionate tutte e quattro le pagine del file finale. Il PDF incorpora esclusivamente Times New Roman nelle varianti normale, corsivo e grassetto. Numerazione automatica in basso; nessun titolo isolato, riga troncata o glifo mancante osservato. Copia precedente, diff, render e hash sono conservati in `audit/2026-11-27/`.

Il testo è pronto per la lettura dell'autore. Il confronto sperimentale principale resta pianificato, come nei capitoli 5–6; non è stata attribuita approvazione scientifica dell'autore o del relatore.
