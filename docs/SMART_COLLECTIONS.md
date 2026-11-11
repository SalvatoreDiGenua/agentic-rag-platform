# Smart Collections

Le raccolte separano i domini documentali, le chat e i Knowledge Graph. Puoi
caricare PDF in una raccolta vuota, ottenere metadati automatici e proporre
un'ontologia di dominio. L'ontologia entra in uso dopo la tua approvazione.
I PDF caricati senza raccolta restano nello spazio indipendente: usano la
ricerca vettoriale e non attivano il grafo o l'apprendimento ontologico.

## Schema e avvio

`app.database.initialize_db` abilita pgvector e usa `Base.metadata.create_all()`
su un database nuovo. L'operatore prepara il database vuoto prima dell'avvio;
questa funzionalità non cancella il database e non converte schemi precedenti.

| Tabella | Campi e vincoli principali |
| --- | --- |
| `collections` | UUID, nome, descrizione, keyword JSONB, origine nome, campi manuali, stati/errori metadata/ontology/reindex, riferimento ontologico attivo, timestamptz. |
| `documents`, `conversations` | FK `collection_id` indicizzata con cancellazione a cascata. `NULL` identifica lo spazio indipendente. |
| `collection_ontologies` | UUID, FK raccolta, versione intera positiva univoca, stato, schema JSONB, Turtle, metadati di generazione e timestamptz. Indice parziale: una sola versione `approved` per raccolta. |
| `collection_jobs` | Un job per raccolta/tipo, revisione UUID, lease UUID/scadenza, tentativi, data di disponibilità e ultimo errore. |
| `conversation_routing_decisions` | Una decisione per conversazione, FK a cascata, modalità, motivo, modello, latenza e candidati in JSONB. Creata con `create_all()` senza modificare le colonne delle tabelle esistenti. |

La cancellazione della raccolta elimina documenti, pagine, chunk, grafi,
conversazioni, versioni e job collegati. Il frontend richiede conferma.
L'autorizzazione conserva il workspace condiviso esistente fra utenti autenticati.

Dalla root, con `backend/.env` configurato come indicato nel README:

```sh
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 backend
```

Il container backend inizializza lo schema prima di Uvicorn. Per inizializzare
un database vuoto con il processo locale, da `backend/`:

