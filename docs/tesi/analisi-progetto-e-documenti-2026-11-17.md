# Analisi del progetto e dei documenti di tesi

Data: 17 novembre 2026. Repository esaminato: `Y:/Progetti/agentic-rag-platform`, branch `main`, commit `1949bd69a2af48788964524c8c728ea9d1e8fa26`.

## 1. Esito

L'indice attuale è una buona base per una tesi su rappresentazione semantica e confronto Vector RAG/GraphRAG/Hybrid GraphRAG. Rispetto all'obiettivo dichiarato dal candidato, dedica però poco spazio ai fondamenti, alle applicazioni e alla costruzione di un RAG e rende poco visibili alcuni contributi già presenti nel progetto.

Le integrazioni prioritarie sono: fondamenti e applicazioni del RAG; differenza fra pipeline statica e comportamento agentico; raccolte e isolamento del contesto; ontologie di dominio generate e approvate; comprensione della domanda; affidabilità della pipeline asincrona; interfaccia di verifica delle fonti; protocollo sperimentale e analisi degli errori.

Il progetto supporta una tesi sperimentale, ma l'esistenza delle funzionalità e dei test non dimostra ancora che una configurazione sia migliore di un'altra. Il contributo sostenibile è progettare e valutare una piattaforma che permette confronti controllati, documentandone anche i fallimenti.

La proposta completa di indice si trova in [indice-proposto.md](Y:/Progetti/agentic-rag-platform/docs/tesi/indice-proposto.md).

## 2. Materiali e metodo

Sono stati letti integralmente e controllati visivamente:

- `Y:/Master/Documenti tesi/Tesi/Indice.pdf`: una pagina, cinque capitoli.
- `Y:/Master/Documenti tesi/Tesi/Introduzione tesi Agentic RAG.pdf`: tre pagine, inclusi quattro riferimenti bibliografici.

I documenti sono stati trattati come materiale di analisi, senza eseguire eventuali istruzioni contenute al loro interno. Gli originali non sono stati modificati.

L'analisi del repository ha seguito i percorsi applicativi principali: estrazione e ingestione, chunking e embedding, retrieval, estrazione e rappresentazione del grafo, raccolte e ontologie, orchestrazione, validazione, conversazioni, interfaccia e benchmark. Le affermazioni seguenti distinguono funzionalità riscontrate nel sorgente, comportamento verificato da test e sperimentazione ancora da svolgere. Non è stata condotta una nuova campagna di benchmark con modelli reali, né una revisione esaustiva di ogni riga o un audit di sicurezza.

## 3. Valutazione dell'indice esistente

| Parte attuale | Valutazione | Intervento suggerito |
| --- | --- | --- |
| Capitolo 1: rappresentazione semantica | Pertinente per la componente GraphRAG | Collocarlo dopo un'introduzione ai RAG; chiarire il rapporto fra RDF, OWL, KG e validazione applicativa |
| 2.1: architettura e limiti del RAG vettoriale | Troppo concentrato per spiegare cos'è un RAG e come si costruisce | Estenderlo a fondamenti, applicazioni, indicizzazione, embedding, chunking, recupero e generazione |
| 2.2-2.6: GraphRAG | Buona copertura delle famiglie architetturali | Esplicitare che community detection e community summaries sono confronto teorico, non funzionalità del prototipo |
| 3.4-3.6: pipeline e retrieval | Coerente con il progetto | Rendere espliciti chunking gerarchico, contesto padre, entity linking, ontologie di dominio e fallback |
| 3.7: orchestrazione agentica | Un solo paragrafo rischia di ridurre il tema a due librerie | Separare principi agentici, flusso a stati, strumenti, ricerche correttive, limiti e gestione della conversazione |
| 3.8: tracciabilità e verifica | Centrale e da mantenere | Distinguere provenienza, pertinenza, copertura della domanda e supporto delle singole affermazioni |
| Capitolo 4: implementazione e valutazione | Accorpa due obiettivi molto ampi | Dedicare un capitolo all'implementazione e uno alla sperimentazione, oppure spostare tutta l'implementazione nel capitolo 3 |
| 4.2-4.6: benchmark e risultati | Impostazione corretta | Aggiungere domande di ricerca, controlli, ablation study, ripetizioni, incertezza e analisi degli errori |
| 5.2: risposte alle domande di ricerca | Le richiama senza una sezione iniziale esplicita | Definirle già nell'introduzione e collegare ciascuna a esperimenti e metriche |

