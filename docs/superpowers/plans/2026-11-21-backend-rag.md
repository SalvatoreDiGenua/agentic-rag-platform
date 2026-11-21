# Piano di implementazione del backend RAG

> Per chi esegue il piano. Usare `superpowers:executing-plans` o `superpowers:subagent-driven-development`. Le caselle indicano attività da implementare e verificare.

**Obiettivo** — Aumentare il recupero dei passaggi pertinenti, migliorare la copertura del grafo e rendere più affidabili i follow-up documentali.

**Architettura** — Mantenere PostgreSQL/pgvector e RDF. Misurare ranking e citazioni prima di introdurre un canale lessicale, modificare il campionamento dell'ontologia o ridurre le chiamate dei runtime conversazionali.

**Stack** — Python 3.13, FastAPI, SQLAlchemy, Alembic, PostgreSQL/pgvector, RDFLib/Oxigraph, LangChain e LangGraph.

**Specifica** — [Analisi delle sei fonti, stato del backend e criteri](../specs/2026-11-21-backend-rag-design.md)

## Vincoli e ordine

T0 precede T1, T2 e T3. T1 e T2 si misurano sulla stessa baseline. T3 si misura prima sulla baseline e poi con le varianti di retrieval selezionate. T4 dipende dai risultati e dalla decisione di esporli nell'API.

Conservare scope di collezione, citazioni verificabili, tipi di agente persistiti, contratti pubblici predefiniti e possibilità di escludere ogni variante sperimentale. Ogni task termina con test mirati e poi con la suite backend. Prima di introdurre API di libreria, risolvere la libreria in Context7 e consultare un concetto per richiesta, come da `AGENTS.md`.

## Casi da coprire nella revisione

| Input o guasto | Esito da verificare | Task |
|---|---|---|
| Codice puntato o con trattino presente in due collezioni | La forma esatta recupera solo il chunk della collezione corrente. | T1 |
| Espansione parent senza span attendibile | Le citazioni continuano a indicare i leaf originali. | T1 |
| Secondo arco con fonte rimossa, errata o fuori scope | La catena non supporta una risposta completa. | T2a |
| Worker obsoleto dopo cambio di revisione o rapida riapprovazione | Il vecchio job non pubblica dati per la nuova versione. | T2b |
| Follow-up ambiguo o planner non disponibile | Chiarimento oppure fallback sull'input originale, con parità sync/stream e budget rispettato. | T3 |

## T0. Congelare la baseline

**File** — `backend/benchmarks/graph_rag.py`, `backend/benchmarks/synthetic.json`, `backend/benchmarks/synthetic_ontology_reference.json`, `backend/benchmarks/query_understanding.json`, `backend/tests/test_graph_benchmark.py`.