```sh
python -m app.database.initialize_db
python -m app.database.check_connection
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## API e interfaccia

Le route usano autenticazione e controlli dell'origine già presenti.

| Operazione | Endpoint |
| --- | --- |
| Creazione/elenco | `POST /collections`, `GET /collections` |
| Dettaglio/modifica/cancellazione | `GET/PATCH/DELETE /collections/{id}` |
| Elenco/upload documenti | `GET/POST /collections/{id}/documents` |
| Metadati automatici | `POST /collections/{id}/metadata/regenerate` |
| Versioni e nuova proposta | `GET /collections/{id}/ontologies`, `POST .../ontologies/propose` |
| Modifica bozza | `PATCH /collections/{id}/ontologies/{ontology_id}` con `OntologySchema` |
| Approvazione/rifiuto | `POST .../ontologies/{ontology_id}/approve`, `POST .../reject` |
| Reindicizzazione | `POST /collections/{id}/reindex` |

L'upload usa gli stessi controlli PDF e risultati NDJSON dei documenti
indipendenti: massimo 10 file, 20 MiB per PDF e 50 MiB complessivi per batch.
I documenti ricevono lo scope prima dell'indicizzazione. La transazione di
upload salva anche i job necessari, così il riavvio può recuperarli.

Il frontend mantiene Angular Material, Transloco e ngx-request-lock. Il
dettaglio della raccolta separa documenti, informazioni, ontologia e chat.
L'editor usa classi e relazioni tipizzate, con riferimenti controllati; le
versioni approvate restano immutabili. Il client TypeScript deriva dall'OpenAPI.

## Scope della chat e dei retrieval

Una nuova chat parte in modalità **Automatico**. Il menu compatto accanto al
titolo consente una scelta manuale della raccolta o dello spazio indipendente.
Dopo l'avvio mostra il contesto salvato e permette di aprire una nuova chat.

`POST /conversations/start` riceve `query`, `mode` (`automatic` o `manual`) e
`collection_id` (UUID o `null`, consentito solo in modalità manuale). In modalità
automatica confronta la prima domanda con i metadati delle raccolte non vuote.
La chiamata LLM usa il gateway esistente, un timeout di 30 secondi e output
strutturato; la connessione DB viene rilasciata prima della richiesta al modello.
Il catalogo è limitato a 100 raccolte, con nomi, descrizioni e keyword troncati;
cataloghi più grandi richiedono una scelta manuale. I documenti indipendenti
contribuiscono solo con il numero di PDF e fino a cinque nomi di file.

La risposta ha `status`: `selected`, `ambiguous`, `no_match` o `unavailable`.
Solo `selected` crea una conversazione, con scope e traccia della decisione nella
stessa transazione. Gli altri stati restituiscono candidati senza avviare il RAG:
il frontend conserva la domanda e la invia dopo la scelta manuale. Identificativi
inventati, errori del provider e risposte malformate richiedono una scelta esplicita.
Senza raccolte non vuote, si apre lo spazio indipendente senza chiamare il modello.
La modalità manuale salta sempre il modello, anche con `collection_id: null`.
La traccia non contiene la domanda né documenti e non interpreta la fiducia del
modello come probabilità calibrata. La precisione sul corpus AI Act va misurata
con domande rappresentative; i test deterministici verificano il flusso applicativo.

`POST /conversations?collection_id=UUID` crea una chat contestualizzata e
`GET /conversations?collection_id=UUID` filtra la cronologia. I turni successivi
usano lo scope persistito. Un parametro in conflitto riceve HTTP 409.
`POST /retrieval?collection_id=UUID` esegue una ricerca nella raccolta.
L'assenza del parametro seleziona lo spazio indipendente.

Il repository della richiesta filtra in SQL documenti, pagine, chunk e genitori.
Il vincolo precede ranking e limite dei candidati. La stessa istanza vincolata
alimenta gli strumenti dell'agente e il registro del grounding. Il salvataggio
delle citazioni rifiuta chunk esterni alla raccolta della conversazione.
Gli accessi documentali amministrativi conservano il workspace condiviso;
un parametro di scope esplicito impone quel confine anche sui download.

Vector RAG conserva embedding, coseno, HNSW, soglie e reranking. Le query con
scope impostano nella transazione `hnsw.iterative_scan = strict_order` e
`hnsw.ef_search = 100`, con pgvector 0.8 o successivo. Questa scelta aiuta a
riempire i candidati con filtri selettivi; il recall resta da misurare sul corpus.

GraphRAG carica solo gli snapshot della raccolta. Tutti i documenti devono
avere la versione attiva, altrimenti restituisce `graph_incompatible`.
Hybrid conserva RRF con costante 60 e usa il vettoriale durante il rebuild,
segnalando il fallback. GraphRAG puro segnala l'assenza di evidenze a grafo.
Il limite configurato include snapshot Turtle e ontologia di dominio.

## Metadati automatici

Il worker nel lifespan FastAPI seleziona job PostgreSQL con
`FOR UPDATE SKIP LOCKED`. Usa lease di 120 secondi, heartbeat ogni 30 secondi
e al massimo tre tentativi con attesa crescente. Revisione e token di lease
impediscono a un job sostituito di pubblicare il risultato. Il polling recupera
i lease scaduti dopo un'interruzione. Le chiamate LLM avvengono fuori transazione.

Il campionamento sceglie prima, metà e ultima pagina di un massimo di
20 documenti distribuiti nel corpus, includendo il più recente. Ripartisce
36.000 caratteri tra documenti e pagine. Nome, descrizione e keyword arrivano
come structured output Pydantic dal gateway già configurato per la chat.
I campi modificati dall'utente restano protetti, anche durante la rigenerazione.
Le modifiche ai metadati non ricalcolano embedding o grafi.

## Ontology Learning e versioni

La proposta contiene classi, proprietà, gerarchie, sinonimi ed evidenze.
La validazione rifiuta identificatori arbitrari, duplicati, cicli e riferimenti
inesistenti. Una citazione deve corrispondere a una pagina della raccolta.
RDFLib converte lo schema validato in Turtle sotto namespace scelti dal server.
Il testo del modello diventa un literal; non produce codice o query eseguibili.

L'utente modifica una proposta `draft`, quindi approva o rifiuta. L'approvazione
blocca la raccolta e aggiorna stato, riferimento attivo, precedente versione
`superseded` e job di reindicizzazione nella stessa transazione. Una nuova
proposta non diventa attiva da sola. La verifica strutturale non dimostra
correttezza semantica: occorre la revisione del dominio.

L'ontologia base `v1.ttl` resta invariata. Senza una versione di dominio approvata
la raccolta usa il vocabolario generico. L'estrattore riceve classi e predicati
ammessi e verifica tipo, gerarchia, domain e range prima di scrivere RDF.
Le etichette delle proprietà alimentano il ranking senza regole specifiche
per AI Act o altri domini.

Gli URI includono lo scope di raccolta. I concetti generici composti possono
collegare PDF della stessa raccolta. Nomi ambigui e istanze di dominio restano
documentali salvo una descrizione identificativa coincidente e supportata.
I fatti dichiarati conservano pagina, chunk, quote e offset; l'inferenza
OWL-RL restituisce un delta e il retrieval cita le premesse documentali.

La versione dello snapshot è `1` per la base oppure l'UUID dell'ontologia
approvata. La reindicizzazione elabora solo documenti con snapshot mancanti
o incompatibili della raccolta e riusa gli embedding. Prima del commit controlla
raccolta, versione e token del tentativo. La reindicizzazione esplicita di un
documento invalida snapshot e tentativo e accoda lavoro persistente.

## Test e valutazione

Da `backend/`, usa un database PostgreSQL dedicato ai test e imposta
`TEST_DATABASE_URL`, poi esegui `python -m pytest -q tests`. I test LLM usano
implementazioni simulate. Le fixture verificano anche due raccolte con
vocabolario sovrapposto, UUID esterni, concorrenza e cancellazione a cascata.

Il benchmark supporta `--collection-id`, `--ontology-regime`,
`--expected-ontology-id` e cinque condizioni: `vector`, `graph-generic`,
`hybrid-generic`, `graph-domain`, `hybrid-domain`. Le condizioni generiche e
di dominio si eseguono separatamente sul medesimo corpus prima e dopo
l'approvazione umana. Il runner verifica che l'ontologia non cambi durante
la misura e ripristina la precedente modalità di ricerca.

Precision@k, recall@k, latenza, accuratezza delle citazioni, completezza delle
evidenze e confronto lessicale delle risposte accompagnano categoria e trace
multi-hop/multi-documento. `--ontology-reference` confronta schema candidato
e riferimento annotato tramite precision/recall di classi, proprietà e gerarchie,
e correttezza di domain/range. Gli ID equivalenti devono essere allineati
dall'annotatore. Queste misure strutturali non sostituiscono il giudizio semantico.
Comandi ed esempi: [note del benchmark](SMART_COLLECTIONS_GRAPH_NOTES.md).

## Limiti

Il campionamento seleziona al massimo 20 documenti. Ogni processo worker
esegue un job per volta; il lease coordina più processi. Le operazioni sincrone
già avviate possono continuare durante lo shutdown. Lo spostamento di PDF fra
raccolte non ha un endpoint in questa versione. Le scansioni richiedono OCR
a monte. La scelta globale della modalità RAG resta condivisa fra utenti.
Le prestazioni su gateway e corpus reali richiedono un esperimento dedicato;
questa implementazione non dichiara miglioramenti qualitativi non misurati.
