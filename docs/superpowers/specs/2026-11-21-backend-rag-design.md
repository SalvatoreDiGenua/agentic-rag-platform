# Retrieval documentale, grafo e conversazioni

Analisi del backend di `agentic-rag-platform` al commit `3debf71`, 21 novembre 2026.

Il risultato atteso per chi usa la piattaforma è trovare anche passaggi con sigle e codici, poter verificare ogni premessa di una risposta che attraversa il grafo e continuare una conversazione senza dover ripetere il nome dell'entità a ogni domanda.

## Dove intervenire

- **Retrieval documentale.** `PostgresDocumentRepository.search` filtra per collezione e soglia coseno, quindi interroga pgvector. `RetrievalService.retrieve_mode` fonde i risultati vettoriali e quelli RDF con Reciprocal Rank Fusion. Manca una graduatoria lessicale per sigle, codici e termini rari. Il cross-encoder lavora sul ramo vettoriale prima della fusione, quindi in modalità ibrida non vede l'intero insieme di candidati. [Servizio](../../../backend/app/services/retrieval.py) · [Repository](../../../backend/app/repositories/document/postgres.py)
- **Knowledge graph.** Le relazioni RDF hanno fonti verificabili e il retrieval restituisce i chunk che le supportano. Il grafo viene caricato in memoria una volta per richiesta e il matching scorre le etichette ammissibili. Per una collezione basta un documento privo di snapshot della versione attiva per ottenere `graph_incompatible`. Questo rende costoso, e durante una reindicizzazione talvolta indisponibile, il ramo grafico. [Caricamento del corpus](../../../backend/app/knowledge_graph/repository.py) · [Ricerca sul grafo](../../../backend/app/knowledge_graph/graph_retrieval.py)
- **Costruzione del grafo e ontologia.** La proposta usa campioni da massimo 20 documenti con pagine iniziali, centrali e finali. Le citazioni eventualmente fornite sono verificate sul testo della collezione. Il campionamento può saltare un concetto raro, e una proposta può contenere elementi senza citazione. L'estrattore valida tipi, predicati e span e salva checkpoint per ID chunk. Due chunk con lo stesso input di estrazione possono ancora avviare due chiamate. [Campionamento](../../../backend/app/repositories/collection.py) · [Proposte](../../../backend/app/services/collection.py) · [Estrazione](../../../backend/app/knowledge_graph/extraction.py)
- **Conversazioni.** Il servizio passa all'agente una finestra di messaggi e al planner gli ultimi quattro messaggi precedenti. LangGraph riformula già in routing e può invocare un secondo modello per interpretare la ricerca. Entrambi i runtime usano la stessa policy di ricerca e hanno percorsi propri per orchestrare e verificare la risposta. La chat semplice usa il retrieval vettoriale diretto. [Conversazioni](../../../backend/app/services/conversation.py) · [Routing e workflow](../../../backend/app/agents/langgraph_rag.py) · [Policy di ricerca](../../../backend/app/agents/search_policy.py) · [Chat semplice](../../../backend/app/services/chat.py)

## Analisi delle sei fonti

### 1. microsoft/ai-agents-for-beginners