- [ ] Aggiungere fixture IT/EN per termini rari, sinonimi, sigle, definizioni, catene multi-hop, assenza di risposta e follow-up. Estendere `Question` con `family_id`, `split: Literal["dev", "test"]`, `expected_abstention: bool = False` e `prior_user_turns: list[str]` predefinito vuoto. `query` rimane il solo turno da valutare. I dataset storici senza metadati continuano a essere leggibili. Indicizzare lo split per famiglia di domande e documenti sorgente, mantenendo nello stesso split varianti della stessa domanda e passaggi dello stesso documento. Congelare il set di verifica prima di scegliere i parametri. Per i casi senza risposta usare l'esito strutturato del turno e lasciare Recall@k non definito.
- [ ] Aggiungere `reciprocal_rank(chunks: list[list[Reference]], relevant: list[Reference]) -> float | None` accanto a `retrieval_metrics`. In un test con prima citazione pertinente al terzo chunk, attendersi `1 / 3`. Attendersi `0.0` con evidenze attese ma assenti e `None` con lista gold vuota. Eseguire il test prima e dopo l'estensione.
- [ ] Salvare per caso modalità richiesta ed effettiva, fonte verificata, esito di grounding, Recall@k, MRR, latenza e numero di chiamate se disponibile. Per la comparazione includere commit, digest del dataset, collezione, versione dell'ontologia, configurazione dei modelli, top-k e seme dei generatori locali. Aggregare prima sul medesimo insieme di casi e poi per gruppo. Tenere separati dati mancanti e conteggi pari a zero.
- [ ] Eseguire da `backend/` `python -m pytest -q tests/test_graph_benchmark.py`. Preparare una collezione vuota su un'istanza di test dedicata, con accesso amministrativo da variabili d'ambiente se richiesto. `benchmarks.graph_rag` modifica e ripristina l'impostazione globale `retrieval_mode`, quindi verificare lo stato prima e dopo e usare istanza e database dedicati. Per la prima esecuzione usare `python -m benchmarks.graph_rag --base-url http://127.0.0.1:8000 --collection-id <UUID> --dataset benchmarks/synthetic.json --upload-synthetic --wait-seconds 300 --label baseline --output baseline`. L'output è una directory con `results.json` e CSV. Trattare `queued` come stato di attesa in `_document_metrics` e testare la transizione `queued` → `indexing` → `ready`. Dopo l'upload verificare completezza dell'indice e versione attiva. Nelle ripetizioni usare la stessa collezione senza `--upload-synthetic`.
- [ ] Usare `synthetic_ontology_reference.json` con `--ontology-reference` su una collezione di test con proposta approvata. Usare `query_understanding.json` con il corpus reale di riferimento e la collezione corrispondente. Estendere `_answer` perché crei una conversazione per fixture, invii in ordine `prior_user_turns` e misuri solo `query`. Eseguire il caso una volta per runtime e trasporto, con sessioni nuove e uguale configurazione. Prima di upload con generazione attiva, `--answers` o generazione di un'ontologia, usare un modello di test locale oppure un profilo live concordato. Archiviare configurazione priva di credenziali e report di prova.

## T1. Ricerca lessicale e reranking dopo la fusione

**File** — `backend/app/services/retrieval.py`, `backend/app/repositories/document/repository.py`, `backend/app/repositories/document/postgres.py`, `backend/app/database/document.py`, `backend/app/database/migrations.py`, `backend/migrations/versions/20261121_document_fts.py`, `backend/app/agents/tools/search_knowledge_base.py`, `backend/benchmarks/graph_rag.py`, `backend/tests/test_retrieval_service.py`, `backend/tests/test_tools.py`, `backend/tests/test_schema_migrations.py`, `backend/tests/integration/test_postgres_repository.py`, `backend/tests/integration/test_schema_migrations.py`.

