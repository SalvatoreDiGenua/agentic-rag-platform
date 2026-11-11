# Consegna Smart Collections

## 1. Architettura implementata

Implementate le quattro fasi di `prompt.md`: raccolte e isolamento, metadati
automatici, Ontology Learning con approvazione e valutazione riproducibile.
Il lavoro resta su `feat/smart-collections-ontology`. Nessun nuovo branch,
merge, commit o cancellazione del database applicativo.

Ho applicato l'indicazione specifica sugli upload della sezione 8: documenti
e conversazioni possono appartenere allo spazio indipendente, identificato da
`collection_id = NULL`. Questo costituisce l'eccezione esplicita ai criteri
che richiedono una raccolta per ciascun documento e conversazione. Lo spazio
indipendente usa Vector RAG; non partecipa al grafo automatico o alle ontologie.

API, upload, chunking, embedding, streaming, citazioni e grounding conservano
lo stack esistente. I repository di retrieval ricevono lo scope prima di
costruire gli strumenti. PostgreSQL conserva anche i job asincroni.

## 2–3. File aggiunti e modificati

L'inventario completo, escluso il `prompt.md` fornito dall'utente, è in fondo
a questo report. Le responsabilità principali sono:

| Area                  | File                                                                                                           |
| --------------------- | -------------------------------------------------------------------------------------------------------------- |
| Schema e contratti    | `database/collection.py`, FK documenti/conversazioni, `models/collection.py`, `models/ontology.py`, bootstrap. |
| CRUD e job            | API/dependency/repository collection, `services/collection.py`, `collection_jobs.py`, lifespan.                |
| Confini dei retrieval | `dependencies/scope.py`, repository documenti/conversazioni, retrieval e contesto agente.                      |
| Ontologie e grafi     | `domain_ontology.py`, extraction, RDF, indexing, repository/retrieval grafo e API stato.                       |
| Frontend              | Feature collections/editor, documenti, chat/sessione/cronologia, toolbar lingua, API rigenerate e traduzioni.  |
| Valutazione           | Test unitari/integrazione, benchmark a cinque regimi e riferimento ontologico sintetico.                       |

## 4. Nuovo schema PostgreSQL

Nuove tabelle `collections`, `collection_ontologies`, `collection_jobs`.
Documenti e conversazioni hanno FK indicizzate verso le raccolte. Le versioni
sono univoche nella raccolta; un indice parziale ammette una sola ontologia
`approved`. Le FK propagano la cancellazione ai dati dipendenti. Gli eventi
usano timestamptz; schema ontologico, keyword e metadati usano JSONB.

Il bootstrap registra tutti i modelli e crea lo schema con
`Base.metadata.create_all()`. Rimosso il precedente aggiornamento incrementale
di `agent_settings`: il nuovo schema richiede un database preparato vuoto.
Schema dettagliato: [SMART_COLLECTIONS.md](SMART_COLLECTIONS.md).

## 5. API introdotte

CRUD sotto `/collections`; elenco e upload multiplo sotto
`/collections/{id}/documents`; rigenerazione metadata; proposta, elenco,
modifica, approvazione e rifiuto delle versioni ontologiche; reindicizzazione
della raccolta. Creazione/elenco conversazioni e ricerca diretta accettano
`?collection_id=UUID`. I turni ricavano lo scope dal database; un conflitto
esplicito riceve 409. Il download con scope esplicito ne verifica il confine.

Il contratto è esportato in `backend/openapi.smart-collections.json`; il client
Angular è stato rigenerato con OpenAPI Generator, senza editing dei contratti
generati. L'export finale coincide con quello usato dalla generazione.

## 6. Funzionalità frontend

Elenco/dettaglio raccolte, upload con progresso/esito per PDF, metadati e
rigenerazione, editor strutturato di classi/proprietà/gerarchie/domain/range,
evidenze, selezione versioni, salvataggio/approvazione/rifiuto e stato del grafo.
Le versioni approvate sono in sola lettura. Chat e cronologia mostrano la
raccolta persistita; le code delle nuove chat restano separate per raccolta.
Restano disponibili documenti e chat indipendenti. Le azioni usano
ngx-request-lock; testi e stati hanno traduzioni italiane e inglesi.

## 7. Pipeline Smart Metadata

Upload e accodamento dei job condividono la transazione. Il worker usa lease,
heartbeat, revisione, retry limitati e recupero delle esecuzioni interrotte.
Il campionamento seleziona fino a 20 documenti distribuiti nel corpus, incluso
il più recente, con budget ripartito di 36.000 caratteri. Structured output
Pydantic produce nome, descrizione e keyword dallo stesso gateway della chat.
I campi manuali restano protetti. I valori vuoti alla creazione restano
automatici; una cancellazione esplicita tramite PATCH resta manuale.

