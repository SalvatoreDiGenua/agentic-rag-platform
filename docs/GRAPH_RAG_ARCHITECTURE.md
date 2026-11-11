# Agentic GraphRAG ibrido

Le raccolte delimitano documenti, conversazioni, vocabolario e snapshot RDF.
[Smart Collections](SMART_COLLECTIONS.md) descrive schema, API, job persistenti,
approvazione/versionamento e benchmark nei cinque regimi.

La piattaforma indicizza i PDF in PostgreSQL con pgvector. Il chunking
gerarchico conserva estratti originali, identificativi di pagina e offset in
`source_spans`. Il retrieval vettoriale recupera i chunk con reranking e
può espandere il contesto ai chunk genitori. LangGraph e LangChain condividono
la ricerca nella base di conoscenza e il controllo delle risposte sulle fonti.

L'indice semantico per PDF espone relazioni esplicite che si possono seguire
tra concetti e documenti. La ricerca vettoriale ordina i passaggi per affinità
con la domanda. La ricerca a grafo parte invece dalle entità menzionate e
risale dai fatti alle pagine che li documentano. La modalità ibrida combina
le due graduatorie prima della valutazione delle fonti.

```mermaid
flowchart LR
    PDF[PDF] --> Index[Chunking ed embedding]
    Index --> DB[(PostgreSQL e pgvector)]
    DB --> Build[Estrazione di entità e relazioni]
    Build -->|Turtle| DB
    UI[Chat Angular] --> API[FastAPI]
    API --> Agent[LangGraph o LangChain]
    Agent --> Select[Dispatcher per richiesta]
    Select --> Vec[Retrieval vettoriale]
    Select --> Graph[Retrieval SPARQL e OWL-RL]
    DB --> Vec
    DB --> Graph
    Vec --> RRF[Ranking e fusione RRF]
    Graph --> RRF
    RRF --> Ground[Valutazione, risposta e grounding]
    Ground -->|Risposta e citazioni| UI
```

## Ontologia e provenienza

L'ontologia Turtle v1 definisce `Document`, `Page`, `Chunk`, `Entity`,
`Concept`, `Relation` ed `Evidence`. Il namespace rimane stabile tra le
versioni. Gli identificativi di documenti, pagine e chunk derivano dagli UUID
esistenti. Gli identificativi delle entità derivano da tipo, nome normalizzato
e, per le entità nominate di una sola parola, documento. I concetti e i nomi
composti possono condividere un URI quando tipo e grafia normalizzata
coincidono. La normalizzazione usa Unicode NFKC, case folding e spazi uniformi.
L'acronimo diventa un'etichetta alternativa se lo stesso chunk documenta
esplicitamente la forma `Nome Completo (NC)`, le iniziali corrispondono e
l'espansione candidata è univoca per quel tipo.

Ogni fatto è rappresentato sia come tripla sia come nodo `Relation` con
`rdf:subject`, `rdf:predicate` e `rdf:object`. La relazione collega ogni
evidenza disponibile con `kg:hasEvidence`. Ogni evidenza identifica il
documento, la pagina e il chunk, con testo e offset originali. Quando più
documenti condividono lo stesso fatto, l'unione dei loro grafi conserva tutte
le fonti perché gli URI delle evidenze includono gli identificativi della fonte.

Il vocabolario di estrazione ammette `relatedTo`, `partOf`, `requires`,
`uses`, `hasException` e `hasConcept`. OWL-RL ricava `hasPart` come inversa
di `partOf` e riconosce un `Concept` anche come `Entity`. La funzione
`infer` applica la chiusura al grafo asserito e all'ontologia e restituisce
solo le nuove triple. Nel retrieval una domanda sulle parti può dare priorità
a un'inversa inferita nel vicinato. La fonte restituita è quella della
premessa `partOf`. Le ontologie di dominio approvate estendono la base senza
modificare `v1.ttl`: classi e proprietà validate arrivano dal vocabolario della
raccolta, e il ranking considera le etichette dei predicati dinamici.

## Indicizzazione e persistenza

```mermaid
flowchart TD
    A[Commit di chunk e job della raccolta] --> Q[Worker con lease persistente]
    Reindex[CLI o reindicizzazione API] --> B[Confronto degli estratti con le pagine]
    Q --> B
    B --> C[Estrazione strutturata tramite gateway LLM]
    C --> D[Validazione Pydantic, predicati e citazioni]
    D --> E[RDF con URI stabili e fonti]
    E --> F[Upsert atomico e stato ready]
    C -->|Errore o timeout| H[Stato failed e snapshot precedente]
```

