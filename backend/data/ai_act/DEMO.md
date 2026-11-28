# Demo live del capitolo 5

`demo_vector.sql.gz` ripristina i PDF originali, le pagine estratte, i chunk con i riferimenti alle fonti e gli embedding già calcolati. Lo script aggiunge alla stessa raccolta un'ontologia di dominio approvata e gli snapshot RDF degli otto PDF, compilati a partire da [demo_graph.json](demo_graph.json). L’ontologia e le relazioni sono esempi dimostrativi preparati manualmente e ancorati a estratti reali del corpus. Le domande e le annotazioni si trovano nel [dataset del capitolo 5](../../../docs/tesi/capitolo-05/dataset/README.md).

Il ripristino di prova ha impiegato circa 14 secondi e ha prodotto 8 PDF, 430 pagine, 4.999 chunk e 4.006 embedding. Gli hash dei PDF ripristinati corrispondono al [manifest](manifest.json).

## Ripristino

Dalla radice del repository, con `backend/.env` configurato e l’ambiente virtuale del backend attivo, avviare lo stack ufficiale e attendere che il backend applichi le migrazioni:

```powershell
docker compose up -d --build --wait
python backend/data/ai_act/restore_ai_act_demo.py
```

Lo script usa il servizio `db` del progetto Compose `agentic-rag` e legge `POSTGRES_DB` e `POSTGRES_USER` dal container. Entrambi valgono `agentic_rag` con i default di Compose. Se lo stack è stato avviato con `docker compose -p NOME`, passare `--project-name NOME` allo script.

Se lo schema di destinazione prevede `embedding_model`, il seed conserva i valori presenti e completa quelli mancanti con `jina-ai/jina-embeddings-v5-text-small`, il modello usato per calcolare i vettori dell’archivio. I vettori vengono importati anche negli schemi privi della colonna. Per la ricerca vettoriale occorre usare lo stesso modello.

Il comando aggiunge una nuova raccolta demo anche a un database che contiene già raccolte e documenti. A ogni esecuzione genera nuovi UUID per la raccolta, i documenti, le pagine e i chunk e conserva i loro collegamenti. Se il nome base è già in uso, aggiunge il nuovo UUID al nome. L'importazione avviene in un'unica transazione e stampa il nome e l'UUID della raccolta creata. Per consultare il SQL in chiaro si può estrarre l'archivio con qualsiasi utility gzip.

## Conversazioni già pronte

La nuova raccolta include cinque chat del set di sviluppo del capitolo 5. Le risposte sono state preparate per la demo e le citazioni sono collegate ai chunk reali tramite il normale storico della chat. Aprire lo storico nella nuova raccolta e selezionare **Citazioni** sotto la risposta per consultare i PDF e gli estratti.

| Quesito | Tema | Fonti nel dialog |
| --- | --- | --- |
| `ai-01` | Alfabetizzazione in materia di IA | AI Act originario, p. 51 |
| `ai-02` | Lettere richiamate dai capitoli Transparency e Copyright | Transparency, p. 2 e Copyright, p. 3 |
| `ai-03` | Articolo 53 come nodo comune | Transparency, p. 2 e Copyright, p. 3 |
| `ai-04` | Destinatari delle lettere a) e b) | AI Act originario, p. 84 |
| `ai-05` | Scadenza per i sistemi che generano contenuti sintetici | Digital Omnibus, p. 35 |

Le chat vengono create alla prossima importazione nella raccolta appena generata. La consultazione dello storico e delle citazioni avviene senza una chiamata al modello.

La sezione **Attività dei tool** mostra una traccia ricostruita dalle citazioni salvate. Usa `search_knowledge_base` per i risultati di ricerca, `grade_retrieved_chunks` per la selezione dei passaggi e `read_page` quando serve mostrare il contesto della pagina. Gli UUID sono quelli della raccolta importata e i punteggi di ricerca sono illustrativi. La corrispondenza tra estratto e pagina viene controllata dal ripristino. La traccia omette `check_answer_grounding` perché l'importazione non esegue la verifica semantica.

## Demo live

Aprire l'app su `http://localhost:8080`. La demo verificata usa la modalità **Vector**, l'agente **LangGraph** e il gateway degli embedding configurato con `jina-ai/jina-embeddings-v5-text-small` a 768 dimensioni. Il gateway dei modelli deve essere disponibile per l'embedding della domanda e la generazione della risposta.

Per mostrare i grafici, aprire **Raccolte**, selezionare la raccolta appena stampata dallo script e accedere a **Ontologia → Mappa della conoscenza**. Nella mappa si possono esplorare il grafo dei documenti e l’ontologia. Per esempio, selezionando **Articolo 53, paragrafo 1** si vedono i collegamenti ai capitoli **Transparency** e **Copyright**, con gli estratti dei due PDF. Il ripristino e l’apertura della mappa avvengono senza chiamate ai modelli. I dati della mappa servono alla dimostrazione e non sono risultati dell’esperimento.

### Domanda da usare

Selezionare la raccolta **Demo tesi - AI Act - Capitolo 5** e aprire una nuova chat. Usare il quesito `ai-02` del set di sviluppo:

> Limitatamente ai capitoli Transparency e Copyright del codice GPAI, quali lettere dell’articolo 53, paragrafo 1, richiama ciascun capitolo per il proprio tema principale?

La risposta attesa collega **Transparency** alle lettere **a)** e **b)** e agli allegati **XI** e **XII**, e **Copyright** alla lettera **c)**. Le pagine fisiche annotate sono la 2 di `05_gpai_code_transparency_EN.pdf` e la 3 di `06_gpai_code_copyright_EN.pdf`.

Nel collaudo con il seed completo la chat ha identificato correttamente tutte e tre le lettere e ha citato entrambe le pagine attese. La risposta è arrivata in 39,2 secondi. Ha anche descritto gli allegati come «annotazione» e «registro», due etichette imprecise rispetto al tema della documentazione tecnica e a quello delle informazioni per i fornitori a valle.