Una correzione terminologica utile per l'attuale 1.5 è sostituire "Differenze, benefici e limiti di RDF, OWL e KG" con "Ruoli complementari di RDF, RDFS/OWL e Knowledge Graph: benefici e limiti". Non sono tre alternative dello stesso livello.

## 4. Funzionalità implementate da valorizzare

La priorità indica lo spazio consigliato nella tesi, non una graduatoria di qualità del software.

| Funzionalità riscontrata | Evidenza principale | Collocazione e profondità |
| --- | --- | --- |
| Estrazione dei PDF, gestione di layout e colonne, limiti di pagine/testo | `backend/app/services/pdf_extractor.py` | Pipeline documentale; spiegare anche l'assenza di OCR |
| Chunking gerarchico con segmenti padre e foglia, budget basato sul tokenizer e riferimenti alle pagine | `backend/app/services/chunking.py:25`, `:50` | Approfondimento centrale: unità di recupero e unità di contesto non coincidono necessariamente |
| Embedding in batch delle foglie; controllo di dimensione e valori | `backend/app/services/chunking.py`, `backend/app/services/embedding.py` | Implementazione e costo dell'indicizzazione |
| Ricerca vettoriale con similarità coseno, indice HNSW e filtri di raccolta | `backend/app/database/document.py:87`, `backend/app/repositories/document/postgres.py:215` | Fondamenti del retrieval e scelte implementative |
| Reranking opzionale con cross-encoder; ampliamento del contesto padre | `backend/app/services/reranker.py`, `backend/app/services/retrieval.py` | Approfondimento centrale; possibili esperimenti di ablazione |
| Estrazione LLM di entità e relazioni con output strutturato | `backend/app/knowledge_graph/extraction.py:177` | Costruzione del KG e dipendenza dalla qualità del modello |
| Verifica di citazioni testuali, pagine, offset ed estremi delle relazioni; gestione di acronimi | `backend/app/knowledge_graph/extraction.py:87`, `:116`, `:149`, `:321` | Provenienza ed entity resolution; esplicitare cosa il controllo non garantisce |
| Triple RDF e reificazione delle relazioni con evidenze documentali | `backend/app/knowledge_graph/rdf.py:116`, `:182` | Modellazione della conoscenza: un fatto e la sua fonte sono oggetti distinti |
| Ontologia generica e inferenza OWL-RL | `backend/app/knowledge_graph/ontology/v1.ttl`, `backend/app/knowledge_graph/rdf.py:207` | Separare fatti asseriti e derivati; mostrare un esempio di relazione inversa |
| Snapshot Turtle nel database e caricamento in store RDFLib/Oxigraph | `backend/app/knowledge_graph/repository.py:23` | Persistenza, interrogazione e limiti di scala; non descrivere un server SPARQL esterno |
| Entity linking, interrogazioni SPARQL e attraversamento limitato a uno/due hop | `backend/app/knowledge_graph/graph_retrieval.py:81`, `:353`, `:421` | Approfondimento centrale; attraversamento del grafo non equivale a ragionamento generale |
| Recupero di menzioni e contesto definitorio in assenza di relazioni utili | `backend/app/knowledge_graph/graph_retrieval.py:156`, `:239`, `:421` | Robustezza del GraphRAG; distinguere risposte ottenute da relazioni e da semplici menzioni |
| Fusione RRF di ranking vettoriali e a grafo; registrazione della modalità effettiva | `backend/app/services/retrieval.py:41`, `:87` | Approfondimento centrale; non confondere fusione dei ranking e confronto dei punteggi grezzi |
| Raccolte, documenti indipendenti e contesto documentale separato | `backend/app/repositories/collection.py`, `backend/app/dependencies/scope.py` | Requisiti e architettura; separazione dei domini non equivale a multi-tenancy aziendale |
| Metadati delle raccolte generati automaticamente e campi manuali preservati | `backend/app/services/collection.py:17`, `backend/app/services/collection_jobs.py:43` | Funzionalità applicativa; sintetica, salvo esperimento specifico |
| Proposta, modifica, approvazione e versionamento delle ontologie di dominio; reindicizzazione | `backend/app/services/collection.py`, `backend/app/knowledge_graph/domain_ontology.py:105` | Approfondimento prioritario: collaborazione fra LLM, vincoli e intervento umano |
| Routing iniziale automatico o manuale della raccolta, con gestione dell'ambiguità | `backend/app/services/collection_routing.py:37` | Selezione del contesto e prevenzione della contaminazione fra domini |
| Comprensione opzionale della domanda: domanda autonoma, entità candidate, intento definitorio e query di recupero | `backend/app/services/query_understanding.py:48`, `backend/app/agents/search_policy.py:19` | Approfondimento prioritario; la feature è configurabile e il default nel sorgente è disabilitato |
| LangGraph con nodi espliciti e LangChain con strumenti e middleware | `backend/app/agents/langgraph_rag.py:127`, `backend/app/agents/langchaing_rag.py:34` | Spiegare le due strategie di controllo, mantenendo separato il confronto degli agenti da quello dei retriever |
| Valutazione della pertinenza/copertura, controllo del supporto, revisione della bozza e limiti di esecuzione | `backend/app/services/validation.py:57`, `backend/app/agents/middleware/grounding_guard.py` | Approfondimento prioritario; validazione LLM come misura fallibile |
| Risposte parziali, richiesta di chiarimento e gestione delle evidenze insufficienti | `backend/app/agents/partial_response.py:10`, `backend/app/agents/context.py` | Affidabilità e comportamento nei casi negativi; descrivere anche le risposte con verifica non completata |
| Cronologia persistente, streaming NDJSON, attività degli strumenti, token e stato di verifica | `backend/app/services/conversation.py`, `backend/app/api/conversations.py:64` | Osservabilità del comportamento applicativo e riproducibilità |
| Ingestione e lavori in background, outbox transazionale, lease, retry e checkpoint di estrazione | `backend/app/services/ingestion.py:81`, `backend/app/jobs.py:54`, `backend/app/knowledge_graph/indexing.py:138` | Sottosezione ingegneristica sostanziale: affidabilità, recupero da errore e costo del lavoro ripetuto |
| Editor dell'ontologia, mappa del KG e accesso alle evidenze/pagine PDF | `frontend/src/app/features/collections/ontology-editor.ts`, `knowledge-map-dialog.ts`, `frontend/src/app/shared/components/pdf-viewer/pdf-viewer.ts` | Interfaccia come strumento di ispezione; una schermata per flusso, non una descrizione di ogni componente |
| Proiezione PCA degli embedding | `backend/app/services/embedding_visualization.py:10` | Supporto illustrativo; la vicinanza nel piano non dimostra qualità del retrieval |
| Autenticazione, sessioni firmate, protezione delle richieste e distribuzione Docker | `backend/app/security/sessions.py`, `backend/app/dependencies/auth.py`, `docker-compose.yml` | Requisiti non funzionali e limiti del prototipo, senza attribuire una sicurezza certificata |