Il gateway riceve solo gli estratti verificati e istruzioni che trattano il
PDF come dato. La citazione deve comparire testualmente in un estratto e
menzionare le entità coinvolte. Per i chunk storici privi di `source_spans`
è richiesto un riscontro esatto e univoco del chunk nella pagina associata.
Il sistema scarta relazioni senza riferimenti validi. Un errore del gateway
o di schema interrompe l'indicizzazione del singolo documento prima della
scrittura. La verifica lessicale della citazione può ancora accettare una
relazione semanticamente errata. Le citazioni devono stare in un singolo
estratto di pagina.

`document_knowledge_graphs` conserva una riga Turtle con versione
dell'ontologia per documento. `document_graph_index_attempts` conserva
l'ultimo tentativo, lo stato, la durata, il numero di triple e i token se
riportati dal gateway. La versione del tentativo e il suo UUID impediscono
a una reindicizzazione superata di sostituire il risultato più recente.
La scrittura dello snapshot e dello stato `ready` è atomica. Il bootstrap
crea entrambe le tabelle quando mancano. Le chiavi esterne con
`ON DELETE CASCADE` eliminano snapshot e stato del PDF cancellato.

L'upload salva i job insieme al documento. Per una domanda con un PDF allegato
nella stessa richiesta, il grafo del PDF diventa disponibile in un turno
successivo. Il worker gira nel processo FastAPI e recupera i job interrotti
dopo la scadenza del lease. I PDF indipendenti non attivano il grafo automatico.
Un tentativo ancora in corso dopo 12 minuti viene mostrato come `stale`.
Il repository carica solo snapshot compatibili con l'ontologia attiva della
raccolta. L'approvazione accoda la reindicizzazione degli snapshot incompatibili,
riusando chunk ed embedding. Durante il rebuild Hybrid usa il fallback vettoriale.

## SPARQL, ranking e grounding

`graph_retrieval.py` confronta la domanda con etichette normalizzate.
La prima query SPARQL cerca le relazioni dichiarate adiacenti al nodo
parametrizzato `?seed`. La seconda risale da un nodo `?fact` a documento,
pagina, chunk, citazione e offset. Il traversal visita i nodi una volta,
fino a due livelli. Le query fissano il numero di archi per nodo e di fonti
per fatto. Il risultato è ordinato per distanza, corrispondenza del
predicato, vicinanza alle altre entità della domanda e URI stabile.
Vengono restituiti i chunk originali con i loro `source_spans`.

- `vector` usa embedding, ranking e reranking esistenti. In LangGraph
  recupera i chunk genitori quando opportuno.
- `graph` usa il grafo in autonomia. Una domanda senza entità collegate
  o senza passaggi validi restituisce zero evidenze.
- `hybrid` applica Reciprocal Rank Fusion con costante 60 e deduplicazione
  per UUID. Sommare i reciproci dei ranghi permette di combinare i due
  canali senza confrontare la similarità vettoriale con il punteggio a grafo.
  Se un canale non produce risultati, si usa l'altro e se ne registra il motivo.

La modalità è fissata dalla richiesta e non dal modello. Il tool condiviso
registra i risultati nello stesso contesto usato per grading, lettura di
pagina, grounding e citazioni. I trace mostrano la modalità richiesta e
quella effettiva per le ricerche a grafo e ibride. Il routing può rispondere
direttamente a richieste che non dipendono dai documenti. In LangGraph una
decisione `direct` richiede anche `direct_reason`: `social`, `clarification`
oppure `explicit_general`. L'ultima categoria richiede una richiesta esplicita
di risposta generale/senza PDF: una domanda ampia sul dominio resta `search`.
Una decisione diretta senza motivo valido passa alla ricerca, come gli altri
output di routing non validi.

## Esecuzione

Da `backend/`, con Python 3.13, PostgreSQL con pgvector e il gateway configurati.

```sh
python -m pip install -r requirements.txt
python -m app.database.initialize_db
python -m uvicorn app.main:app
```

In un secondo terminale, da `backend/`.

```sh
python -m app.knowledge_graph.indexing --document-id UUID_DEL_DOCUMENTO
python -m app.knowledge_graph.indexing
```

Il comando senza argomenti reindicizza tutti i documenti presenti. Il log
riporta UUID, numero di triple e tempo trascorso. In Docker, dopo il rebuild
del backend, il bootstrap parte all'avvio e si può indicizzare con
`docker compose exec backend python -m app.knowledge_graph.indexing`.