- [ ] Scrivere test per `search_lexical(self, query: str, top_k: int) -> DocumentRetrievedChunks`. Con due collezioni contenenti `ART-6.2`, una query nella prima vede solo il suo chunk. Includere la variante `ART-6.20`, documenti senza parent, query vuota e pareggi stabili per UUID.
- [ ] Usare `websearch_to_tsquery('simple', query)`, `to_tsvector('simple', text)` e `ts_rank_cd` decrescente con UUID come spareggio. Applicare `_scope` e `embedding IS NOT NULL` prima di `LIMIT`, come per i leaf vettoriali. Creare un GIN parziale sulla stessa espressione e con lo stesso predicato. Conservare il testo e gli span originali. La prova in sola lettura ha distinto `ART-6.2`, `ART-6.20`, `ART 6.2` e `ART-6`. Aggiungere varianti del corpus e trattare eventuali collisioni come risultati della valutazione prima di decidere su un indice dedicato.
- [ ] Usare una migrazione Alembic additiva con `down_revision = "20261113_baseline"`. Testare installazione pulita, upgrade idempotente, downgrade della sola revisione FTS e adozione di uno schema storico costruito dalla baseline congelata. `upgrade_schema(..., stamp_existing=True)` oggi confronta con il metadata corrente ma timbra la baseline: creare uno schema di riferimento transitorio dal DDL di `20261113_baseline.json`, con l'estensione vector già disponibile. Riflettere gli oggetti nello schema di riferimento per confrontare colonne e indici con Alembic e confrontare PK e CHECK tramite il catalogo PostgreSQL, normalizzando i riferimenti allo schema. Ripristinare il search path prima dello stamp. Creare un baseline storico fresco per ciascun test di difformità, altrimenti l'indice FTS può coprire la causa del rifiuto. Aggiornare le asserzioni di revisione. Misurare il tempo di creazione dell'indice su una copia prima di scegliere la finestra di manutenzione. La strategia iniziale è DDL transazionale con `lock_timeout` e deploy in finestra concordata. Usare un indice concorrente solo se la durata osservata lo rende necessario, con gestione e test dell'indice invalido dopo interruzione.
- [ ] Estendere la fusione interna con ranking etichettati e deduplicati per `chunk_id`, mantenendo `k=60` per RRF. Per la variante partire da `2 * top_k` candidati per canale, limitare il pool fuso a `2 * top_k` e chiamare una sola volta il cross-encoder sul pool non vuoto se richiesto. Passare quel limite alla raccolta interna e mantenere il limite pubblico di 50. Testare `top_k=50`. In assenza di reranker usare l'ordine fuso. In graph-only conservare il percorso corrente e verificare che embedding e cross-encoder restino inutilizzati.
- [ ] Aggiungere a `RetrievalService.retrieve_mode` gli argomenti interni keyword-only `lexical: bool = False` e `rerank_after_fusion: bool = False`, attivi in `hybrid`. Il benchmark chiama il servizio in-process con lo stesso repository scoped dell'API e scrive i canali sperimentali in diagnostica interna distinta da `RetrievalResponse.channels`. Verificare che il controllo in-process produca gli stessi chunk dell'API con la stessa configurazione. Il runner conversazionale inietta le opzioni nel servizio usato dal tool comune soltanto per semantica `hybrid`. I chiamanti diretti di `retrieve` continuano a usare `vector`.
- [ ] Eseguire da `backend/` `python -m pytest -q tests/test_retrieval_service.py tests/test_tools.py tests/test_schema_migrations.py` e i due test di integrazione su pgvector. Controllare i piani della query su un corpus rappresentativo e applicare le soglie della specifica. In una fixture con figli di uno stesso parent, registrare e valutare i leaf come evidenze. Presentare il parent come contesto aggiuntivo quando disponibile e compatibile con il budget, senza sostituire i leaf. Verificare che ID e span citabili sopravvivano nel percorso sperimentale.

| Prova | Modalità richiesta | Canali | Posizione cross-encoder quando abilitato | Controllo |
|---|---|---|---|---|
| Baseline vettoriale | `vector` | Vettoriale | Ramo vettoriale | Esistente |
| Baseline grafica | `graph` | RDF | Assente | Esistente |
| Baseline ibrida | `hybrid` | Vettoriale + RDF | Ramo vettoriale | Esistente |
| A | `hybrid` | Vettoriale + RDF | Dopo fusione | Baseline ibrida |
| B | `hybrid` | Vettoriale + RDF + lessicale | Ramo vettoriale | Baseline ibrida |
| C | `hybrid` | Vettoriale + RDF + lessicale | Dopo fusione | A e B |

Misurare la baseline ibrida e le varianti con lo stesso driver in-process, gli stessi modelli e lo stesso riscaldamento. Per l'ablation ripetere tutte e quattro con uguale profondità per canale e pool di reranking. Confrontare l'equivalenza con HTTP in una prova separata. Senza candidati grafici, C fonde vettoriale e lessicale. Con solo il lessicale, la diagnostica riporta `lexical`. Con tutti i canali vuoti riporta un esito senza evidenze. Registrare separatamente lo stato del grafo. Errori infrastrutturali seguono il percorso preesistente, così un'eccezione non sembra un risultato vuoto.

## T2a. Recupero grafico e prove multi-hop

**File** — `backend/app/knowledge_graph/graph_retrieval.py`, `backend/app/services/retrieval.py`, `backend/app/agents/tools/search_knowledge_base.py`, `backend/app/agents/tools/grade_retrieved_chunks.py`, `backend/app/agents/context.py`, `backend/app/services/validation.py`, `backend/tests/test_graph_retrieval.py`, `backend/tests/test_native_graph_store.py`, `backend/tests/test_tools.py`, `backend/tests/test_evidence_attribution.py`.

