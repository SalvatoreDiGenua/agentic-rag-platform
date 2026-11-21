# Audit delle prestazioni dell’ingestion documentale

21 novembre 2026 · `agentic-rag-platform`

Il primo obiettivo è ridurre il tempo che intercorre tra l'accettazione dell'upload e la disponibilità dei vettori. La disponibilità del grafo ha una coda e un costo propri. Le misure usano il checkout corrente, compreso l'indice GIN introdotto nel lavoro sul retrieval.

## Flusso e limiti attuali

1. **Accettazione.** `POST /ingestion/jobs` legge il batch limitato, controlla il formato e accoda ogni file in una transazione. Una chiave ripetuta verifica hash, nome e collezione e restituisce il job corrispondente. L'ammissione serializza il controllo globale su numero di job e byte trattenuti. Il batch può contenere fino a 10 PDF, 20 MiB per file e 50 MiB complessivi. [Route](../../backend/app/api/ingestion.py#L65) · [Repository](../../backend/app/repositories/ingestion.py#L82)
2. **Attesa.** L'upload rende durevole il job. Il processo periodico Procrastinate riconcilia la coda ogni due secondi e il worker applica i lock di esecuzione. Il default consente una sola ingestion attiva. Le attività di collezione condividono la coda di esecuzione, che ha concorrenza 2. La schermata Documenti aggiorna lo stato ogni cinque secondi. Attesa in coda, lavoro del worker e ritardo di visualizzazione vanno registrati a parte. [Dispatcher](../../backend/app/jobs.py#L54) · [Worker](../../backend/app/jobs.py#L206) · [Polling](../../frontend/src/app/features/documents/documents.ts#L151)
3. **Preparazione.** Il worker estrae con pypdf, mantiene i numeri fisici delle pagine, ricompone passaggi tra pagine e crea chunk gerarchici con span originali. Embeddizza solo le foglie con il modello FastEmbed. Il batch predefinito è 16. Durante l'elaborazione il worker apre transazioni brevi per lease e avanzamento. [Processor](../../backend/app/services/ingestion.py#L34) · [PDF](../../backend/app/services/pdf_extractor.py#L14) · [Chunking](../../backend/app/services/chunking.py#L93)
4. **Pubblicazione.** Il worker valida gli span, scrive PDF, pagine e chunk in una transazione e porta il job a `ready`. La transazione aggiorna gli indici HNSW e GIN e libera la sorgente del job. Gli upload con grafo automatico possono riaccodare la reindicizzazione della collezione. [Pubblicazione](../../backend/app/repositories/ingestion.py#L415) · [Scrittura](../../backend/app/repositories/document/postgres.py#L67) · [Job di collezione](../../backend/app/services/collection.py#L68)

`POST /documents`, `/documents/bulk` e i percorsi chat che accettano PDF usano anche un percorso sincrono. Una modifica al worker copre il flusso della schermata Documenti. Gli altri punti d'ingresso richiedono una verifica dedicata prima di una convergenza di contratto. [Upload sincrono](../../backend/app/api/documents.py#L102) · [Servizio documenti](../../backend/app/services/document.py#L42)

## Profilo su PDF reali

Tre PDF del repository, ciascuno eseguito una volta attraverso il vero `IngestionJobRunner`. Il container Linux ha usato quattro CPU disponibili, ONNX con due thread, Python 3.13, modello multilingual MPNet dalla cache e PostgreSQL 18/pgvector temporaneo. Ho chiamato il worker direttamente dopo l'ammissione, quindi i tempi escludono HTTP, coda e polling del browser. La collezione era manuale e il grafo automatico disabilitato. Il primo documento include inizializzazione di tokenizer e modello. Le durate di fase includono i controlli di avanzamento relativi.

| PDF | Pagine | Foglie | Estrazione | Chunking | Embedding | Pubblicazione | Worker |
|---|---:|---:|---:|---:|---:|---:|---:|
| Bitcoin | 9 | 37 | 1,31 s | 1,35 s | 11,60 s | 0,24 s | 14,55 s |
| Attention Is All You Need | 15 | 79 | 0,52 s | 0,25 s | 16,92 s | 0,19 s | 17,92 s |
| Regolamento AI Act | 144 | 1.231 | 14,23 s | 3,62 s | 279,40 s | 3,01 s | 300,29 s |

- **Embedding.** Tra l'80% e il 94% del tempo del worker. Sul regolamento è il 93%. Durante il job lungo la memoria del container era circa 2,44 GiB in una rilevazione puntuale. Su 1.347 foglie c'era un solo testo esattamente ripetuto. Con questo campione, una cache degli embedding per testo identico avrebbe risparmiato una sola inferenza.
- **Avanzamento.** Sul regolamento lungo il worker ha eseguito 377 controlli di validità del job e 370 aggiornamenti di fase, per 2,68 s complessivi, oltre a 10 heartbeat. In un microbenchmark PostgreSQL di 200 aggiornamenti, la mediana è scesa da 1,009 s a 0,723 s usando il solo UPDATE con fence. Il 28% riguarda il costo di quel percorso. Sul job lungo il peso complessivo di controllo e aggiornamento resta inferiore all'1%.
- **Parser e database.** Le 168 pagine dei tre PDF hanno usato `layout` senza doppia estrazione. Il WAL dall'ammissione a `ready` è stato circa 0,86, 5,83 e 24,44 MiB. Sono incrementi del cluster isolato, comprensivi di più tabelle e indici. Per stimare il contributo di HNSW, GIN o della copia PDF servono esecuzioni controllate con un fattore variato per volta.

Sono misure di profilo. Per p95 e capacità sotto carico servono più ripetizioni, upload simultanei e un campione di produzione.

### Confronto di batch e thread

Ho usato le stesse 64 foglie distribuite lungo il regolamento, a modello caldo. Le lunghezze dopo la tokenizzazione e prima del padding erano 25–194 token, mediana 148. Il container vedeva otto CPU nell'affinità, con una quota di quattro. In modalità automatica il codice lascia la scelta dei thread al runtime ONNX, come nel backend attuale. Ogni riga riporta un passaggio. Le prove a 2 thread sono state eseguite prima del confronto con la modalità automatica.

| Thread ONNX | Batch | Ordine | Tempo |
|---|---:|---|---:|
| Automatico | 16 | Documento | 13,67 s |
| 4 | 16 | Documento | 10,91 s |
| 4 | 32 | Documento | 9,80 s |
| 4 | 32 | Lunghezza effettiva in token | 9,18 s |
| 2 | 16 | Documento | 14,85 s |
| 2 | 32 | Documento | 16,38 s |
| 2 | 64 | Documento | 17,63 s |

Con quattro thread e lo stesso batch del backend ho misurato un tempo inferiore del 20%. Combinando quattro thread, batch 32 e raggruppamento per lunghezza, il tempo del campione è stato inferiore del 33% alla modalità automatica. Ho riassociato i vettori alle foglie originali e misurato una differenza assoluta massima pari a zero. Il solo braccio con quattro thread e batch 16 è comparso in entrambe le sessioni, con 9,88 e 10,91 s. Il risultato individua una configurazione da provare sotto carico. La variabilità e la singola misura per braccio non consentono di attribuire con precisione il contributo di ciascun parametro.

## Priorità emerse dal codice

| Priorità | Intervento | Verifica di riuscita |
|---|---|---|
| 1 | Rendere configurabili i thread ONNX sul worker. Ripetere il confronto tra automatico e quattro thread a batch 16, con uno e due job in parallelo. Provare batch 32 e raggruppamento per lunghezza dopo aver scelto il limite dei thread. Ricollocare ogni vettore sul chunk originale. | Foglie/s, p95 per job, RSS e latenza di annullamento per batch. Stessi ID e span, stessa dimensione e risultati di retrieval equivalenti. |
| 2 | Eliminare il `SELECT` che precede ogni `UPDATE` di avanzamento. L'UPDATE controlla già ID, revisione, token, stato, scadenza e collezione. Aggregare gli aggiornamenti intermedi per fase e intervallo temporale dopo aver verificato il comportamento con revoca del lease. | SQL e WAL per job, tempo di annullamento, scadenza del lease, stato terminale e primi/ultimi aggiornamenti visibili. |
| 3 | Misurare il servizio sotto upload simultanei. Valutare un risveglio del dispatcher dopo il commit con la riconciliazione periodica come recupero. Provare due slot di ingestion prima di cambiare il default. Il modello è una cache di processo, quindi due prime richieste concomitanti meritano una verifica del caricamento e della memoria. | p50/p95 di attesa, throughput di più documenti, ritardo dei job RDF, memoria al primo caricamento e latenza della chat in parallelo. |
| 4 | Ridurre il lavoro a valle per upload ravvicinati. `stage_upload` ruota la revisione e revoca il lease del job precedente a ogni pubblicazione. Provare un breve accorpamento per collezione e riuso dei checkpoint validi per la versione attiva. | Tempo da vettori pronti a grafo pronto, chiamate al modello, lavoro revocato e copertura delle fonti dopo un batch. |
| 5 | Profilare pubblicazione e I/O prima di cambiare la persistenza. `publish` rilegge la riga del job, `insert` aggiorna il modello documento prima di tornare e il PDF compare sia nella sorgente temporanea sia nella tabella documenti. Valutare proiezioni di sole colonne e percorsi in cui il chiamante non usa il documento riletto. | Durata della transazione e dei lock, byte letti e WAL, rollback, vincoli e replay. Un cambio a `COPY` o allo storage del PDF va confrontato solo dopo queste misure. |

Il cleanup viene eseguito sia all'inizio di ogni lavoro sia dalla riconciliazione periodica. È un candidato secondario per ridurre round trip su tanti PDF piccoli. La rimozione dal worker va provata con ripartenza, coda piena e scadenza delle sorgenti. [Cleanup](../../backend/app/repositories/ingestion.py#L458) · [Chiamate](../../backend/app/services/ingestion.py#L106)

L'endpoint copia in memoria tutto il batch da `UploadFile` prima di ammettere il primo file. Il limite di 50 MiB vale per richiesta. Per upload concorrenti, misurare RSS e tempo al `202` con batch grandi. Se crescono, mantenere la validazione preliminare dei limiti e leggere un file per volta dallo spool durante l'ammissione, verificando replay e risposta per file. [Route](../../backend/app/api/ingestion.py#L72)

Il parser può eseguire sia `layout` sia l'estrazione normale sulla stessa pagina, per impaginazioni con colonne o quando l'output è vuoto. Prima di ritoccare la scelta, confrontare ordine di lettura, tabelle, pagine ruotate, PDF scansionati e corrispondenza delle citazioni. Il repository ha già un banco Docling con questi controlli. Ha senso provare un percorso selettivo su PDF problematici quando i dati mostrano che serve. [Fallback pypdf](../../backend/app/services/pdf_extractor.py#L14) · [Banco Docling](../../backend/benchmarks/docling_adoption.py#L22)

Ho eseguito 33 test su Python 3.13/Linux per upload, worker, parser, limiti dei token, chunking gerarchico e criteri del banco Docling. Per il confronto da HTTP a vettori pronti è disponibile il driver di ingestion del corpus. [Benchmark end-to-end](../../backend/benchmarks/ingestion_usability.py)

## Cosa si ricava dai sei repository

| Fonte | Implicazione per questo backend |
|---|---|
| Microsoft AI Agents for Beginners | Le lezioni su RAG e produzione motivano telemetria per fase e diagnosi da sorgente a risposta. Il worker beneficia di misure separate su attesa, parsing, embedding e pubblicazione. [RAG](https://github.com/microsoft/ai-agents-for-beginners/blob/main/05-agentic-rag/README.md) · [Produzione](https://github.com/microsoft/ai-agents-for-beginners/blob/main/10-ai-agents-production/README.md) |
| x1xhlol/system-prompts-and-models-of-ai-tools | Le definizioni di strumenti suggeriscono istruzioni stabili e input ben delimitati. Si applica alla fase KG con output strutturato, già presente nel progetto. L'estrazione PDF e il chunking sono passaggi deterministici. [Repository](https://github.com/x1xhlol/system-prompts-and-models-of-ai-tools) |
| Avik-Jain/100-Days-Of-ML-Code | La parte su campionamento e valutazione suggerisce prove per dimensione, lingua e tipo di PDF con gli stessi documenti tra i bracci. Una media su soli PDF brevi maschera il costo delle collezioni lunghe. [Valutazione](https://github.com/Avik-Jain/100-Days-Of-ML-Code#naive-bayes-classifier-and-black-box-machine-learning--day-15) |
| peteryxu/Shubham-awesome-llm-apps | Gli esempi Chat with PDF e hybrid search collegano la qualità del testo importato a entrambe le graduatorie. Controllare quote, sigle e confini dei chunk prima di usare la sola velocità come criterio. Alcuni esempi rimandano allo stesso catalogo Shubhamsaboo. [Catalogo](https://github.com/peteryxu/Shubham-awesome-llm-apps#rag-retrieval-augmented-generation) |
| Shubhamsaboo/awesome-llm-apps | Il caso di diagnosi RAG distingue perdita in ingestione, segmentazione, ricerca e risposta. I test su marcatori PDF e span già presenti sono la base per una prova parser o chunker. [Diagnostica](https://raw.githubusercontent.com/Shubhamsaboo/awesome-llm-apps/main/rag_tutorials/rag_failure_diagnostics_clinic/README.md) |
| owainlewis/awesome-artificial-intelligence | L'indice rimanda a guide su workflow prevedibili, misure e strumenti. L'applicazione qui è mantenere i passaggi deterministici nel worker e misurare separatamente il costo delle chiamate del grafo. [Catalogo](https://github.com/owainlewis/awesome-artificial-intelligence#build-ai-systems) · [Guida Anthropic](https://www.anthropic.com/engineering/building-effective-agents) |