Le impostazioni del backend sono `GRAPH_AUTO_INDEX` (predefinito `true`),
`GRAPH_RETRIEVAL_HOPS` (1 o 2) e `GRAPH_RETRIEVAL_MAX_BYTES` (4 MiB).
Il limite di byte riguarda snapshot Turtle e ontologia attiva della sola
raccolta. Se superato, il retrieval segnala `corpus_limit`.

## API e chat

| Operazione | Contratto |
| --- | --- |
| `POST /retrieval` | Accetta domanda, numero di risultati e opzione di reranking. Restituisce chunk, latenza, modalità salvata ed effettiva, stato del grafo e canali per chunk. |
| `POST /conversations/{id}/messages/stream` | Accetta la domanda in JSON e restituisce gli eventi NDJSON, con i token osservati quando disponibili. |
| `POST /conversations/{id}/messages` | Accetta domanda e PDF facoltativo nel form multipart. |
| `GET /knowledge-graph/stats` | Numero di documenti e snapshot, dimensione, disponibilità, versione e profondità. |
| `GET /knowledge-graph/documents/{id}` | Stato del tentativo e disponibilità dello snapshot del documento. |
| `POST /knowledge-graph/documents/{id}/reindex` | Avvia il task in background e risponde con HTTP 202. |

Le route usano il cookie di sessione esistente. Per la ricerca diretta e i
messaggi delle conversazioni, il backend usa la modalità globale salvata in
PostgreSQL insieme all'agente attivo. La modalità iniziale è `vector`.
Il pannello di amministrazione legge e
salva le impostazioni tramite `GET /agent-settings` e `PUT /agent-settings`.
Il client è generato dall'OpenAPI.

## Benchmark

`backend/benchmarks/synthetic.json` descrive due PDF sintetici e sei domande
annotate. Ogni record contiene ID, categoria, domanda, risposta di
riferimento, frasi attese, fonti con documento/pagina e, ove applicabile,
percorso nel grafo. Il runner accetta anche un dataset con `corpus: real`
e gli stessi campi, preparato manualmente.

Da `backend/`, imposta `GRAPH_BENCH_USERNAME` e `GRAPH_BENCH_PASSWORD` per
la sessione. Per il corpus sintetico usa un database dedicato vuoto.

```sh
python -m benchmarks.graph_rag --collection-id UUID_RACCOLTA --ontology-regime generic --upload-synthetic --wait-seconds 600 --answers --top-k 10 --label modello-e-corpus --output benchmark-results
```

Per PDF già caricati, passa `--dataset percorso.json` e ometti
`--upload-synthetic`. Usa uno stack dedicato anche con PDF già caricati.
Il runner cambia la modalità globale per ogni serie di prove e ripristina
quella iniziale alla fine. Mantieni costanti corpus, modello, agente, profondità
e opzioni di retrieval. I nomi dei PDF annotati devono essere univoci.
`--answers` avvia una conversazione nuova per ciascuna domanda e modalità.

Il runner produce `results.json`, `retrieval.csv` e `indexing.csv`. Precision@k
divide i chunk rilevanti per k. Recall@k conta le fonti annotate distinte
ritrovate. L'accuratezza delle citazioni è la frazione di citazioni che
coincidono con documento, pagina e, se annotato, estratto. La corrispondenza
delle frasi attese è una misura lessicale della risposta e può mancare
parafrasi corrette o accettare una frase inserita in un contesto errato.
I costi sono stimati solo se sono presenti conteggi e tariffe per milione
di token. Il tempo dello snapshot misura l'indicizzazione semantica. Il
caricamento del corpus sintetico registra anche la latenza dell'upload
vettoriale, compresi HTTP, parsing del PDF e persistenza. Il report
registra latenza, modalità effettiva e stato del grafo per separare i
fallback dalle prove ibride riuscite.

## Limiti del prototipo

Il caricamento RDF in memoria è adatto a corpus piccoli. Entità omonime
con tipo e nome composto identici possono essere fuse. L'entity linking
lessicale perde parafrasi e acronimi non dichiarati. I limiti di espansione
possono escludere percorsi in nodi molto connessi. Le estrazioni devono
essere confrontate con annotazioni manuali per misurarne l'affidabilità.

I test usano dati controllati ed estrattori simulati. I risultati su
gateway e corpus reali si ottengono eseguendo il benchmark sullo stack
configurato per l'esperimento.