- [ ] Estendere il test `test_snapshot_is_loaded_once_per_request_and_new_turn_refreshes` con due richieste di candidate e due risoluzioni dei seed. Verificare una costruzione del catalogo per snapshot, ordine identico dei candidati e aggiornamento alla richiesta successiva. Aggiungere un caso con arco senza span valido e uno con fonti complete.
- [ ] Se il matching incide sulla latenza misurata, affiancare allo snapshot il memo per richiesta di `_eligible_labels` e riusarlo in `candidate_entities` e `resolve_seed_ids`. Tenere invariati ordinamento, limiti e validazione degli ID espliciti. Proteggere l'inizializzazione col lock esistente senza rientrarvi mentre viene caricato il grafo.
- [ ] Nel percorso sperimentale, mantenere fino al grading un cammino interno con la sequenza di ID degli asserti e almeno uno span validato per ogni asserto. Il contesto di grading e il benchmark devono accedere alla stessa evidenza di ciascuna premessa. Il risultato corrente di `search_evidence` appiattisce le fonti. Mantenere quella proiezione per i chiamanti esistenti e aggiungere i cammini nella variante di `GraphRetrieval.retrieve_detailed`. Usare `GraphEvidence.supports` e il lookup dei chunk scoped. Per i chunk legacy privi di span, richiedere anche una pagina scoped con numero e intervallo coerenti e una corrispondenza letterale della citazione con la slice. Scartare l'evidenza se la pagina manca.
- [ ] Proiettare i cammini su chunk dopo la validazione di ciascun asserto. Quando top-k, fusione, deduplica o preparazione del contesto rimuovono l'unica fonte di una premessa, la catena cessa di essere completa. Conservare gli asserti singoli con fonte valida e marcare i risultati di sola menzione come `entity_mentions` quando mancano asserti supportati. Testare A→B→C con un arco mancante, due asserti nello stesso chunk e top-k insufficiente. Verificare quali premesse usa un predicato inverso. Il grading valuta il supporto semantico alla risposta sui passaggi effettivamente presentati. Con la variante disattivata si usa la proiezione attuale.
- [ ] Durante la visita a due hop, mantenere per ogni candidato la sequenza ordinata degli asserti percorsi a partire dal seed entro i limiti esistenti. Propagare i cammini selezionati da `GraphRetrievalResult` a `RetrievalOutcome` e registrarli nel contesto del turno insieme ai chunk. `grade_retrieval` seleziona i cammini completi rispetto ai chunk effettivamente inoltrati a `ValidationService.grade_relevance`, che riceve l'associazione opzionale agli ID numerati dei passaggi. Dopo il grading ricontrollare i cammini rispetto ai chunk accettati. Testare con un grader finto che una premessa esclusa dal top-k sparisca dalla lista di cammini sottoposti al modello pur lasciando disponibile il passaggio valido dell'altro arco. Le prove testuali indipendenti seguono il grading ordinario.
- [ ] Eseguire da `backend/` `python -m pytest -q tests/test_graph_retrieval.py tests/test_native_graph_store.py tests/test_tools.py tests/test_evidence_attribution.py`. Raccogliere tempo di caricamento e matching e frequenze di `corpus_limit` e `graph_incompatible`. Riprogettare il caricamento solo se questi dati lo giustificano. Mantenere l'isolamento tra versioni.

## T2b. Campione e qualità dell'ontologia

**File** — `backend/app/repositories/collection.py`, `backend/app/services/collection.py`, `backend/app/services/collection_jobs.py`, `backend/app/knowledge_graph/extraction.py`, `backend/tests/test_collection_jobs.py`, `backend/tests/test_graph_checkpoints.py`, `backend/tests/test_knowledge_graph_extraction.py`.