## 8. Pipeline Ontology Learning

Il job propone uno schema di dominio con classi, relazioni, gerarchie,
sinonimi e quote. Pydantic verifica identificatori, duplicati, riferimenti e
cicli. Le evidenze devono corrispondere a pagine della raccolta. RDFLib usa
namespace scelti dal server e serializza i testi come literal. La proposta
non si attiva da sola. Il vocabolario passato all'estrattore esclude le
evidenze di definizione e limita i descrittori per contenere il contesto LLM.

## 9. Versionamento e reindicizzazione

Approvazione, precedente versione `superseded`, puntatore attivo e nuovo job
condividono una transazione con lock sulla raccolta. Il grafo usa versione `1`
per la base o UUID della versione approvata. L'indicizzazione blocca raccolta
e documento per pubblicare il tentativo e prima di scrivere lo snapshot.
Token, versione e appartenenza impediscono scritture obsolete. Il rebuild
riusa gli embedding ed elabora solo snapshot mancanti/incompatibili della
raccolta. La reindicizzazione manuale del PDF invalida anche i tentativi in
corso e accoda lavoro persistente.

## 10. Modifiche RAG

Vector applica lo scope SQL prima dei candidati e usa scansione HNSW iterativa.
Anche letture per UUID, genitori e visualizzazione vettoriale rispettano lo scope.
Graph carica solo il corpus della raccolta e include nel limite di memoria
l'ontologia attiva. Esclude corpus incompleti o misti. Hybrid conserva RRF e
segnala il fallback vettoriale. Il salvataggio delle citazioni rifiuta chunk
esterni alla conversazione. `v1.ttl` resta invariato. I predicati di dominio
ricevono controlli di classi/domain/range e ranking dalle etichette approvate.

## 11. Verifiche e risultati

| Verifica                                                                              | Esito osservato                                                                                                                                                    |
| ------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Suite backend completa, PostgreSQL18/pgvector isolato                                 | **284 passati**, 13 avvisi di deprecazione LangSmith/Python3.14, nessun test saltato.                                                                              |
| Bootstrap effettivo su database nuovo + diagnostica                                   | Completato; pgvector e tabelle presenti.                                                                                                                           |
| Vector/Graph/Hybrid con due raccolte sovrapposte                                      | Passati; nessuna evidenza della raccolta esterna.                                                                                                                  |
| UUID esterni, registry grounding, citazioni, concorrenza approvazioni e cancellazione | Passati nei test di integrazione PostgreSQL.                                                                                                                       |
| Ruff sui file Python modificati/nuovi                                                 | Check e formattazione passati; configurati i marker FastAPI come chiamate dichiarative per Bugbear.                                                                |
| Contratto OpenAPI finale                                                              | Invariato rispetto al client rigenerato.                                                                                                                           |
| Docker Compose                                                                        | `docker compose config --quiet` completato.                                                                                                                        |
| Angular production build e ESLint                                                     | Passati tramite MCP Angular CLI.                                                                                                                                   |
| Vitest frontend                                                                       | **65 passati** in 17 file.                                                                                                                                         |
| Browser desktop/mobile e Lighthouse snapshot                                          | Flussi CRUD/ontologia/chat verificati; documenti e ontologia: accessibilità, best practices, SEO e agentic browsing 100, zero audit falliti negli stati osservati. |

La verifica successiva con `docker compose up -d --build` ha avviato database,
backend e frontend, tutti `healthy`. Health diretto, health attraverso Nginx e
pagina frontend rispondono HTTP 200. Nell'immagine Docker Python 3.13 sono
passati **262 test unitari**, inclusi due test di regressione sulle annotazioni.
Questa suite non usa il database applicativo.

La suite usa LLM ed embedding simulati e deterministici. Il browser ha usato
l'API reale con PostgreSQL isolato e sostituti deterministici per metadata,
proposte ed estrazione RDF. Il catalogo della chat è stato verificato nel
flusso reale; non costituisce una misura qualitativa delle risposte.
La build segnala avvisi sui budget: bundle iniziale 743,44 kB rispetto alla
soglia di avviso di 500 kB, stili citazioni 6,17 kB e markdown chat 4,88 kB
rispetto a 4 kB. Le soglie di errore non sono superate. Il codice delle
raccolte è lazy loaded. [Evidenze frontend](SMART_COLLECTIONS_FRONTEND_NOTES.md).