Le lezioni su Agentic RAG, context engineering e memoria trattano scelta dello strumento, ricerca iterativa, chiarimento, riduzione del contesto e separazione della memoria per durata. Il flusso locale ha già grading e recupero. T3 lo usa come base per limitare la seconda ricerca agli aspetti mancanti e fare una sola risoluzione dei riferimenti. Routing e valutazione dei passaggi hanno scopi distinti. I capitoli su produzione e affidabilità motivano misure per fase e limiti di esecuzione. [Corso](https://github.com/microsoft/ai-agents-for-beginners) · [Agentic RAG](https://github.com/microsoft/ai-agents-for-beginners/blob/main/05-agentic-rag/README.md) · [Context engineering](https://github.com/microsoft/ai-agents-for-beginners/blob/main/12-context-engineering/README.md) · [Memoria](https://github.com/microsoft/ai-agents-for-beginners/blob/main/13-agent-memory/README.md)

### 2. x1xhlol/system-prompts-and-models-of-ai-tools

La raccolta offre esempi di istruzioni e definizioni di strumenti, compresa una sezione open source. Serve come repertorio di strutture. Per T3 conviene dare a ogni prompt un compito verificabile, indicare quali campi sono istruzioni e quali sono dati, e specificare le condizioni di chiarimento e arresto. Autenticità e efficacia dei prompt raccolti richiederebbero verifiche separate. Il piano prevede prompt originali e controlli applicativi su scope, budget e provenienza. [Repository](https://github.com/x1xhlol/system-prompts-and-models-of-ai-tools) · [Raccolta open source](https://github.com/x1xhlol/system-prompts-and-models-of-ai-tools/tree/main/Open%20Source%20prompts)

### 3. Avik-Jain/100-Days-Of-ML-Code

Il diario ripassa valutazione, bias del campione, generalizzazione, validazione e tuning. Il progetto può applicare questi concetti confrontando gli stessi quesiti su corpora congelati e separando il set usato per scegliere parametri dal set finale. T0 misura anche i casi rari e senza risposta, che una media aggregata può nascondere. I classificatori del corso hanno applicazioni diverse da questo lavoro. [Diario del corso](https://github.com/Avik-Jain/100-Days-Of-ML-Code#naive-bayes-classifier-and-black-box-machine-learning--day-15)

### 4. peteryxu/Shubham-awesome-llm-apps

Il catalogo presenta RAG autonomo, ricerca ibrida lessicale e semantica, routing tra database, chat con PDF e memoria. Alcuni link puntano al repository Shubhamsaboo. I due cataloghi danno quindi esempi sovrapposti. La distinzione utile è fra scegliere **dove** cercare, responsabilità del router di collezione, e scegliere **come** ordinare i candidati, responsabilità del retrieval. T1 mantiene lo scope di collezione e combina più graduatorie nello stesso archivio. [Catalogo peteryxu](https://github.com/peteryxu/Shubham-awesome-llm-apps#rag-retrieval-augmented-generation) · [Ricerca ibrida locale](https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/rag_tutorials/local_hybrid_search_rag) · [Routing](https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/rag_tutorials/rag_database_routing)

### 5. Shubhamsaboo/awesome-llm-apps

I tutorial più pertinenti mostrano ricerca correttiva, risposte tipizzate con citazioni, diagnosi separata di ingestione/retrieval/generazione e risposte multi-hop con prove sugli archi. Il progetto dispone già di grounding strutturato e ricerca RDF. T0 aggiunge misure per stadio, T2 controlla le prove di ogni premessa e T3 conserva un solo tentativo correttivo quando manca evidenza. La ricerca web esterna degli esempi cambierebbe il contratto delle fonti documentali. [RAG correttivo](https://raw.githubusercontent.com/Shubhamsaboo/awesome-llm-apps/main/rag_tutorials/corrective_rag/README.md) · [Citazioni tipizzate](https://raw.githubusercontent.com/Shubhamsaboo/awesome-llm-apps/main/rag_tutorials/agentic_typed_rag_pydanticai/README.md) · [Diagnostica](https://raw.githubusercontent.com/Shubhamsaboo/awesome-llm-apps/main/rag_tutorials/rag_failure_diagnostics_clinic/README.md) · [KG con citazioni](https://raw.githubusercontent.com/Shubhamsaboo/awesome-llm-apps/main/rag_tutorials/knowledge_graph_rag_citations/README.md)

### 6. owainlewis/awesome-artificial-intelligence

È un indice di fonti primarie. RAG e ReAct aiutano a distinguere recupero dei dati e decisione di chiamare uno strumento. Le guide su agenti e contesto propongono workflow semplici, strumenti con contratti chiari e selezione delle informazioni per turno. Nel progetto questi concetti si traducono in riuso della telemetria e meno duplicazioni tra routing e comprensione. T0 e T3 precedono l'eventuale introduzione di strumenti di osservabilità aggiuntivi. [Catalogo](https://github.com/owainlewis/awesome-artificial-intelligence#build-ai-systems) · [RAG](https://arxiv.org/abs/2005.11401) · [ReAct](https://arxiv.org/abs/2210.03629) · [Building Effective Agents](https://www.anthropic.com/engineering/building-effective-agents) · [Context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)

## Architettura proposta

1. **Misurare lo stato attuale.** Riutilizzare i benchmark locali e tracciare ranking, fonti, astensione, latenza e chiamate. Per ogni modifica conservare una coppia di esecuzioni ripetibili con corpus, configurazione e domande identici.
2. **Aggiungere un canale lessicale in PostgreSQL.** Affiancarlo al vettoriale in un esperimento con pgvector e le collezioni esistenti. Fondere graduatorie deduplicate, applicare il cross-encoder una volta sul pool e confrontare il risultato sullo stesso dataset. Mantenere `graph` privo di dipendenze dai modelli vettoriali.
3. **Ridurre il lavoro del grafo e migliorare il campione dell'ontologia.** Misurare il costo del catalogo di etichette prima di aggiungere il riuso per richiesta. Verificare che ogni premessa multi-hop conservi la sua fonte fino alla composizione della risposta. Provare un campione più vario nel solo job ontologico e misurare se riusare estrazioni identiche riduce le chiamate durante la costruzione del KG. Conservare l'approvazione umana e il vincolo di versione attiva. Una futura modifica al caricamento dell'intero corpus si giustifica con misure di latenza e tasso di `corpus_limit` o `graph_incompatible`.
4. **Dare una sola interpretazione ai follow-up.** Mantenere distinti routing e interpretazione documentale, con un solo proprietario della riscrittura quando il planner è attivo. Passare uno storico limitato e separare i riferimenti conversazionali dalle fonti di prova. Persistenza e streaming devono produrre lo stesso esito e le stesse citazioni.

Ho scelto interventi incrementali nello stack esistente. Una patch limitata al ranking sarebbe più rapida, ma lascerebbe senza misure la copertura degli archi e il costo dei follow-up. Una nuova piattaforma di ricerca e un unico runtime richiederebbero migrazione degli indici e compatibilità per le conversazioni già persistite, prima di sapere quali colli di bottiglia contano di più. L'esperimento incrementale rende misurabili le differenze per componente.

Per il retrieval, il reranking dopo la fusione migliora l'ordine dei candidati già raccolti. La ricerca lessicale amplia anche l'insieme dei candidati, al costo di un indice e di una query. Un indice dedicato ai soli identificatori richiederebbe una regola di normalizzazione e coprirebbe meno query. T1 parte dal full-text e verifica gli identificatori reali prima di decidere se aggiungere quella struttura.

## Vincoli e decisioni

- Python 3.13, PostgreSQL/pgvector e grafo RDF restano lo stack di esecuzione. Il piano non richiede un nuovo servizio.
- I contratti pubblici e i valori `vector`, `graph` e `hybrid` mantengono il comportamento preesistente con impostazioni di default. Le modifiche che possono cambiare ranking, grafo o risposta partono come varianti sperimentali.
- Le query, gli ID delle entità, il caricamento delle pagine e la persistenza delle fonti restano circoscritti alla collezione e al turno. Sia le conversazioni preesistenti sia i documenti senza gerarchia di chunk restano supportati.
- Un alias può aiutare il matching. Una relazione recuperata o inferita richiede evidenze documentali verificabili per le sue premesse.
- L'approvazione dell'ontologia conserva la propria versione e precede la pubblicazione degli snapshot coerenti con quella versione.
- Le modifiche al frontend diventano necessarie se il contratto espone un nuovo canale o stato. In quel caso si rigenera il client OpenAPI e si riusa la vista esistente delle fonti. Per la fase sperimentale bastano benchmark e tracce del backend.

## Criteri di riuscita proposti

I valori seguenti sono soglie iniziali per il confronto e andranno registrati prima di esaminare il set finale. Per ogni gruppo primario, usare almeno dieci casi di verifica: identificatori, sinonimi, multi-hop, domande senza risposta e follow-up. Pubblicare numeratori, denominatori e risultati per caso. Basta un errore di scope, una citazione fuori fonte o una risposta documentale non supportata a una domanda senza risposta per bloccare il rollout.

| Area | Soglia proposta per il confronto |
|---|---|
| Recupero | +10 punti di Recall@10 sulle query con identificatori o termini rari e calo complessivo di Recall@10 ≤ 2 punti. |
| Prestazioni | Sullo stesso hardware e profilo, a concorrenza 1, p95 del retrieval ≤ 120% del baseline dopo un passaggio di riscaldamento e almeno tre passaggi completi. Registrare a parte le misure di avvio a freddo. Confrontare tempi HTTP con HTTP e tempi interni con interni. |
| Grafo | Tutti i casi multi-hop accettati espongono uno span valido per ciascuna premessa. Stessa copertura o migliore sul set multi-hop. |
| Costruzione del KG | Riutilizzare estrazioni identiche se riduce le chiamate su un corpus rappresentativo, con precisione e recall degli asserti documentati almeno pari alla baseline. Conservare ogni fonte verificata e la ripresa dai checkpoint. |
| Ontologia | Misurare precisione e recall di classi e relazioni contro la fixture di riferimento. Almeno un concetto raro atteso in più, precisione di classi e relazioni almeno pari alla baseline e zero citazioni invalide. |
| Conversazione | Al massimo una chiamata di riscrittura per follow-up documentale, al massimo due ricerche, stesso esito sync/stream nei fixture e almeno lo stesso numero di follow-up con fonte corretta. Misurare separatamente chiamate di routing, interpretazione, grading e grounding. |

Il set sintetico serve a decidere se proseguire con una prova più ampia. L'attivazione predefinita richiede riscontri su un corpus rappresentativo e distinta autorizzazione per eventuali esecuzioni live con un provider.

## Verifiche svolte

- Suite unitaria del backend da `backend/` con `python -B -m pytest -q -p no:cacheprovider tests --ignore=tests/integration`. Esito: 541 passati, 13 avvisi di deprecazione da LangSmith.
- Prova PostgreSQL in sola lettura su stringhe sintetiche. Con `simple`, `websearch_to_tsquery('simple', 'ART-6.2')` ha distinto `ART-6.2` da `ART-6.20`, `ART 6.2` e `ART-6`. La prova riguarda la tokenizzazione. Prestazioni con indice, isolamento e copertura su PDF restano da misurare.