- [ ] Aggiungere una fixture in cui una definizione rara è fuori dalle pagine iniziale, centrale e finale e compare in una sezione distinta. Verificare selezione ripetibile, campioni scoped, citazioni letterali e budget massimo di 36.000 caratteri. Provare due acronimi uguali con definizioni diverse.
- [ ] Introdurre la variante in `CollectionRepository.samples` con argomento keyword-only `diversify: bool = False`. Abilitarla soltanto nel job di proposta ontologica. Mantenere 20 documenti, 36.000 caratteri, al massimo tre estratti per documento e 1.500 caratteri per estratto. Prelevare al massimo 12 prefissi di pagine equidistanti per documento con una lettura a lotti. Conservare il primo prefisso non vuoto e scegliere gli altri minimizzando la massima similarità di Jaccard con gli estratti già scelti, su token normalizzati. Risolvere i pareggi per numero pagina e saltare candidati senza token. Registrare strategia e conteggi effettivi in `generation_metadata`. Il benchmark confronta la stessa collezione in entrambe le configurazioni e misura durata della selezione e contesa nella transazione di claim.
- [ ] Trasmettere strategia e conteggi dal campione acquisito in `run_once` a `finish` con un argomento keyword-only opzionale e mantenerli fino a `store_proposal` sotto la verifica del fence esistente. Per le proposte sperimentali imporre almeno una citazione valida per classe e relazione in salvataggio, modifica e approvazione, usando la strategia registrata sulla proposta anche dopo un cambio del flag. Gli schemi storici seguono il percorso preesistente. Conservare convalida dominio/range, revisione umana e ripresa dai checkpoint. Nella fixture con «responsabile della protezione dei dati (RPD)» e «registro delle politiche documentali (RPD)» attendersi due identità, ciascuna con il proprio asserto e la propria fonte. La sigla da sola non è una chiave per unire identità. Verificare stabilità degli URI esistenti quando si riutilizza lo snapshot.
- [ ] Eseguire da `backend/` `python -m pytest -q tests/test_collection_jobs.py tests/test_graph_checkpoints.py tests/test_knowledge_graph_extraction.py`. Confrontare precisione e recall dell'ontologia e separare errori di scelta del campione, proposta, estrazione e convalida. Verificare che un job con revisione scaduta non sovrascriva l'ontologia o il grafo aggiornati.

## T2c. Ridurre chiamate duplicate nella costruzione del KG

**File** — `backend/app/knowledge_graph/extraction.py`, `backend/app/knowledge_graph/indexing.py`, `backend/benchmarks/graph_rag.py`, `backend/tests/test_knowledge_graph_extraction.py`, `backend/tests/test_graph_checkpoints.py`.

- [ ] Aggiungere fixture con lo stesso input letterale in due chunk di pagine diverse. Misurare richieste a modello, token e asserti accettati. Contare scarti per citazione mancante, entità irrisolta o relazione incompatibile. Salvare solo conteggi, evitando di aggiungere testo documentale ai log.
- [ ] Provare `reuse_identical_inputs: bool = False` in `KnowledgeExtractor` e propagarlo in `for_collection`. Abilitarlo soltanto nel benchmark in-process che passa l'estrattore a `index_document`. Per ciascuna esecuzione su un documento raggruppare prima del dispatch i soli chunk in attesa con identica tupla ordinata di testi verificati. Il primo chunk nell'ordine esistente fornisce il risultato strutturato al gruppo. Ricostruire e convalidare gli span di ciascun chunk separatamente. Il riuso è in memoria e vale per quella esecuzione e per il vocabolario corrente.
- [ ] Al riavvio riusare i risultati dei checkpoint per i rispettivi chunk. Le risposte storiche, eventualmente diverse tra loro, non alimentano gruppi nuovi. Un payload invalido segue la gestione del checkpoint corrotto del controllo e non entra nel riuso. Mantenere un checkpoint per chunk, chiamare il fence prima di ogni scrittura e contabilizzare i token una volta per chiamata. Misurare l'aggregato di tutte le slice tramite callback del runner o conteggio dei checkpoint contabilizzati, senza sommare ripetutamente il dato dell'ultimo tentativo. Coprire gruppi più grandi del batch, testo uguale in ordine diverso, errore di un gruppo con peer riuscito, interruzione dopo un checkpoint e ripresa.
- [ ] Eseguire `python -m pytest -q tests/test_knowledge_graph_extraction.py tests/test_graph_checkpoints.py` da `backend/`. Nel caso sintetico con due input identici, attendersi una sola chiamata e due occorrenze con pagina e offset distinti. Annotare un piccolo insieme di asserti e span attesi sulla stessa collezione per confronto tra baseline e variante. Se il risparmio è trascurabile o la copertura degli asserti cala, mantenere la variante fuori dal rollout.

