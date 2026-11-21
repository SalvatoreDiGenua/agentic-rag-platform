# Audit dell’indicizzazione GraphRAG e dell’ontologia

## Flusso

1. Dopo l’upload, il backend pubblica l’indice vettoriale. Se la raccolta ha l’indicizzazione automatica abilitata, accoda il lavoro sul grafo. I documenti senza raccolta non avviano quel job. [Coda di raccolta](../../backend/app/services/collection.py)
2. Su richiesta, il worker campiona fino a 20 documenti e invia gli estratti a `ONTOLOGY_MODEL`. Valida lo schema e le citazioni dichiarate e salva una proposta. L’approvazione rende attiva la nuova ontologia e accoda la ricostruzione dei grafi della raccolta. [Generazione](../../backend/app/services/collection_jobs.py) · [Approvazione](../../backend/app/services/collection.py)
3. L’indicizzatore usa l’ontologia attiva o il vocabolario di base. Per ogni foglia con testo verificabile chiede entità e relazioni a `GRAPH_INDEX_MODEL`. Verifica le citazioni rispetto alle pagine, applica i vincoli del vocabolario e pubblica uno snapshot RDF per documento. Salva i checkpoint prima della pubblicazione così può riprendere il lavoro. [Estrazione](../../backend/app/knowledge_graph/extraction.py) · [Indicizzazione](../../backend/app/knowledge_graph/indexing.py)

La selezione di un modello dedicato consente di confrontare qualità e costo dell’estrazione senza cambiare la chat o la proposta di ontologia. GraphRAG di Microsoft espone una separazione analoga tra modelli di indicizzazione e interrogazione. [Selezione dei modelli in GraphRAG](https://microsoft.github.io/graphrag/config/models/)

## Campionamento PostgreSQL

Il percorso standard eseguiva una query per ogni documento selezionato e interrogava a parte il conteggio e le pagine di ogni documento. Ora PostgreSQL ordina documenti e pagine con funzioni finestra. Restituisce direttamente gli estratti selezionati, nell’ordine atteso dal generatore. Anche il campionamento diversificato usa la nuova selezione dei documenti. [Repository](../../backend/app/repositories/collection.py)

Sette ripetizioni per configurazione sullo stesso PostgreSQL temporaneo, con collezioni sintetiche e documenti da 0 a 100 pagine. Ho confrontato il risultato ordinato con quello del codice precedente, inclusi ID di pagina e testo degli estratti. Le misure coprono la sola funzione di campionamento.

| Documenti | Campionamento | Query prima → dopo | Mediana prima → dopo |
| ---: | --- | ---: | ---: |
| 25 | Standard | 86 → 4 | 115,0 → 8,8 ms |
| 50 | Standard | 88 → 4 | 135,4 → 11,0 ms |
| 25 | Diversificato | 24 → 5 | 40,8 → 17,8 ms |
| 50 | Diversificato | 24 → 5 | 42,1 → 18,7 ms |

## Prova OmniRoute

Su tre passaggi sintetici in italiano e inglese, ho chiamato il vero estrattore con concorrenza 1. La metrica conta le coppie predicato e pagina attese che compaiono nel grafo pubblicato. Il campione serve a verificare lo schema di estrazione e la compatibilità operativa dei modelli.

| Alias | Chiamate | Coppie attese | Tempo |
| --- | ---: | ---: | ---: |
| `auto/best-chat` | 3 | 1/3 | 8,18 s |
| `auto/best-fast` | 3 | 3/3 | 15,78 s |
| `gemini/gemini-2.5-flash` | | HTTP 404 | |
| `cheaperinference/gemini-2.5-flash` | | HTTP 402 | |

Entrambi gli alias Gemini comparivano nel catalogo del gateway. La prova suggerisce di controllare l’esecuzione di una chiamata a funzione prima di scegliere un alias dal catalogo. Ho impostato esplicitamente `auto/best-chat` nel file locale per mantenere la selezione precedente. Tre passaggi non bastano per scegliere un modello per l’intero corpus.

Ho provato anche la generazione dell’ontologia con una citazione richiesta per ogni voce. La prima chiamata a `auto/best-reasoning` è fallita in validazione dopo 78,22 s. Alla seconda, il modello ha restituito 13 voci in 69,03 s. Per tre voci ho verificato la presenza e la corrispondenza di tutte le citazioni dichiarate. `auto/best-fast` ha restituito cinque classi e tre relazioni in 19,88 s, tutte con citazioni corrispondenti alle pagine. La copertura del vocabolario richiede un riferimento annotato.

## Interventi successivi

| Priorità | Intervento | Come verificarlo |
| --- | --- | --- |
| 1 | Confrontare 2–3 alias diretti con chiamata a funzione su un corpus annotato. Includere sigle, tabelle, relazioni negate e PDF in italiano e inglese. Misurare separatamente il modello di estrazione e quello di ontologia. | Precisione e richiamo delle relazioni con citazione esatta, rispetto di dominio e codominio, errori di schema, token, costo e latenza p50/p95. |
| 2 | Provare tranche con un limite complessivo per job di raccolta. Oggi il budget si applica al singolo documento e ogni gruppo attende la chiamata più lenta prima di inviare il successivo. Verificare anche la concorrenza insieme a chat e upload. | Attesa in coda, tempo al grafo pronto per PDF brevi e lunghi, chiamate ripetute, HTTP 429 e latenza della chat. |
| 3 | Accorpare gli upload ravvicinati nella stessa raccolta. Conservare il lavoro valido quando raccolta, ontologia e alias coincidono. Usare il riuso dei testi identici già disponibile nell’estrattore per misurare quanto risparmia sul corpus. | Revisioni revocate, chiamate evitate e corrispondenza delle citazioni dopo ripresa o annullamento. |
| 4 | Confrontare il campionamento standard con `ONTOLOGY_DIVERSIFY_SAMPLES=true` sulle stesse raccolte. Il secondo cerca estratti meno simili tra loro e richiede evidenze per ogni classe e relazione. | Copertura dei concetti di riferimento, evidenze valide e differenze nel grafo ottenuto dopo l’approvazione. |

Il repository include già driver per misurare costruzione del grafo e qualità dell’ontologia. [Benchmark](../../backend/benchmarks/graph_build.py)
