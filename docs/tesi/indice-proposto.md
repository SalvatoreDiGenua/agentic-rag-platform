# Proposta di indice della tesi

Proposta basata sul codice e sui PDF esaminati il 17 novembre 2026. Le voci sperimentali descrivono misure da produrre o consolidare: non attestano risultati già ottenuti.

## Titolo proposto

**Progettazione, implementazione e valutazione sperimentale di una piattaforma Agentic RAG con retrieval vettoriale, a grafo e ibrido**

Il titolo originale può essere mantenuto. L'aggiunta di "valutazione sperimentale" rende esplicito l'obiettivo; il sottotitolo può richiamare ontologie di dominio e tracciabilità delle evidenze.

## Introduzione

- Problema della consultazione di raccolte documentali e motivazioni.
- Obiettivi e perimetro del lavoro.
- Domande di ricerca e contributi della tesi.
- Sintesi del metodo sperimentale.
- Struttura dell'elaborato.

## Capitolo 1 - Retrieval-Augmented Generation: fondamenti, applicazioni e implementazione

1.1 Large Language Model, conoscenza parametrica e limiti nella consultazione documentale.

1.2 Il paradigma RAG: recupero delle evidenze e generazione condizionata.

1.3 Applicazioni: question answering documentale, assistenti aziendali, manuali tecnici e consultazione di corpus specialistici.

1.4 RAG, ricerca tradizionale, fine-tuning e contesto lungo: obiettivi e differenze.

1.5 La pipeline di indicizzazione: estrazione, normalizzazione, metadati e chunking.

1.6 Embedding, similarità semantica, vector store e ricerca approssimata.

1.7 Recupero top-k, soglie, reranking e costruzione del contesto.

1.8 Chunking gerarchico e recupero del contesto padre.

1.9 Limiti: evidenze incomplete, risposte prive di supporto e difficoltà delle domande relazionali.

**Obiettivo del capitolo:** il lettore comprende che cos'è un RAG, dove si applica e quali passaggi servono a implementarlo. Il progetto concreto verrà introdotto dopo queste basi.

## Capitolo 2 - Rappresentazione semantica della conoscenza e GraphRAG

2.1 Dal testo alla conoscenza strutturata: entità, relazioni e identificazione.

2.2 RDF: triple, identificatori e serializzazione Turtle.

2.3 RDFS e OWL: classi, proprietà, gerarchie e semantica.

2.4 Knowledge Graph, interrogazioni SPARQL e provenienza documentale.

2.5 Ontologie generiche e di dominio; schema, istanze e versionamento.

2.6 Fatti asseriti, inferenza OWL-RL e limiti della validazione.

2.7 GraphRAG basato su entity-relation retrieval e attraversamento multi-hop.

2.8 Architetture basate su comunità e sintesi globali: confronto con la letteratura.

2.9 Hybrid GraphRAG e fusione dei ranking mediante RRF.

2.10 Benefici attesi, costi, limiti e condizioni di applicabilità.

**Delimitazione:** il prototipo implementa recupero su entità/relazioni e fusione ibrida. La sezione sulle comunità descrive un'altra famiglia di architetture, non una funzionalità sviluppata.

## Capitolo 3 - Agentic RAG e affidabilità delle risposte

3.1 Dalla pipeline RAG statica al ciclo agentico: stato, decisioni e strumenti.

3.2 Selezione del contesto documentale e gestione delle ambiguità.

3.3 Comprensione della domanda, riformulazione conversazionale ed entity linking.

3.4 Strategie di ricerca successive e recupero correttivo delle evidenze.

3.5 Valutazione della pertinenza e della copertura della domanda.

3.6 Grounding delle risposte e attribuzione delle affermazioni alle fonti.

3.7 Revisione, risposta parziale, astensione e indisponibilità della verifica.

3.8 Budget di esecuzione, timeout e condizioni di arresto.

3.9 Orchestrazione a stati e orchestrazione mediante tool calling: LangGraph e LangChain.

3.10 Limiti dei giudici LLM e distinzione fra tracciabilità, supporto e correttezza.

**Obiettivo del capitolo:** motivare il termine "agentico" attraverso il comportamento del sistema. L'uso di un framework non è, da solo, la definizione di un agente né di un sistema multi-agente.

## Capitolo 4 - Progettazione e implementazione di Agentic RAG Platform

4.1 Obiettivi, scenari d'uso e requisiti funzionali e non funzionali.

4.2 Architettura generale: frontend Angular, API FastAPI, PostgreSQL/pgvector, worker e gateway LLM.

4.3 Modello dei dati: documenti, pagine, chunk, conversazioni, raccolte e snapshot del grafo.

4.4 Ingestione dei PDF: estrazione, chunking gerarchico, embedding in batch e riferimenti alla fonte.