Il bootstrap di prova e la suite hanno usato database separati da quello
applicativo. I processi browser/API/frontend di prova sono stati arrestati;
anche il container PostgreSQL temporaneo è stato arrestato conservando i dati.

## 12. Limiti e requisiti non coperti da misure reali

Lo spostamento di PDF fra raccolte, facoltativo nel prompt, non ha endpoint.
Il campionamento è limitato a 20 documenti. Ogni processo worker esegue un job
alla volta; il lease coordina processi multipli. Un'operazione sincrona può
continuare durante lo shutdown. L'autorizzazione conserva il workspace
condiviso e la selezione globale della modalità RAG.

I benchmark coprono i cinque regimi e confrontano ontologie con annotazioni
manuali, ma non sono stati eseguiti esperimenti comparativi con provider/corpus
reali. Il confronto lessicale delle risposte è una metrica euristica.
Precision/recall strutturali richiedono ID ontologici allineati manualmente.
Non vengono dichiarati miglioramenti qualitativi non misurati.

## 13–14. Avvio Docker e inizializzazione

L'operatore prepara un database vuoto e configura `backend/.env` seguendo
il README. Dalla root:

```sh
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 backend
```

Il container esegue `python -m app.database.initialize_db` prima di Uvicorn.
Per un processo locale, esegui quel modulo da `backend/`, poi
`python -m app.database.check_connection` e `python -m uvicorn app.main:app`.
Lo stack applicativo Docker è stato ricostruito e avviato durante la successiva
verifica dell'errore di startup ed è stato lasciato operativo. La verifica
iniziale del database aveva usato un container PostgreSQL separato e temporaneo.

L'avvio con Python 3.13 ha rivelato un conflitto fra il metodo
`CollectionRepository.list()` e il tipo built-in `list` nelle annotazioni dei
metodi successivi. L'import si arrestava con
`TypeError: 'function' object is not subscriptable`. Il repository ora usa
`from __future__ import annotations`. Due test con `get_type_hints` verificano
che `documents` e `samples` risolvano i tipi corretti anche nell'ambiente locale
Python 3.14, che differisce nella valutazione delle annotazioni.

## 15. Verifiche manuali residue

Sul database applicativo nuovo, configurare il gateway reale e caricare un
piccolo corpus: controllare qualità del nome, adeguatezza semantica della
proposta, correzioni/approvazione e citazioni nelle tre modalità. Eseguire poi
il benchmark generico e quello di dominio sul medesimo corpus e conservare
report, hash e configurazione. I comandi sono nelle
[note della valutazione](SMART_COLLECTIONS_GRAPH_NOTES.md).

Chrome DevTools ha rifiutato il caricamento di file locali per i propri root
configurati: il PDF del browser è stato caricato via API reale, mentre il
trasporto upload frontend è coperto dai test automatici. Le schermate sono
state esaminate inline; il salvataggio screenshot era soggetto allo stesso
limite del server MCP.

## Inventario dei file

### Aggiunti

- `backend/tests/test_collection_repository_annotations.py`

- `backend/app/api/collections.py`
- `backend/app/database/collection.py`
- `backend/app/dependencies/collection.py`
- `backend/app/dependencies/scope.py`
- `backend/app/knowledge_graph/domain_ontology.py`
- `backend/app/models/collection.py`
- `backend/app/models/ontology.py`
- `backend/app/repositories/collection.py`
- `backend/app/services/collection.py`
- `backend/app/services/collection_jobs.py`
- `backend/benchmarks/synthetic_ontology_reference.json`
- `backend/openapi.smart-collections.json`
- `backend/tests/integration/test_collection_isolation.py`
- `backend/tests/test_collection_scope.py`
- `backend/tests/test_collections.py`
- `backend/tests/test_domain_ontology_graph.py`
- `docs/SMART_COLLECTIONS.md`
- `docs/SMART_COLLECTIONS_BACKEND_NOTES.md`
- `docs/SMART_COLLECTIONS_FRONTEND_NOTES.md`
- `docs/SMART_COLLECTIONS_GRAPH_NOTES.md`
- `docs/SMART_COLLECTIONS_PLAN.md`
- `docs/SMART_COLLECTIONS_REPORT.md`
- `frontend/src/app/api/api/collections.service.ts`
- `frontend/src/app/api/model/collection.ts`
- `frontend/src/app/api/model/collectionCreate.ts`
- `frontend/src/app/api/model/collectionUpdate.ts`
- `frontend/src/app/api/model/ontologyClass.ts`
- `frontend/src/app/api/model/ontologyEvidence.ts`
- `frontend/src/app/api/model/ontologyProposal.ts`
- `frontend/src/app/api/model/ontologyRelation.ts`
- `frontend/src/app/api/model/ontologySchema.ts`
- `frontend/src/app/features/collections/collections.html`
- `frontend/src/app/features/collections/collections.spec.ts`
- `frontend/src/app/features/collections/collections.ts`
- `frontend/src/app/features/collections/ontology-editor.html`
- `frontend/src/app/features/collections/ontology-editor.spec.ts`
- `frontend/src/app/features/collections/ontology-editor.ts`

