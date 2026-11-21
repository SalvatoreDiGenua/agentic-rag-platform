# Audit degli embedding via OmniRoute

21 novembre 2026 · `agentic-rag-platform`

Il candidato per un pilot è **`jina-ai/jina-embeddings-v5-text-small` con `dimensions: 768`**. Ha elaborato 64 passaggi sintetici in 1,28 s di mediana, contro 11,72 s per il FastEmbed attuale e 10,48 s per il profilo locale con quattro thread. Sul campione, la qualità di retrieval alla soglia attuale è rimasta vicina a FastEmbed. Il vantaggio riguarda i batch. L'embedding di una singola domanda ha richiesto circa 341 ms via OmniRoute contro 32 ms in locale.

## Catalogo e risposte effettive

`GET /v1/embeddings` ha restituito 30 alias. Una richiesta per alias con lo stesso testo sintetico ha ottenuto **21 risposte con un vettore denso**, una risposta HTTP 200 senza il campo vettore atteso, sette `429` e un `422`. L'esito descrive questo gateway durante l'audit.

| Provider | Esito |
|---|---|
| Jina AI | Text Nano e Omni Nano hanno restituito 768 valori di default. Text Small è passato da 1.024 a 768 con `dimensions: 768`. Per ColBERT v2 la risposta 200 era priva di `data[0].embedding`. |
| Gemini | Embedding 2 ha restituito 768 valori con `dimensions: 768`. Ha completato il test di ranking e risposto `429` a tutti i tentativi del confronto di throughput. Embedding 001, che il catalogo indica a 768, ne ha restituiti 3.072 di default e ha risposto `400` a `dimensions: 768`. |
| Voyage AI | Otto alias hanno restituito un vettore; tre hanno risposto `429`. Voyage 4 Lite ha restituito 1.024 valori, e `400` con `dimensions: 768`. Voyage 3.5 Lite, elencato a 512, ne ha restituiti 1.024. |
| Upstage | Le rotte Query e Passage hanno restituito 4.096 valori. |
| Cohere | Quattro alias hanno risposto `429` e Embed v4 ha risposto `422`, anche con `input_type: search_document`. |

Per Jina ho usato `task: retrieval.passage` per i documenti e `task: retrieval.query` per le domande. Su Text Nano, i task hanno modificato i vettori rispetto alla richiesta senza task. Su Gemini 2, aggiungere `task_type: RETRIEVAL_DOCUMENT` alla richiesta con dimensione 768 ha prodotto gli stessi vettori della richiesta senza quel campo nel campione provato.

## Tempo per generare 64 embedding

I passaggi erano generati, a metà in italiano e a metà in inglese. Misuravano 156–203 token secondo il tokenizer locale, con mediana 170. I confronti usavano gli stessi input per modello. FastEmbed girava su Python 3.13 con quota Docker di quattro CPU; OmniRoute veniva misurato dal client sul loopback, includendo il tempo del gateway e del provider. I costi di parsing PDF, chunking, coda e scrittura PostgreSQL restano fuori da queste misure. Il modello locale era a caldo.

| Modello e configurazione | Batch | Tempo per 64 passaggi | Ripetizioni |
|---|---:|---:|---:|
| FastEmbed multilingual MPNet, thread automatici | 16 | 11,72 s | 2 |
| FastEmbed multilingual MPNet, 4 thread, ordinamento per lunghezza | 32 | 10,48 s | 2 |
| Jina Text Nano via OmniRoute | 16 / 32 / 64 | 2,19 / 1,41 / 1,21 s | 2 per misura |
| Jina Text Small a 768 via OmniRoute | 16 / 32 / 64 | 2,48 / 1,68 / 1,28 s | 1 / 1 / 4 |
| Jina Omni Nano via OmniRoute | 64 | 1,35 s | 1 |
| Gemini Embedding 2 a 768 via OmniRoute | 16 / 32 / 64 | `429` | 1 tentativo per batch |

I quattro batch da 64 di Jina Text Small sono riusciti in 1,01, 1,62, 1,28 e 1,29 s. La risposta JSON era circa 0,56 MB per batch e il gateway ha riportato 11.682 token inviati per batch. Per Text Nano, due richieste da 64 hanno impiegato 2,95 s in serie e 1,82 s in parallelo. È una prova breve, con connessioni separate. I limiti sostenuti, il p95 sotto carico e il costo economico non sono stati misurati.

Per sei richieste con una domanda sola, le mediane erano 32 ms in locale, 279 ms su Jina Text Nano e 341 ms su Jina Text Small. Sono tempi della sola richiesta di embedding. La ricerca vettoriale deve usare query dello stesso spazio dei vettori indicizzati, quindi questa latenza va inclusa nella prova conversazionale.

## Qualità di ricerca e soglia coseno

Ho usato [la fixture sintetica di qualificazione](../../backend/benchmarks/synthetic_qualification.json), con 60 passaggi, 40 domande con fonti attese e 10 casi di astensione. Ho calcolato il ranking esatto per coseno su una pagina per passaggio. Per i follow-up ho concatenato i turni preliminari, allo stesso modo per tutti i modelli. Il confronto esclude query planner, ricerca lessicale, grafo, HNSW e reranker.

| Modello | Recall@5 | Recall@10 | MRR | Recall@10 con soglia 0,50 |
|---|---:|---:|---:|---:|
| FastEmbed multilingual MPNet | 98,75% | 100% | 0,888 | 93,75% |
| Jina Text Nano | 100% | 100% | 0,883 | 91,25% |
| Jina Text Small a 768 | 100% | 100% | 0,892 | 95,00% |
| Jina Omni Nano | 100% | 100% | 0,883 | — |
| Gemini Embedding 2 a 768 | 100% | 100% | 0,867 | — |

Alla soglia 0,50, FastEmbed e Text Small hanno recuperato tutte le evidenze in 37 casi su 40, Text Nano in 35. Nei dieci casi senza risposta, la soglia lasciava almeno un candidato in otto casi per FastEmbed e in nove per entrambi i Jina. La sola soglia non basta a decidere l'astensione. Il dataset è sintetico e il Recall@10 grezzo è saturo. Le differenze di MRR non stabiliscono una superiorità sul corpus reale. [Soglia corrente](../../backend/app/services/retrieval.py#L35)

## Requisiti per un eventuale pilot

1. **Profilo per una collezione di test.** Fissare provider, modello, dimensione e task di query e documento. Il progetto usa `vector(768)` e un tokenizer caricato dal modello FastEmbed. Tenere separata la configurazione del tokenizer di chunking da quella del provider. Calcolare con lo stesso profilo tutti i vettori della collezione e delle query associate. Anche a parità di dimensione gli spazi dei modelli sono diversi. [Factory attuale](../../backend/app/dependencies/embedding.py#L11) · [Schema](../../backend/app/database/document.py#L113)
2. **Batch 32 e 64 a confronto end-to-end.** Misurare throughput, p95 e annullamento su più upload. Validare indici di risposta, lunghezza, cardinalità e valori finiti. Per `429`, timeout ed errori temporanei aggiungere un retry limitato coerente con il lease del job. Gli errori HTTP del client devono essere classificati esplicitamente dal worker. [Validazione dei batch](../../backend/app/services/chunking.py#L150) · [Gestione guasti](../../backend/app/services/ingestion.py#L159)
3. **Prova conversazionale e corpus rappresentativo.** Confrontare tempi di richiesta, precisione dei riferimenti, grounding e astensione, e ricalibrare le soglie. Prima di coinvolgere PDF reali, concordare quali documenti possono attraversare il gateway. In questo audit il gateway ha ricevuto solo testi sintetici.