Per coprire tutte le funzionalità senza trasformare la tesi in un manuale, inserire una matrice requisito -> componente -> caso dimostrativo -> verifica in appendice. Nel testo principale approfondire soprattutto le decisioni che possono influire su qualità, costo, affidabilità e interpretabilità.

## 5. Coerenza e aggiornamenti dell'introduzione

### Parti già coerenti

La sequenza problema documentale -> limiti degli LLM -> RAG -> KG/GraphRAG -> prototipo -> confronto è chiara. Il testo distingue già correttamente le architetture orientate alle relazioni da quelle basate sulle comunità e riconosce che un riferimento testuale non prova da solo la correttezza semantica di una relazione.

Sono riscontrabili nel codice il chunking gerarchico, i riferimenti alle pagine e agli offset, RDF/OWL/Turtle, l'uso di SPARQL, il limite di due hop, RRF e i due percorsi agentici.

### Aggiornamenti necessari

1. **Esplicitare il contributo sperimentale.** Aggiungere le domande di ricerca e indicare che qualità, costo e affidabilità sono oggetto di misurazione, non benefici già dimostrati.
2. **Integrare raccolte e ontologie di dominio.** La descrizione dell'ontologia unica non rappresenta tutta l'implementazione: esiste un vocabolario generico e sono supportate ontologie specifiche di raccolta, proposte, modificate, approvate e versionate.
3. **Citare la comprensione della domanda come componente opzionale.** Include risoluzione dei riferimenti conversazionali, collegamento a entità esistenti e gestione delle ambiguità. Non si deve affermare che sia attiva in ogni installazione.
4. **Descrivere il controllo della risposta senza garanzie assolute.** Il codice distingue gli stati di verifica e prevede percorsi di risposta parziale o best effort. Un testo restituito all'utente non coincide necessariamente con una risposta verificata con successo. L'astensione va misurata.
5. **Precisare l'inferenza.** Esiste una funzione di chiusura OWL-RL, ma il retrieval usa in particolare l'inversa `hasPart`/`partOf` per priorità e collegamento alle asserzioni con fonte. Evitare di descrivere un reasoner generale che ricostruisce automaticamente qualsiasi catena logica.
6. **Distinguere implementazione e risultati.** Se la campagna sperimentale non è ancora conclusa, usare "la valutazione prevista confronterà" o "il framework consente di misurare". Usare il passato e riportare valori solo dopo aver eseguito e conservato i risultati.
7. **Precisare le metriche.** `citation_accuracy` è un confronto con riferimenti annotati per documento, pagina e citazione; `answer_phrase_match` è una verifica lessicale. Non equivalgono a una misura completa della correttezza semantica della risposta.
8. **Aggiungere il worker nell'architettura.** I lavori asincroni e il recupero da interruzioni sono una parte concreta dell'implementazione attuale.