### Modificati

- `README.md`
- `backend/README.md`
- `backend/app/agents/context.py`
- `backend/app/agents/langchaing_rag.py`
- `backend/app/api/chat.py`
- `backend/app/api/conversations.py`
- `backend/app/api/documents.py`
- `backend/app/api/knowledge_graph.py`
- `backend/app/database/conversation.py`
- `backend/app/database/document.py`
- `backend/app/database/initialize_db.py`
- `backend/app/dependencies/chat.py`
- `backend/app/dependencies/document.py`
- `backend/app/dependencies/retrieval.py`
- `backend/app/knowledge_graph/extraction.py`
- `backend/app/knowledge_graph/graph_retrieval.py`
- `backend/app/knowledge_graph/indexing.py`
- `backend/app/knowledge_graph/rdf.py`
- `backend/app/knowledge_graph/repository.py`
- `backend/app/main.py`
- `backend/app/models/conversation.py`
- `backend/app/models/document.py`
- `backend/app/repositories/conversation/postgres.py`
- `backend/app/repositories/conversation/repository.py`
- `backend/app/repositories/document/postgres.py`
- `backend/app/services/document.py`
- `backend/app/services/retrieval.py`
- `backend/benchmarks/graph_rag.py`
- `backend/pyproject.toml`
- `backend/tests/integration/test_postgres_repository.py`
- `backend/tests/test_document_validation.py`
- `backend/tests/test_documents_bulk.py`
- `backend/tests/test_graph_benchmark.py`
- `backend/tests/test_initialize_db.py`
- `docs/GRAPH_RAG_ARCHITECTURE.md`
- `frontend/README.md`
- `frontend/public/i18n/en.json`
- `frontend/public/i18n/it.json`
- `frontend/src/app/api/.openapi-generator/FILES`
- `frontend/src/app/api/api/api.ts`
- `frontend/src/app/api/api/chat.service.ts`
- `frontend/src/app/api/api/conversations.service.ts`
- `frontend/src/app/api/api/documents.service.ts`
- `frontend/src/app/api/api/knowledgeGraph.service.ts`
- `frontend/src/app/api/api/retrieval.service.ts`
- `frontend/src/app/api/model/conversation.ts`
- `frontend/src/app/api/model/conversationMessage.ts`
- `frontend/src/app/api/model/documentGetResponse.ts`
- `frontend/src/app/api/model/documentSummary.ts`
- `frontend/src/app/api/model/models.ts`
- `frontend/src/app/app.routes.ts`
- `frontend/src/app/core/models/chat.ts`
- `frontend/src/app/core/services/chat/chat-message-sender.spec.ts`
- `frontend/src/app/core/services/chat/chat-message-sender.ts`
- `frontend/src/app/core/services/chat/chat-session.ts`
- `frontend/src/app/core/services/documents/document-upload.ts`
- `frontend/src/app/features/chat/chat.html`
- `frontend/src/app/features/chat/chat.spec.ts`
- `frontend/src/app/features/chat/chat.ts`
- `frontend/src/app/features/documents/document-graph-status.ts`
- `frontend/src/app/features/documents/documents.html`
- `frontend/src/app/features/documents/documents.spec.ts`
- `frontend/src/app/features/documents/documents.ts`
- `frontend/src/app/features/shell/shell.ts`
- `frontend/src/app/shared/components/chat-history/chat-history.html`
- `frontend/src/app/shared/components/chat-history/chat-history.spec.ts`
- `frontend/src/app/shared/components/chat-history/chat-history.ts`
- `frontend/src/app/shared/components/menu/menu.html`
- `frontend/src/app/shared/components/menu/menu.ts`
- `frontend/src/app/shared/components/toolbar/toolbar.html`
- `frontend/src/app/shared/components/toolbar/toolbar.spec.ts`
- `frontend/src/app/shared/components/toolbar/toolbar.ts`
- `frontend/src/app/shared/services/chat-history-store.ts`
- `frontend/tsconfig.spec.json`