## T3. Follow-up, budget e parità dei runtime

**File** — `backend/app/services/conversation.py`, `backend/app/services/query_understanding.py`, `backend/app/agents/langgraph_rag.py`, `backend/app/agents/search_policy.py`, `backend/app/agents/tools/search_knowledge_base.py`, `backend/app/agents/context.py`, `backend/tests/test_search_policy.py`, `backend/tests/test_query_understanding.py`, `backend/tests/test_langgraph_rag.py`, `backend/tests/test_agent_flow.py`, `backend/tests/test_conversation_service.py`, `backend/tests/test_stream_events.py`.

- [ ] Aggiungere fixture equivalenti per LangChain e LangGraph. Coprire anafora con fonte, argomento cambiato, domanda ambigua, planner non disponibile, contenuto storico senza verifica e limite di ricerche. Attendersi al massimo una riscrittura, al massimo due ricerche documentali e stesso messaggio e stesse fonti in sync e stream.
- [ ] Con planner attivo nel percorso sperimentale, il router identifica l'intento. Inoltra al planner un riferimento documentale incompleto che lo storico può risolvere, evitando l'uscita anticipata `direct/clarification` per quel caso. Conservare la domanda originale in `KnowledgeBaseContext.original_question`. Per richieste grafiche, formare la shortlist da domanda e riferimenti nei quattro messaggi scoped quando serve, rispettando il limite corrente di 64 candidati. `QueryUnderstandingService.interpret` produce domanda autonoma, eventuale chiarimento e al massimo una variante di recupero. Con planner disabilitato mantenere il routing attuale. Se il planner fallisce usare la domanda originale in entrambi i runtime. Misurare chiamate e latenza per fase: una riscrittura può ancora costare una chiamata di routing e una di interpretazione. Se il costo totale non migliora, tenere la variante sperimentale e confrontare il percorso corrente con un'unica chiamata strutturata di intento e interpretazione, includendo test per cambio argomento e catalogo.
- [ ] Limitare il contesto del planner ai quattro messaggi precedenti come oggi, entro 2.000 caratteri per messaggio. Nella policy sperimentale condivisa usare `original_question` per il primo tentativo, il matching iniziale e il fallback, anche se LangChain propone una query diversa al tool. Una domanda ambigua prima del retrieval termina con chiarimento e zero ricerche. Un primo tentativo vuoto oppure il grading che conclude che manca un aspetto rendono disponibile il secondo tentativo, purché query o seed cambino. Applicare questa condizione anche al tool LangChain. La sola variazione di profondità non basta nel nuovo percorso. Testare conflitto tra input del tool e domanda originale, fallback e recupero richiesto prima del grading. Se l'evidenza resta insufficiente, salvare una risposta parziale verificata oppure l'esito di insufficienza secondo la policy corrente. Entrambi i runtime passano da `ConversationService` per lo stato finale e le citazioni.
- [ ] Eseguire da `backend/` `python -m pytest -q tests/test_query_understanding.py tests/test_langgraph_rag.py tests/test_search_policy.py tests/test_agent_flow.py tests/test_conversation_service.py tests/test_stream_events.py`. Verificare che il cambio di runtime predefinito non modifichi il tipo delle conversazioni preesistenti. Rilevare numero di chiamate per fase e latenza.

## T4. Esposizione e rollout dopo la prova

**File condizionati all'esposizione** — `backend/app/models/retrieval.py`, `backend/app/api/retrieval.py`, `backend/app/dependencies/retrieval.py`, `frontend/src/app/api/` ed eventuale vista esistente delle fonti.