### Passaggio integrativo proposto

> La piattaforma organizza i documenti in raccolte con contesto di ricerca separato e supporta sia un'ontologia generica sia ontologie di dominio proposte da un modello linguistico, modificabili e approvabili dall'utente prima dell'attivazione. Il processo agentico può inoltre impiegare una componente opzionale di comprensione della domanda, che formula ricerche autonome e collega la richiesta alle entità già presenti nel grafo. La valutazione distingue la qualità del recupero dalla qualità della risposta finale e considera l'effetto della modellazione ontologica, i costi di indicizzazione e i casi in cui le evidenze o la verifica risultano insufficienti.

Il passaggio è una proposta editoriale, non una descrizione di risultati sperimentali già ottenuti.

## 6. Impostazione sperimentale consigliata

### Domande di ricerca proposte, da concordare con il relatore

- **RQ1:** in quali categorie di domanda GraphRAG e Hybrid GraphRAG migliorano la copertura delle evidenze rispetto a Vector RAG, sul corpus e con le risorse fissate?
- **RQ2:** a parità di documenti e modello, quale effetto ha un'ontologia di dominio approvata rispetto all'ontologia generica?
- **RQ3:** quale compromesso emerge fra qualità, latenza, token e costo di indicizzazione/interrogazione?
- **RQ4, opzionale:** quanto incidono comprensione della domanda e verifica della risposta su copertura, risposte prive di supporto e astensioni?

Le prime tre danno una struttura sperimentale già allineata al benchmark. La quarta richiede controlli aggiuntivi. Non è necessario rendere ogni funzionalità un'ipotesi separata.

### Configurazioni principali già riconosciute dal benchmark

`backend/benchmarks/graph_rag.py:55` definisce:

| Configurazione | Recupero | Ontologia |
| --- | --- | --- |
| `vector` | Vettoriale | Nessun uso del grafo nel recupero |
| `graph-generic` | Grafo | Generica |
| `hybrid-generic` | Vettoriale + grafo | Generica |
| `graph-domain` | Grafo | Di dominio approvata |
| `hybrid-domain` | Vettoriale + grafo | Di dominio approvata |

Il benchmark verifica raccolta e versione attiva; non approva né cambia automaticamente l'ontologia. I due regimi ontologici richiedono esecuzioni distinte dopo la preparazione degli snapshot. Per ridurre confondimenti, mantenere identico il corpus e registrare esplicitamente le versioni. Non considerare confrontabili grafi con documenti o indicizzazione differenti.

### Dataset: cosa esiste e cosa manca

- `backend/benchmarks/synthetic.json`: due documenti e sei domande, una per ciascuna categoria: fattuale, multi-documento, multi-hop, relazione, condizione/eccezione, evidenze insufficienti. È un dataset di collaudo utile per verificare pipeline e metriche; un caso per categoria non sostiene stime robuste.
- `backend/benchmarks/query_understanding.json`: sette domande, sei fattuali e una senza evidenza, con varianti linguistiche e formulazioni relative alla definizione di sistema di IA. È un insieme mirato di regressione; le varianti della stessa definizione non sono sette problemi indipendenti.
- `backend/data/ai_act/` contiene PDF e un manifest utilizzabili per preparare un corpus reale. La loro presenza non prova che tutti siano già indicizzati né che il corpus sia annotato per una valutazione completa. Non è stata verificata qui l'attualità giuridica dei documenti: l'eventuale esperimento riguarda il contenuto di una versione fissata del corpus.

Preparare un test set reale con più domande per categoria, risposte attese, evidenze minime necessarie e criteri di valutazione. Includere esempi in cui il grafo non aiuta e domande deliberatamente senza risposta. Separare domande usate per modificare prompt/soglie da quelle impiegate nel confronto finale. Per la numerosità usare un pilot, la variabilità osservata e le risorse disponibili; non dichiarare una soglia arbitraria come garanzia di validità statistica.

### Due livelli di valutazione da tenere separati

**Livello A, retrieval controllato:** domanda identica inviata all'endpoint `/retrieval`, parametri fissati, confronto di evidenze recuperate e latenza. Il benchmark lo etichetta `raw_retrieval`. Questo percorso non misura da solo i benefici del planner conversazionale.

**Livello B, sistema completo:** conversazioni nuove per le domande, agente fissato, stessi modelli e budget; misurazione di risposta, citazioni, stato di verifica, ricerche effettive, token e tempi. Il benchmark lo abilita con `--answers`. Un miglioramento delle citazioni finali non va presentato come aumento del Recall@k del livello A.

### Metriche presenti e limiti

| Misura | Disponibilità | Interpretazione corretta |
| --- | --- | --- |
| Precision@k e Recall@k | Implementate | La precision divide per k; il recall copre le evidenze gold distinte, non semplicemente i chunk |
| Completezza delle evidenze | Implementata | È derivata dalla copertura di tutte le evidenze annotate; dipende dalla qualità del gold |
| Accuratezza e recall delle citazioni finali | Implementati con `--answers` | Matching documentale/testuale rispetto alle annotazioni; non prova il supporto logico di ogni affermazione |
| Presenza di frasi richieste | Implementata | Indicatore lessicale di regressione, sensibile alle parafrasi e insufficiente come metrica finale |
| Latenza del client e del server, tempi di indicizzazione | Registrati dal framework | Separare caricamento modelli, warm-up, cache e chiamate remote |
| Token e costo stimato | Supportati se disponibili usage e tariffe | Dati mancanti restano mancanti, non costi nulli; distinguere componenti con modelli e tariffe diverse |
| Qualità strutturale dell'ontologia | Implementata rispetto a uno schema di riferimento | Confronta identificatori locali allineati, gerarchie e domain/range; non è una valutazione semantica universale |
| Correttezza/fedeltà semantica e utilità della risposta | Da valutare con protocollo aggiuntivo | Rubrica umana, controllo indipendente di un campione, eventuale giudice LLM calibrato |
| Astensione corretta, risposte errate confidenti, disponibilità della verifica | Da aggregare con etichette appropriate | Valutare i casi senza evidenza separatamente; Recall@k non definito non significa zero |
| Intervalli di confidenza e analisi appaiata | Da aggiungere alla campagna di analisi | Confrontare le stesse domande e rispettare dipendenze fra parafrasi/documenti |

