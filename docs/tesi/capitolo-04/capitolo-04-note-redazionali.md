# Note redazionali del capitolo 4

La bozza segue le sezioni 4.1–4.14 dell’indice corrente e il workflow 2.0 in modalità `writing_and_revision`. I capitoli 1–3 introducono rispettivamente la pipeline documentale, la rappresentazione semantica e il controllo agentico. Il capitolo 4 descrive come questi meccanismi sono realizzati nel prototipo. Il caso AI Act è concentrato sulle decisioni di modellazione utili al recupero. Le ipotesi comparative e le metriche sono riservate al capitolo 5.

## Traccia di scrittura e controlli

| Sezioni | Compito | Riscontro |
| --- | --- | --- |
| 4.1–4.3 | Definire i casi d’uso e seguire i legami fra componenti e dati. | Compose, modelli persistenti, dipendenze di perimetro e contratto della chat. |
| 4.4–4.6 | Descrivere il passaggio da caricamento a documento disponibile e la selezione del perimetro. | Estrattore, chunker, processore, repository dei lavori, dispatch e servizio di routing. |
| 4.7–4.8 | Rendere concreti schema, istanze e provenienza. | Schema attivo verificato, fonti primarie del corpus, schema illustrativo e prova offline. |
| 4.9–4.11 | Spiegare esecuzione, ripieghi, copertura e attribuzione. | Servizi di retrieval e validazione, percorsi LangChain/LangGraph, test mirati. |
| 4.12–4.14 | Ricondurre viste, attività e distribuzione ai contratti effettivi. | Endpoint NDJSON, frontend Angular, autenticazione, Compose e riscontro di salute. |

Per ogni sezione sono stati controllati contenuto, fonte e terminologia. Il [registro delle evidenze](capitolo-04-evidenze.json) associa le affermazioni alla base Git, a simboli, a pagine PDF o a riscontri di esecuzione. Lo schema nella tabella 4.2 è una decisione redazionale proposta per chiarire i rimandi documentali. Le classi e i predicati della proposta corrispondono alle forme ammesse da `OntologySchema`. I titoli numerati, le tabelle, i due schemi e i rinvii ai capitoli precedenti sono stati controllati sul Markdown.

## Riscontri di esecuzione

- `docker compose ps` ha mostrato frontend, backend, database e worker in esecuzione. `GET /health` ha restituito HTTP 200 con controlli positivi di API e database. L’endpoint della raccolta ha risposto HTTP 401 senza sessione. L’osservazione della raccolta è stata effettuata con letture PostgreSQL circoscritte all’UUID `3cdb3304-7835-4220-aa03-e3d08432f487`. Entrambi gli stati di elaborazione, ontologia e reindicizzazione, risultavano `ready`. La versione attiva era la 2, identificata da `5b2738d2-39ae-45b4-b524-eac4200be39a`. Lo stesso identificatore compariva negli otto snapshot dei documenti. Il controllo aggregato usa `collections`, `collection_ontologies`, `documents` e `document_knowledge_graphs`.
- Le verifiche mirate hanno passato **200 test**. Esecuzione da `backend/` con `python -B -m pytest -q -p no:cacheprovider tests/test_hierarchical_chunking.py tests/test_ingestion.py tests/test_collections.py tests/test_collection_routing.py tests/test_domain_ontology_graph.py tests/test_graph_retrieval.py tests/test_retrieval_service.py tests/test_query_understanding.py tests/test_langgraph_rag.py tests/test_grounding_guard.py tests/test_api_conversations.py tests/test_auth.py`. Pytest ha riportato 13 avvisi di deprecazione provenienti da LangSmith. Le prove erano mirate ai componenti e ai contratti API.
- La prova illustrativa ha riprodotto le sei classi e le quattro relazioni della tabella con `OntologySchema`, `DomainVocabulary` e `compile_ontology`, usando un identificatore di raccolta sintetico. Ha istanziato a mano due relazioni `richiamaArticolo` e due relazioni `trattaTema` da pagina PDF 2 del capitolo sulla trasparenza e pagina PDF 3 del capitolo sul diritto d’autore. Per il riscontro dei riferimenti ha usato la sottostringa `Article 53`. Per i temi ha usato le occorrenze di `transparency` e `copyright` nelle rispettive pagine. Documento, pagina e chunk hanno identificatori sintetici. `build_document_graph` ha registrato le asserzioni e gli intervalli.
- La funzione `search_evidence` è stata chiamata con l’URI dell’articolo 53 come seme esplicito. Con `hops=1` ha restituito i due intervalli dei rimandi. Con `hops=2` ha restituito quei due intervalli e quelli dei temi. La verifica ha confrontato gli identificatori di documento, pagina e chunk con l’insieme atteso. Il risultato riguarda l’attraversamento di un grafo predisposto in memoria. Estrazione automatica, entity linking della domanda, scelta della modalità, generazione e verifica della risposta richiedono riscontri distinti.