- [ ] Confrontare ogni variante con il suo controllo secondo le soglie della specifica. Conservare i dati dei casi falliti e la configurazione usata. Le ipotesi su qualità e latenza rimangono aperte finché ci sono solo test con mock.
- [ ] Se T1 supera il confronto, definire e testare il contratto additivo per il canale lessicale prima di esporlo. Verificare `POST /retrieval`, ricerca nei due agenti e compatibilità di `/chat` con i suoi chiamanti. Tenere le varianti dietro opzioni esplicite fino alla validazione sui dati rappresentativi. Prevedere rollback applicativo mediante disattivazione delle opzioni, con downgrade della migrazione verificato in ambiente di test.
- [ ] Se cambia lo schema pubblico, leggere `frontend/AGENTS.md`, rigenerare il client con `npm run generate:api` e verificare la resa dei canali in `frontend/src/app/features/chat/components/chat-citations-detail/` se l'esposizione include le citazioni conversazionali. Eseguire `npm test -- --watch=false` e `npm run build` da `frontend/`.
- [ ] Eseguire da `backend/` `python -m pytest -q tests --ignore=tests/integration`. Eseguire le prove di isolamento e concorrenza PostgreSQL su ambiente dedicato. Rivedere le superfici pubbliche e gli errori riportati prima di cambiare il valore predefinito.

## Stato dell'implementazione

| Task | Risultato |
|---|---|
| T0 | Il benchmark acquisisce rango, recall, astensione e follow-up nei due runtime e trasporti. `synthetic_qualification.json` contiene 50 casi di verifica, dieci per gruppo primario. I turni del confronto con provider live restano da misurare. |
| T1 | Ricerca lessicale scoped, indice GIN additivo, fusione e reranking sperimentali. Testati migrazione, downgrade, rifiuto di schemi storici difformi, isolamento e uso dell'indice. |
| T2a | Cammini verificati fino al grading, incluse fonti legacy, perdita di una premessa dopo il top-k e due asserti nello stesso chunk. |
| T2b | Campione diversificato nel solo job ontologico. Policy e conteggi persistono sotto fence. Le citazioni richieste seguono la policy della proposta anche dopo un cambio del flag. |
| T2c | Riuso in-process per input identici, con checkpoint e riferimenti separati per chunk. Nella fixture PostgreSQL una chiamata anziché due ha conservato lo stesso asserto e i due span. |
| T3 | Un solo planner per la riscrittura nella variante. La ricerca di recupero aspetta l'esito della prima. Lo storico è ancorato al messaggio corrente anche con richieste concorrenti. Il runtime globale si applica ai nuovi turni e il tipo salvato nei messaggi storici resta quello effettivamente usato. |
| T4 | 597 test unitari e 85 test di integrazione superati su pgvector isolato. Le opzioni restano sperimentali in attesa di misure su corpus rappresentativo e prove live di risposta e generazione. |

Primo confronto con modelli locali in cache, 7 quesiti, 168 misure, tre passaggi.
I PDF erano sintetici e il grafo risultava `graph_incompatible` perché la collezione
non aveva snapshot RDF. Recall@10 e MRR sono risultati pari a 1,00 per tutti i bracci.
Nel confronto nativo il p95 era 363,54 ms per la baseline e 331,27 ms per lessicale
con reranking dopo la fusione. Il campione ridotto e il grafo indisponibile limitano
il confronto al funzionamento dei canali documentali.

Il confronto di qualità su 50 quesiti ha elaborato 1.200 misure, senza chiamate
esterne. Dopo aver aggiunto gli identificatori come alternative nella query
lessicale, Recall@10 è salito da 0,90 a 1,00 sui dieci casi con codici o sigle
e da 0,925 a 0,950 sull'insieme dei 40 casi con evidenze attese. MRR complessivo
ha seguito lo stesso andamento. Il caso recuperato è `observatory-rare-term`
(`SKM-5.3`). `museum-follow-up` e `observatory-follow-up` restano incompleti
quando si invia il solo turno finale al retrieval grezzo.

I dieci quesiti multi-hop hanno conservato le fonti di entrambe le premesse
con il grafo costruito dalle annotazioni del dataset. L'esecuzione ha
riutilizzato embedding e punteggi per coppie già misurate, quindi il confronto
di qualità non fornisce un p95 valido per il rollout. L'effetto della
generazione dell'ontologia e della riscrittura su conversazioni con modelli
live resta da misurare su una collezione rappresentativa.