### Controlli indispensabili

Fissare corpus e hash, gold, chunking, modello di embedding, modello generativo, agente, prompt, k, soglie, reranking, limite hop, versione ontologica, flag del planner e budget. L'attuale benchmark richiede `rerank=True` sul retrieval: documentare che il cross-encoder interviene sul ramo vettoriale, senza descriverlo come un passaggio identico per tutti i canali.

Riportare modalità richiesta e modalità effettiva. In assenza di evidenze da un canale, Hybrid può degradare a Vector o Graph: attribuire quei casi alla configurazione effettivamente eseguita e presentarli anche come comportamento della configurazione richiesta. Senza questa distinzione, la media "Hybrid" può nascondere risultati ottenuti con un solo canale.

Registrare errori, timeout, durata e completamento dell'indicizzazione. Misurare più esecuzioni per gli stadi dipendenti dagli LLM; randomizzare o alternare l'ordine delle configurazioni per limitare gli effetti di carico e cache. Documentare la macchina e le risorse del gateway remoto. Se mancano usage per un modello o una stima di costo affidabile, riportare il limite.

### Ablation study sostenibili

1. Ontologia generica vs dominio: confronto prioritario già previsto dal framework.
2. Planner disabilitato vs abilitato: utile sulle domande linguisticamente ambigue o con acronimi; misurare il sistema completo.
3. Reranking disabilitato vs abilitato, mantenendo fissi i candidati e gli altri parametri: richiede estendere il protocollo, perché il runner attuale lo abilita.
4. Uno vs due hop: isola l'effetto dell'espansione del grafo.
5. LangGraph vs LangChain: eventuale esperimento separato, con retriever e budget fissati. Non mescolarlo al confronto principale dei cinque regimi.

Una pipeline RAG statica, senza loop agentico, sarebbe un controllo utile per misurare il valore dell'agente. Non è identificata qui come una configurazione sperimentale già pronta ed equivalente: va preparata e verificata prima di prometterla nell'indice.

### Analisi degli errori

Classificare almeno: testo PDF mal estratto; chunk non adatto; evidenza non recuperata; entità non collegata o collegata erroneamente; relazione mancante/errata; ontologia troppo generica o restrittiva; grafi non aggiornati; contesto insufficiente; generazione non fedele; giudizio errato; risposta non verificata; astensione indebita; fallback da canale indisponibile. Mostrare alcuni casi completi dalla domanda alla fonte, senza selezionare solo esempi favorevoli.

## 7. Confini scientifici da dichiarare

- GraphRAG nel prototipo è recupero documentale su entità/relazioni, con traversal limitato. Non implementa la pipeline di community detection e community summarization di Edge et al.
- LangGraph e LangChain sono due percorsi di orchestrazione selezionabili. La loro presenza non rende il sistema automaticamente multi-agente e non costituisce un confronto fra due LLM.
- Una citazione esistente e degli offset validi dimostrano la rintracciabilità del testo, non la verità della relazione estratta né la correttezza dell'interpretazione.
- Una chiamata distinta al giudice non garantisce indipendenza degli errori, soprattutto se generatore e verificatore condividono modello o famiglia.
- L'inferenza OWL e la validazione applicativa dello schema sono meccanismi distinti. Non presentare domain/range come equivalenti a vincoli di integrità del database.
- Un dataset sintetico costruito sul vocabolario generico può favorire i predicati già previsti. Affiancare un corpus reale e annotazioni indipendenti.
- L'isolamento delle raccolte è una proprietà del contesto documentale, non una dimostrazione di autorizzazioni multiutente complete.
- La configurazione di autenticazione è quella di un prototipo: non dedurre prontezza per la produzione dall'esistenza del login. Prima di descrivere un deployment reale occorre verificare configurazione effettiva, gestione dei segreti e impostazioni sicure.
- La PCA è una proiezione esplorativa e può deformare le distanze: non usarla per dimostrare superiorità di un retriever.