## Audit parziale e punti aperti

- Il §4.4 applica al codice il chunking gerarchico del §1.9. Le sezioni 4.7–4.9 usano le distinzioni fra schema e istanze, asserzione e inferenza, recupero relazionale e fusione dei ranking dei §§2.5–2.9. Le sezioni 4.10–4.11 applicano ai due percorsi le distinzioni del capitolo 3 fra rilevanza, copertura, supporto e stati di verifica.
- L’indice corrente governa titoli e numerazione. La verifica trasversale è parziale perché i capitoli 5–6 attendono la redazione. Bibliografia unificata e risultati comparativi restano da consolidare nell’elaborato assemblato.
- La versione dello schema, lo stato dei lavori e la compatibilità degli snapshot sono stati verificati nello stack locale. La versione 2 rilevata nella raccolta non è stata valutata con un campione annotato delle sue asserzioni. Restano da verificare i comportamenti di chat autenticata sul corpus e la qualità semantica delle relazioni estratte. Nessun risultato di chat è riportato nella bozza.
- Il riscontro sulle immagini Docker concerne la distribuzione in esecuzione. I dettagli dei componenti e dei contratti sono riferiti al sorgente locale. La corrispondenza integrale tra le immagini avviate e il commit sorgente non è stata verificata.
- La bozza in Markdown e Word è pronta per la revisione dell’autore.

Sono state applicate `superpowers:brainstorming` per la scelta del caso, `scientific-writing` per la stesura con riscontro documentale, `schema-exploration` per la ricognizione mirata dei dati e `superpowers:verification-before-completion` per il controllo finale degli artefatti. Sono state consultate le indicazioni di `superpowers:writing-plans` adattando la traccia al workflow della tesi. Le fasi opzionali di analisi e rimozione di marcatori e i servizi editoriali esterni non sono stati eseguiti.

## Esportazione e verifica DOCX

L’esportazione riprende la tipografia effettiva del capitolo 2 e le impostazioni del profilo di tesi. Il confronto con il Markdown ha verificato testo e ordine dei 71 paragrafi, 17 titoli gerarchici, 45 celle nelle due tabelle Word modificabili, due schemi testuali, quattro didascalie e i tre collegamenti ai PDF ufficiali. Il campo di numerazione è automatico e centrato nel piè di pagina.

Il renderer della skill Documents richiede `soffice.exe`. La verifica è stata eseguita in Microsoft Word, rasterizzando con PDFium tutte le 11 pagine per l’ispezione. La tabella 4.1 è stata mantenuta con la propria didascalia sulla stessa pagina. Le colonne della tabella 4.2 lasciano spazio agli identificatori senza spezzarli. Il [rapporto di verifica](audit/docx-qa.json) registra gli hash del Markdown e del DOCX finale.

Le figure 4.1 e 4.2 sono state convertite in diagrammi PNG nello stile del capitolo 2, con didascalie sotto le figure e testo alternativo. Il DOCX aggiornato è stato renderizzato in Microsoft Word e tutte le 12 pagine sono state ispezionate. Le figure e le rispettive didascalie sono alle pagine 2 e 7. Il confronto ha confermato la conservazione dei paragrafi, delle tabelle, dei collegamenti e delle didascalie.

## Applicazione delle correzioni approvate

Sono state applicate le 14 proposte esplicite del rapporto di revisione. Le precisazioni riguardano la compatibilità degli snapshot, la soglia di similarità e i ripieghi del retrieval, gli stati del grounding e gli intervalli di provenienza usati nell’estrazione. Gli altri interventi riducono le ripetizioni e chiariscono il testo.

Il confronto ha confermato la corrispondenza fra Markdown e DOCX, incluse le due immagini, le due tabelle e i tre URL ufficiali. Sono state controllate le 12 pagine renderizzate in Microsoft Word. Le figure e le didascalie sono alle pagine 2 e 7. Gli esiti sono registrati nel [rapporto di verifica](audit/docx-qa.json).

## Adozione delle riscritture Layer B

Su richiesta dell’autore sono state adottate le riscritture dei §§4.2, 4.5 e 4.12 dopo la correzione dei refusi e il ripristino dei termini tecnici alterati dal modello. I risultati del controllo MarkLLM registrati nell’audit Layer B riguardano le varianti automatiche. Il testo adottato è stato sincronizzato nel DOCX e controllato in Microsoft Word. Delle 12 pagine, le pagine 2, 4 e 10 sono state ispezionate dopo la modifica e le altre nove sono identiche al rendering precedente.