4.5 Ingestione asincrona: avanzamento, annullamento, retry, lease e recupero da interruzioni.

4.6 Raccolte documentali, metadati automatici e routing iniziale della conversazione.

4.7 Ontologie di dominio: generazione, modifica, approvazione umana, versionamento e reindicizzazione.

4.8 Costruzione del KG: estrazione strutturata, verifica delle citazioni, identità delle entità e provenienza.

4.9 Implementazione del retrieval vettoriale, a grafo e ibrido; fallback e modalità effettiva.

4.10 Implementazione dei due percorsi agentici e della comprensione opzionale della domanda.

4.11 Verifica, attribuzione delle evidenze, risposte parziali e stati di validazione.

4.12 Esperienza d'uso: chat, cronologia, attività degli strumenti, citazioni e consultazione del PDF.

4.13 Ispezione della conoscenza: editor ontologico, mappa del grafo e visualizzazione degli embedding.

4.14 Distribuzione Docker, configurazione, autenticazione e limiti operativi del prototipo.

**Indicazione di scrittura:** raggruppare queste voci in sottosezioni se il capitolo diventa troppo frammentato. Per ogni decisione spiegare problema, alternativa scelta, conseguenza e verifica; spostare dettagli di endpoint e componenti in appendice.

## Capitolo 5 - Metodologia e valutazione sperimentale

5.1 Domande di ricerca, ipotesi operative e criteri di confronto.

5.2 Ambiente sperimentale, versioni, modelli, hardware e parametri fissati.

5.3 Corpus sintetico e reale; costruzione, annotazione e separazione dei dataset.

5.4 Categorie di domanda: fattuali, multi-documento, multi-hop, relazionali, condizioni/eccezioni e assenza di evidenze.

5.5 Disegno sperimentale: Vector, Graph/Hybrid con ontologia generica e Graph/Hybrid con ontologia di dominio.

5.6 Valutazione del retrieval: Precision@k, Recall@k e completezza delle evidenze.

5.7 Valutazione del sistema completo: qualità delle risposte, citazioni, verifica e astensione.

5.8 Qualità dell'ontologia e delle relazioni estratte: confronto strutturale e verifica semantica su un campione.

5.9 Latenza, indicizzazione, token, costi stimati e comportamento dei fallback.

5.10 Ablation study selezionati: planner, reranking, profondità del grafo; eventuale confronto separato degli agenti.

5.11 Risultati per categoria, variabilità, intervalli di incertezza e confronto appaiato.

5.12 Analisi degli errori e casi di studio dalle domande alle fonti.

5.13 Discussione rispetto alle domande di ricerca e minacce alla validità.

**Priorità:** prima completare il confronto principale e l'analisi degli errori, poi aggiungere le ablazioni compatibili con tempi e risorse. Le analisi semantiche, le ripetizioni e gli intervalli di incertezza richiedono lavoro ulteriore rispetto al runner attuale.

## Capitolo 6 - Conclusioni

6.1 Sintesi dei contributi e dei risultati effettivamente misurati.

6.2 Risposte alle domande di ricerca.

6.3 Compromessi fra qualità, costo, affidabilità e complessità del sistema.

6.4 Limiti e sviluppi futuri.

## Bibliografia e appendici

- A. Matrice delle funzionalità e dei requisiti con riferimenti ai componenti.
- B. Schemi dei dati, ontologia generica ed esempi di ontologie di dominio.
- C. Prompt e parametri delle configurazioni sperimentali, senza segreti.
- D. Protocollo di annotazione, domande del benchmark e rubriche di valutazione.
- E. Istruzioni di riproduzione, versioni, hash dei corpus e tabelle complete dei risultati.
- F. Flussi applicativi e schermate delle funzionalità secondarie.

## Variante con modifiche minime all'indice a cinque capitoli

Se si preferisce conservare la struttura originale:

1. Ampliare il capitolo 1 e rinominarlo "Fondamenti del RAG e rappresentazione della conoscenza", iniziando da applicazioni e pipeline RAG.
2. Rinominare il capitolo 2 "GraphRAG e Agentic RAG", aggiungendo comprensione della domanda, strategie correttive e verifica.
3. Rinominare il capitolo 3 "Progettazione e implementazione del prototipo", includendo raccolte, ciclo di vita ontologico, ingestione asincrona e interfaccia di ispezione.
4. Dedicare il capitolo 4 esclusivamente alla valutazione sperimentale, aggiungendo confronto ontologico, ablazioni, errori e minacce alla validità.
5. Mantenere le conclusioni, anticipando nell'introduzione le domande di ricerca cui rispondere.

La versione a sei capitoli rende più leggibile la progressione dai fondamenti al contributo sperimentale. La versione a cinque è praticabile se l'elaborato deve essere breve; la lunghezza e il livello di dettaglio vanno concordati con il relatore.