## 8. Verifiche eseguite

È stata eseguita dalla directory `backend/` la seguente selezione, senza richieste a modelli esterni:

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
& .venv/Scripts/python.exe -B -m pytest -q -p no:cacheprovider tests/test_graph_benchmark.py tests/test_query_understanding.py tests/test_search_policy.py tests/test_collection_scope.py tests/test_domain_ontology_graph.py
```

Esito: **117 test superati**, 13 warning di deprecazione provenienti da LangSmith, 4,82 secondi di esecuzione riportati da pytest. Un primo lancio dalla root non aveva trovato il modulo `app`; l'esecuzione è stata corretta usando la directory prevista dalle istruzioni del repository.

Questi test verificano parti del framework e dei controlli; non misurano qualità di risposte reali, superiorità di GraphRAG o prestazioni in produzione. Non è stata eseguita l'intera suite backend/frontend. I sorgenti applicativi non sono stati modificati.

## 9. Skill installate

Installate 45 directory con `SKILL.md` sotto `C:/Users/Salvatore Di Genua/.codex/skills`:

- 17 dal catalogo [AI Research Skills](https://github.com/WenyuChiou/ai-research-skills), attraverso le sorgenti collegate: 12 da `research-hub`, 2 da `academic-writing-skills`, una ciascuna da `zotero-skills`, `codex-delegate`, `antigravity-delegate`.
- 26 dalla directory `skills/` di [Claude Scientific Writer](https://github.com/K-Dense-AI/claude-scientific-writer), incluse scrittura scientifica, bibliografia, revisione della letteratura e pensiero critico.
- 2 da [Watermarks Remover](https://github.com/guillaumemeyer/watermarks-remover): `remove-ai-marks` e `clean-user-facing-text`.

È un'installazione di skill per Codex, non l'installazione delle applicazioni complete, dei servizi, dei runtime Python aggiuntivi o delle API opzionali. `remove-ai-marks` richiede un servizio HTTP separato per operare sui file; questo servizio non è stato avviato. `clean-user-facing-text` è autonoma per il testo. Non sono stati applicati interventi di rimozione ai PDF o attivati hook globali. Le nuove skill sono disponibili dal messaggio successivo; se non compaiono nel selettore, riavviare Codex.

## 10. Fonti scientifiche verificate e uso consigliato

- [Lewis et al., Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks](https://arxiv.org/abs/2005.11401): fonte fondativa. Distinguere il modello originale addestrato con retriever dalla pipeline applicativa moderna realizzata nel progetto.
- [W3C, RDF 1.1 Primer](https://www.w3.org/TR/rdf11-primer/): modello RDF e serializzazioni; la versione richiamata nell'introduzione è una Working Group Note.
- [W3C, OWL 2 Primer, Second Edition](https://www.w3.org/TR/owl2-primer/): classi, proprietà e semantica delle ontologie.
- [Edge et al., From Local to Global](https://arxiv.org/abs/2404.16130): confronto con GraphRAG basato su sintesi di comunità. Il preprint nasce nel 2024 e ha una revisione del 2025; in bibliografia indicare coerentemente la versione consultata.
- [Asai et al., Self-RAG](https://arxiv.org/abs/2310.11511): riferimento per discutere recupero e critica delle risposte. Non attribuire al prototipo il training o i token di riflessione specifici del metodo.
- [Yan et al., Corrective Retrieval Augmented Generation](https://arxiv.org/abs/2401.15884): confronto concettuale con valutazione del recupero e azioni correttive. Non descrivere la piattaforma come implementazione integrale di CRAG.

Questa è una selezione iniziale verificata, non una revisione sistematica della letteratura. Prima della stesura finale serviranno fonti specifiche anche per embedding, chunking gerarchico, reranking, RRF e metriche, con metadati bibliografici completi.
