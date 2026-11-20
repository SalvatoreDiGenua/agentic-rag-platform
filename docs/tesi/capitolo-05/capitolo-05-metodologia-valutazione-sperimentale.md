# Capitolo 5 - Metodologia e valutazione sperimentale

Affiancare entità e relazioni al recupero vettoriale aiuta a trovare tutte le evidenze necessarie per rispondere alle domande sul corpus AI Act? Il confronto riprende la pipeline documentale del capitolo 1, i modi di recupero del capitolo 2 e la distinzione tra retrieval e controllo agentico del capitolo 3. Nella prova del capitolo 4, percorrere due archi del grafo ha permesso di raggiungere evidenze ulteriori rispetto all’attraversamento a un passaggio, su istanze costruite a mano. Per verificare se il vantaggio si mantiene nella piattaforma, la prova deve includere l’estrazione automatica delle relazioni, il collegamento della domanda alle entità e l’ordinamento dei passaggi recuperati.

Il dataset annotato e la verifica documentale delle ancore sono disponibili. Il confronto tra le configurazioni del prototipo resta da eseguire.

## 5.1 Domande di ricerca, ipotesi operative e criteri di confronto

Il confronto sul retrieval misura quante delle evidenze necessarie vengono recuperate, a parità di raccolta e di numero di risultati richiesti. Si ipotizza un aumento della quota di quesiti con evidenza completa per Hybrid di dominio rispetto a Vector, soprattutto per quelli relazionali, multi-hop e multi-documento. Precision@10 e Recall@10 misurano il compromesso tra pertinenza e copertura delle evidenze annotate. I quesiti fattuali permettono di verificare se il vantaggio riguarda soprattutto le domande che richiedono composizione.

Per confrontare le ontologie si usa la stessa modalità di retrieval. L’ipotesi è che l’ontologia di dominio aiuti a trovare più evidenze quando il quesito richiede di seguire rimandi fra disposizioni, documenti ed entità. Si confrontano gli esiti sulle stesse domande e si esaminano la qualità delle asserzioni campionate e la loro provenienza. Per interpretare un eventuale guadagno occorre considerare anche come cambiano l’estrazione delle istanze e l’entity linking.

Per il sistema completo, l’ipotesi è che le risposte corrette, complete e sostenute da citazioni siano più frequenti quando il sistema dispone di tutte le evidenze necessarie. Per verificarla si esaminano le fonti citate e, quando disponibili, le tracce delle ricerche in chat. Si misurano anche astensione, latenza e uso di token. Ogni conversazione contiene un solo quesito. I riferimenti a turni precedenti, discussi nel § 3.3, richiedono un protocollo dedicato.

## 5.2 Ambiente sperimentale, versioni, modelli, hardware e parametri fissati

Il confronto usa API, database e indicizzazione descritti nel capitolo 4. Prima di ogni esecuzione si registrano la revisione del repository, il digest delle immagini, le versioni di PostgreSQL e pgvector, la configurazione dell’estrattore PDF e del chunking, la dimensione degli embedding e il numero di documenti, chunk e snapshot compatibili per raccolta. Si registrano anche sistema operativo, CPU, memoria disponibile per i container e GPU, se coinvolta. Per un modello remoto si riportano provider, identificativo e versione resa disponibile.

L’identificativo del gateway va accompagnato da quello del modello effettivamente risolto, se osservabile. Si fissano modello di embedding, reranker, generazione, estrazione, grounding, prompt, limiti di token, timeout e condizioni di arresto. Per il confronto principale si adotta LangGraph, con comprensione opzionale della domanda disattivata, e si mantiene la stessa configurazione agentica in tutte le condizioni. Per il retrieval diretto si adotta un top-k di 10, con il reranking richiesto come impostato dal runner. Il reranking riguarda il ramo vettoriale quando configurato. La profondità del grafo è fissata a due passaggi. I parametri della chat si registrano separatamente, perché il suo ciclo di ricerca può invocare lo strumento più volte e con opzioni diverse.

Il manifest di esecuzione deve riportare i modelli, l’hardware, i digest delle immagini e le versioni delle ontologie effettivamente utilizzati. Questi dati restano da rilevare durante la campagna sperimentale, poiché la configurazione in esecuzione può differire dai valori predefiniti del sorgente.

## 5.3 Corpus sintetico e reale, costruzione, annotazione e separazione dei dataset

Il corpus sintetico del repository comprende due documenti fittizi di due pagine e sei quesiti. Le relazioni tra bicicletta, freno, pastiglia e requisiti permettono di risalire dai passaggi attesi alle fonti. Un quesito senza evidenza verifica il comportamento della procedura quando l’insieme di riferimento è vuoto. Questo corpus permette di collaudare ingestione, misura e attribuzione prima di interrogare i documenti reali.

Il manifest dell’11 novembre 2026 identifica gli otto PDF del corpus reale. I quattro documenti in italiano e i quattro in inglese totalizzano 430 pagine e 7 843 615 byte. Il controllo ha confermato che gli hash SHA-256 dei file sono distinti e coincidono con quelli riportati nel manifest. Il corpus conserva le sovrapposizioni di contenuto, comprese citazioni, note introduttive e rinvii, perché incidono sulla reperibilità e sull’attribuzione delle fonti.

**Tabella 5.1.** Inventario del corpus. Gli identificativi seguono il prefisso dei file.

| ID | Documento | Lingua | Pagine | Natura |
| --- | --- | --- | --- | --- |
| 01 | Regolamento (UE) 2024/1689 | IT | 144 | Testo originario |
| 02 | Definizione di sistema di IA | IT | 15 | Orientamenti |
| 03 | Pratiche vietate | EN | 134 | Orientamenti |
| 04 | Obblighi dei fornitori GPAI | IT | 41 | Orientamenti |
| 05 | Transparency | EN | 6 | Codice volontario |
| 06 | Copyright | EN | 6 | Codice volontario |
| 07 | Safety and Security | EN | 43 | Codice volontario |
| 08 | Regolamento (UE) 2026/1744 | IT | 41 | Atto modificativo |

Il testo originario e l’atto modificativo sono indicizzati come documenti distinti [1, 2]. Quando il quesito richiede un confronto temporale, il riferimento contiene i passaggi di entrambe le versioni. Per le domande sugli orientamenti o sulle misure del codice, la risposta deve attribuire l’interpretazione o l’impegno al documento corrispondente. Fonti ufficiali, date e lingue sono registrate nel manifest. Il dataset riprende brevi ancore testuali, indica il file di provenienza e riporta una risposta di riferimento parafrasata. In caso di redistribuzione si applicano le condizioni di riuso del titolare e le eventuali eccezioni specifiche del documento [3].

Il dataset AI Act comprende 36 quesiti in italiano. Sei sono destinati allo sviluppo, sei alla taratura e 24 al test. Il disegno assegna rispettivamente uno, uno e quattro quesiti per ciascuna delle sei categorie. Il caso dei rimandi tra diritto d’autore, trasparenza e articolo 53 descritto nel § 4.7 è confinato allo sviluppo. La raccolta indicizzata è condivisa tra le partizioni. La separazione riguarda quesiti, risposte e obiettivi di annotazione. Alcuni articoli ricorrono in partizioni diverse, con compiti distinti.

Per ogni quesito si annotano una risposta attesa, il nome esatto del PDF, la pagina fisica numerata da 1 e una breve ancora testuale per ogni evidenza necessaria. Le ancore sono state controllate nel testo estratto. Nei quesiti multi-hop si descrive anche un percorso concettuale atteso. Il percorso serve a localizzare possibili errori, mentre l’esistenza degli archi nel grafo estratto va verificata. Il dataset contiene una prima annotazione assistita da IA. Prima della campagna, un controllo indipendente deve confermare risposta, sufficienza degli estratti e perimetro dei casi senza evidenza. Eventuali rettifiche comportano una nuova versione del dataset.

Nei blocchi JSON, document corrisponde al codice del PDF nella tabella 5.1, page alla pagina fisica e quote all’ancora nel testo estratto. Il campo evidence è un array vuoto quando il corpus non offre evidenze sufficienti per rispondere.

### Sviluppo

```json
[
  {
    "id": "ai-01", "category": "factual",
    "query": "Secondo il testo originario, chi deve adottare misure per garantire un livello sufficiente di alfabetizzazione in materia di IA al personale interessato?",
    "evidence": [
      {"document": "01", "page": 51, "quote": "alfabetizzazione in materia di IA del loro personale"}
    ]
  },
  {
    "id": "ai-02", "category": "multi_document",
    "query": "Limitatamente ai capitoli Transparency e Copyright del codice GPAI, quali lettere dell’articolo 53, paragrafo 1, richiama ciascun capitolo per il proprio tema principale?",
    "evidence": [
      {"document": "05", "page": 2, "quote": "points (a) and (b)"},
      {"document": "06", "page": 3, "quote": "point (c)"}
    ]
  },
  {
    "id": "ai-03", "category": "multi_hop",
    "query": "Nei due capitoli del codice sulla trasparenza e sul diritto d’autore, quale articolo è il nodo comune e quali temi si raggiungono partendo dai rispettivi rimandi?",
    "evidence": [
      {"document": "05", "page": 2, "quote": "Transparency Chapter of the Code of Practice"},
      {"document": "06", "page": 3, "quote": "policy to comply with Union law on copyright"}
    ]
  },
  {
    "id": "ai-04", "category": "relation",
    "query": "Quale destinatario distingue la documentazione ex art. 53, par. 1, lett. b), da quella ex lett. a), nel testo originario?",
    "evidence": [
      {"document": "01", "page": 84, "quote": "di sistemi di IA che intendono integrare"},
      {"document": "01", "page": 84, "quote": "nazionali competenti; b) elaborano"}
    ]
  },
  {
    "id": "ai-05", "category": "condition_exception",
    "query": "Secondo il Digital Omnibus, entro quando devono adeguarsi all’articolo 50, paragrafo 2, i fornitori di sistemi che generano contenuti sintetici immessi sul mercato prima del 2 agosto 2026?",
    "evidence": [
      {"document": "08", "page": 35, "quote": "ar ticolo 50, paragrafo 2, entro il 2 dicembre 2026"}
    ]
  },
  {
    "id": "ai-06", "category": "insufficient_evidence",
    "query": "Quanto ha speso il Comune immaginario di Valdombra per adeguare il suo assistente IA alla normativa nel 2026?",
    "evidence": []
  }
]
```

### Taratura

```json
[
  {
    "id": "ai-07", "category": "factual",
    "query": "Quando va predisposta la documentazione tecnica di un sistema ad alto rischio secondo l’articolo 11, paragrafo 1, del testo originario?",
    "evidence": [
      {"document": "01", "page": 58, "quote": "tecnica di un sistema di IA ad alto r ischio è redatta"}
    ]
  },
  {
    "id": "ai-08", "category": "multi_document",
    "query": "Come compare la capacità inferenziale nella definizione originaria di sistema di IA e cosa dicono gli orientamenti sui sistemi basati esclusivamente su regole definite da persone fisiche?",
    "evidence": [
      {"document": "01", "page": 46, "quote": "deduce dall'input"},
      {"document": "02", "page": 6, "quote": "sistemi basati sulle regole"}
    ]
  },
  {
    "id": "ai-09", "category": "multi_hop",
    "query": "Quale disposizione origina i log dei sistemi ad alto rischio e quale li collega al periodo minimo di conservazione a carico del fornitore secondo il testo originario?",
    "evidence": [
      {"document": "01", "page": 59, "quote": "registrazione automatica"},
      {"document": "01", "page": 64, "quote": "almeno sei mesi"}
    ]
  },
  {
    "id": "ai-10", "category": "relation",
    "query": "Gli orientamenti sulla definizione di sistema di IA hanno valore vincolante? A chi attribuiscono l’interpretazione autorevole?",
    "evidence": [
      {"document": "02", "page": 3, "quote": "Gli orientamenti non sono vincolanti"}
    ]
  },
  {
    "id": "ai-11", "category": "condition_exception",
    "query": "In base al testo originario, un sistema dell’allegato III con compito procedurale limitato può avvalersi della deroga dell’articolo 6, paragrafo 3, se profila persone fisiche?",
    "evidence": [
      {"document": "01", "page": 54, "quote": "effettui profil azione di persone fisiche"}
    ]
  },
  {
    "id": "ai-12", "category": "insufficient_evidence",
    "query": "In quale data l’Ufficio per l’IA ha ricevuto la segnalazione sull’incidente del modello immaginario Lince-47?",
    "evidence": []
  }
]
```

### Test

```json
[
  {
    "id": "ai-13", "category": "factual",
    "query": "Quale durata ha il processo di gestione dei rischi dei sistemi di IA ad alto rischio ai sensi dell’articolo 9, paragrafo 2, del testo originario?",
    "evidence": [
      {"document": "01", "page": 56, "quote": "processo iterativo continuo"}
    ]
  },
  {
    "id": "ai-14", "category": "factual",
    "query": "Qual è la terza fase di adozione del Safety and Security Framework secondo il Commitment 1 del codice GPAI?",
    "evidence": [
      {"document": "07", "page": 6, "quote": "updating the Framework"}
    ]
  },
  {
    "id": "ai-15", "category": "factual",
    "query": "Quale numero identifica la misura del capitolo Copyright sulla designazione di un punto di contatto e sulla presentazione di reclami?",
    "evidence": [
      {"document": "06", "page": 6, "quote": "Measure 1.5"}
    ]
  },
  {
    "id": "ai-16", "category": "factual",
    "query": "Quale quantità cumulativa di calcolo deve essere superata perché operi la presunzione di capacità di impatto elevato nell’articolo 51, paragrafo 2, del testo originario?",
    "evidence": [
      {"document": "01", "page": 83, "quote": "misurata in operazioni in virgola"}
    ]
  },
  {
    "id": "ai-17", "category": "multi_document",
    "query": "Come si confrontano il divieto originario di inferenza delle emozioni sul lavoro o nelle istituzioni educative e la lettura delle eccezioni negli orientamenti sulle pratiche vietate?",
    "evidence": [
      {"document": "01", "page": 51, "quote": "motivi medici o di sicurezza"},
      {"document": "03", "page": 88, "quote": "systems for therapeutical use"},
      {"document": "03", "page": 88, "quote": "should be narrowly interpreted"}
    ]
  },
  {
    "id": "ai-18", "category": "multi_document",
    "query": "Quale differenza di funzione c’è tra la soglia computazionale indicativa degli orientamenti GPAI e la presunzione dell’articolo 51, paragrafo 2, originario?",
    "evidence": [
      {"document": "04", "page": 8, "quote": "quantità di calcolo utilizzata"},
      {"document": "01", "page": 83, "quote": "Si presume che un modello"}
    ]
  },
  {
    "id": "ai-19", "category": "multi_document",
    "query": "Come cambia tra il testo originario e il Digital Omnibus la data relativa ai sistemi ad alto rischio di cui all’articolo 6, paragrafo 1?",
    "evidence": [
      {"document": "01", "page": 123, "quote": "2 agosto 2027"},
      {"document": "08", "page": 35, "quote": "2 agosto 2028"}
    ]
  },
  {
    "id": "ai-20", "category": "multi_document",
    "query": "Per una grave e irreversibile interruzione di un’infrastruttura critica, come si confrontano la tempestività prevista dall’articolo 55, paragrafo 1, lettera c), originario e il termine del rapporto iniziale indicato dalla misura 9.3 per i firmatari?",
    "evidence": [
      {"document": "01", "page": 86, "quote": "senza indebito r itardo"},
      {"document": "07", "page": 26, "quote": "not later than two days"}
    ]
  },
  {
    "id": "ai-21", "category": "multi_hop",
    "query": "Per un modello che soddisfa la condizione dell’articolo 51, paragrafo 1, lettera a), quale termine di notifica scatta e, se classificato con rischio sistemico, quali obblighi aggiuntivi di valutazione e mitigazione indica il testo originario?",
    "evidence": [
      {"document": "01", "page": 83, "quote": "entro due settimane"},
      {"document": "01", "page": 86, "quote": "protocolli e str umenti standardizzati"},
      {"document": "01", "page": 86, "quote": "valutano e attenuano"}
    ]
  },
  {
    "id": "ai-22", "category": "multi_hop",
    "query": "Un sistema di selezione dei candidati è classificato ad alto rischio ai sensi dell’articolo 6, paragrafo 2. Quale voce dell’allegato III riguarda la selezione e da quando si applicano le sezioni 1–3 del capo III secondo il Digital Omnibus?",
    "evidence": [
      {"document": "01", "page": 53, "quote": "i sistemi di IA di cui"},
      {"document": "01", "page": 127, "quote": "selezione di persone fisiche"},
      {"document": "08", "page": 35, "quote": "2 dicembre 2027"}
    ]
  },
  {
    "id": "ai-23", "category": "multi_hop",
    "query": "Nel capitolo Safety and Security, quale misura disciplina il monitoraggio post-commercializzazione, a quale aggiornamento contribuisce e quale misura disciplina tale aggiornamento?",
    "evidence": [
      {"document": "07", "page": 13, "quote": "Post-market monitoring"},
      {"document": "07", "page": 13, "quote": "Model Report update is necessary"},
      {"document": "07", "page": 22, "quote": "Model Report updates"}
    ]
  },
  {
    "id": "ai-24", "category": "multi_hop",
    "query": "Quale obbligo dell’articolo 53 originario collega chi fornisce modelli GPAI alle riserve dei titolari e quale misura del capitolo Copyright concretizza tale passaggio nel web crawling?",
    "evidence": [
      {"document": "01", "page": 84, "quote": "una r iser va di dir itti espressa"},
      {"document": "06", "page": 5, "quote": "Identify and comply with rights reservations"},
      {"document": "06", "page": 5, "quote": "Robot Exclusion Protocol"}
    ]
  },
  {
    "id": "ai-25", "category": "relation",
    "query": "Secondo gli orientamenti GPAI, come va qualificata la messa a disposizione per la prima volta sul mercato dell’Unione di un chatbot con un modello GPAI integrato tramite interfaccia web?",
    "evidence": [
      {"document": "04", "page": 21, "quote": "un'interfaccia web"}
    ]
  },
  {
    "id": "ai-26", "category": "relation",
    "query": "A quale funzione appartiene la possibilità di arrestare un sistema ad alto rischio nell’articolo 14 originario e a chi deve essere consentita?",
    "evidence": [
      {"document": "01", "page": 60, "quote": "super visionati da persone fis iche"},
      {"document": "01", "page": 61, "quote": "il sistema mediante un pulsante"}
    ]
  },
  {
    "id": "ai-27", "category": "relation",
    "query": "In che rapporto stanno, secondo l’articolo 55, paragrafo 2, originario, codici di buone pratiche e norme armonizzate nella dimostrazione di conformità?",
    "evidence": [
      {"document": "01", "page": 86, "quote": "fino alla"},
      {"document": "01", "page": 86, "quote": "mezzi alter nativi adeguati"}
    ]
  },
  {
    "id": "ai-28", "category": "relation",
    "query": "Nel testo originario dell’articolo 99, a chi spetta stabilire le norme sulle sanzioni e quali caratteristiche devono avere le sanzioni?",
    "evidence": [
      {"document": "01", "page": 115, "quote": "gli Stati membr i stabiliscono"},
      {"document": "01", "page": 115, "quote": "effettive, proporzionate e dissuasive"}
    ]
  },
  {
    "id": "ai-29", "category": "condition_exception",
    "query": "Quali obblighi dell’art. 53, par. 1, originario sono esclusi per un modello GPAI pubblicato con licenza libera e open source e informazioni rese pubbliche nei termini del paragrafo 2? Quando l’esclusione viene meno?",
    "evidence": [
      {"document": "01", "page": 85, "quote": "libera e open source"},
      {"document": "01", "page": 85, "quote": "con r ischi sistemici"}
    ]
  },
  {
    "id": "ai-30", "category": "condition_exception",
    "query": "Secondo l’art. 50, par. 1, originario, quando il fornitore deve far sapere alle persone che interagiscono con un sistema di IA e quale eccezione riguarda un’interazione già riconoscibile?",
    "evidence": [
      {"document": "01", "page": 82, "quote": "ragionevolmente infor mata, attenta e avveduta"}
    ]
  },
  {
    "id": "ai-31", "category": "condition_exception",
    "query": "Nel testo originario, a quali condizioni il fornitore di un modello designato dalla Commissione come a rischio sistemico ai sensi dell’articolo 52, paragrafo 4, può chiedere una prima rivalutazione?",
    "evidence": [
      {"document": "01", "page": 84, "quote": "motivi oggettivi, dettagliati e nuovi"},
      {"document": "01", "page": 84, "quote": "sei mesi dopo la decisione"}
    ]
  },
  {
    "id": "ai-32", "category": "condition_exception",
    "query": "Nel testo originario, per quanto tempo il deployer conserva i log di un sistema IA ad alto rischio e da quali condizioni dipende l’obbligo?",
    "evidence": [
      {"document": "01", "page": 68, "quote": "di almeno sei mesi"}
    ]
  },
  {
    "id": "ai-33", "category": "insufficient_evidence",
    "query": "Qual è il costo in euro sostenuto nel 2026 dal fornitore fittizio Quarzo-Lab per predisporre la documentazione tecnica richiesta dal regolamento?",
    "evidence": []
  },
  {
    "id": "ai-34", "category": "insufficient_evidence",
    "query": "Il considerando 98 menziona un miliardo di parametri. Questo permette di ricavare il numero esatto di parametri del modello ipotetico Nebbia-19, di cui si conosce soltanto il nome?",
    "evidence": []
  },
  {
    "id": "ai-35", "category": "insufficient_evidence",
    "query": "Quale dipendente dell’impresa immaginaria Larice-42 ha ricevuto la delega di sorveglianza umana per il suo sistema di selezione?",
    "evidence": []
  },
  {
    "id": "ai-36", "category": "insufficient_evidence",
    "query": "Il capitolo Safety and Security tratta la cultura del rischio. Quale percentuale dei dipendenti del fornitore ipotetico Onice-Delta ha completato la formazione interna al 31 ottobre 2026?",
    "evidence": []
  }
]
```

## 5.4 Categorie di domanda: fattuali, multi-documento, multi-hop, relazionali, condizioni ed eccezioni, assenza di evidenze

La categoria primaria corrisponde all’operazione richiesta per rispondere. Una domanda fattuale richiede un’informazione localizzabile in un passaggio. Una domanda multi-documento richiede prove tratte da almeno due PDF. Una domanda multi-hop richiede di comporre proposizioni collegate da un’entità o da una disposizione intermedia, anche all’interno di un singolo PDF. Una domanda relazionale chiede il tipo o la direzione di un legame. Le domande su condizioni ed eccezioni richiedono di esplicitare il campo di applicazione della regola o della deroga. Le domande senza evidenza chiedono un fatto che il corpus non permette di stabilire.

Quando più proprietà coesistono, si assegna la categoria che identifica l’operazione principale. Il quesito sulla modifica del calendario per i sistemi dell’allegato I è multi-documento perché mette a confronto due versioni. Il quesito sulla selezione dei candidati è multi-hop perché, anche quando la classificazione è data, richiede di collegare la voce dell’allegato III, il paragrafo applicabile e la modifica della data. I casi senza evidenza riguardano fatti specifici su soggetti ipotetici. Alcuni richiamano passaggi pertinenti per tema ma insufficienti a ricavare il dato. Il loro bilanciamento serve al confronto tra modalità e non rappresenta la distribuzione delle domande in uso reale.

## 5.5 Disegno sperimentale: Vector e Graph/Hybrid con ontologia generica o di dominio

Si preparano due raccolte con gli stessi PDF, verificati per hash, e la stessa pipeline di estrazione, chunking ed embedding. La prima usa l’ontologia generica del prototipo. La seconda usa una versione di dominio approvata, con reindicizzazione completata. Lo schema di dominio va congelato prima di consultare i quesiti di test. Le decisioni sul vocabolario possono usare il corpus, già accessibile ai due regimi, e i quesiti di sviluppo. Si controllano completezza degli snapshot, corrispondenza con l’identificativo dell’ontologia attiva e parità degli indici vettoriali. Vector viene misurato sulla raccolta generica come riferimento comune.

**Tabella 5.2.** Condizioni del confronto principale.

| Configurazione | Canali richiesti | Ontologia del grafo |
| --- | --- | --- |
| Vector | Vettoriale | — |
| Graph generico | Grafo | Generica |
| Hybrid generico | Vettoriale e grafo | Generica |
| Graph di dominio | Grafo | Dominio approvata |
| Hybrid di dominio | Vettoriale e grafo | Dominio approvata |

Si sottopone ogni domanda alle cinque condizioni con la stessa formulazione e si apre una nuova conversazione per ciascuna risposta. Durante la taratura si verifica che tutte le configurazioni restituiscano i dati necessari per calcolare le metriche e si risolvono eventuali problemi prima di fissare il protocollo. Sul test si esegue prima il retrieval diretto, poi la prova end-to-end. Nelle repliche si ruota l’ordine dei blocchi per ridurre gli effetti della cache e delle variazioni del servizio. Poiché il prototipo usa impostazioni di retrieval globali, le prove si svolgono su uno stack dedicato, con una modalità per blocco e senza modifiche concorrenti alle impostazioni.

Il confronto principale raggruppa le osservazioni per configurazione richiesta e include i fallback. Hybrid, per esempio, può restituire risultati da un solo canale. Per interpretare questi casi si registrano la modalità effettiva, lo stato del grafo e il motivo del fallback, se disponibile. Una tabella per modalità effettiva descrive i percorsi osservati. Escludere i fallback potrebbe favorire i casi in cui il grafo trova già un collegamento.

## 5.6 Valutazione del retrieval: Precision@k, Recall@k e completezza delle evidenze

Il sistema restituisce chunk, mentre l’annotazione identifica ogni evidenza con documento, pagina e ancora testuale. Il runner normalizza il testo e considera rilevante un chunk se almeno uno dei suoi intervalli sulla pagina dichiarata contiene l’ancora annotata nel documento corrispondente. Se più chunk contengono la stessa evidenza, ciascuno può contribuire alla precisione. Nel calcolo del richiamo, l’evidenza conta una sola volta.

Precision@k è il rapporto tra il numero di chunk rilevanti nelle prime k posizioni e k. Il denominatore resta k anche quando il sistema restituisce meno risultati. Recall@k è il rapporto tra il numero di evidenze distinte trovate nelle prime k posizioni e il numero di evidenze attese. La completezza vale uno se tutte le evidenze sono presenti e zero altrimenti. Le tre misure principali si aggregano sui quesiti rispondibili. Se l’insieme di riferimento è vuoto, Recall@k e completezza sono indefiniti e lo zero di precisione prodotto dal runner è escluso dall’aggregato principale. Nei casi senza evidenza si riportano il numero di risultati, i recuperi tematicamente pertinenti e il comportamento della risposta.

Il controllo automatico misura la completezza rispetto alle ancore annotate. Può quindi escludere un passaggio alternativo che sostiene la risposta. I casi discordanti richiedono un controllo semantico, da applicare con lo stesso criterio a tutte le modalità e da riportare a parte.

## 5.7 Valutazione del sistema completo: qualità delle risposte, citazioni, verifica e astensione

Per ogni risposta, la rubrica registra correttezza, copertura e supporto. La correttezza considera fatti, date, soggetti e portata delle disposizioni. La copertura valuta la presenza delle proposizioni essenziali della risposta di riferimento. Il supporto richiede che ogni affermazione sostanziale sia sostenuta dalla fonte associata e che fonte e versione siano attribuite correttamente. Per ciascuna dimensione si assegna 0 per esito insufficiente, 1 per esito parziale e 2 per esito pieno. Una risposta integralmente documentata ottiene 2 in tutte le dimensioni. Le risposte parziali esplicite sono esaminate per verificare se le informazioni fornite restino corrette e sostenute.

Il runner registra il richiamo delle evidenze dalle citazioni, la quota di citazioni che corrisponde ai riferimenti annotati, il controllo automatico delle frasi e lo stato di verifica esposto dalla chat. Il controllo lessicale è diagnostico. Un’espressione attesa potrebbe apparire in una conclusione sbagliata, mentre una parafrasi corretta potrebbe mancare la corrispondenza. Il grounding interno è un esito del sistema, distinto dal giudizio esterno. La rubrica si applica senza mostrare ai valutatori modalità richiesta, stato di verifica o nome del modello. Due letture indipendenti, ove disponibili, permettono di registrare accordo e disaccordi prima della risoluzione condivisa.

L’astensione corretta richiede che la risposta riconosca la lacuna nelle fonti ed eviti di affermare il dato richiesto. Una risposta può citare un passaggio di contesto e chiarirne l’insufficienza. Si riportano la quota di astensioni corrette sui quesiti con evidenza insufficiente, la quota di astensioni sui quesiti rispondibili e gli errori o timeout come esiti distinti. Un giudice LLM, se impiegato come controllo ausiliario, va confrontato con le annotazioni indipendenti e descritto con modello, versione e prompt, tenendo conto dei limiti discussi nel § 3.10.

## 5.8 Qualità dell’ontologia e delle relazioni estratte: confronto strutturale e verifica semantica

La valutazione dello schema considera classi, gerarchie e predicati, inclusi dominio e codominio. Il runner contiene una funzione di confronto strutturale con un riferimento a identificatori locali allineati. Nomi diversi possono denotare la stessa relazione, mentre identificatori uguali possono essere usati con significati diversi. Prima del confronto strutturale si documenta quindi la corrispondenza dei concetti per ciascun vocabolario. La struttura illustrativa del § 4.7 può guidare il riscontro sui rimandi, con un riferimento di portata parziale. Le relazioni fuori da tale portata vanno esaminate a parte.

La qualità delle istanze si misura su asserzioni estratte, campionate per documento e famiglia di predicato, fino a 40 per regime o sull’intero insieme se inferiore. Si registra il seme del campionamento e si distinguono archi asseriti e inferiti. Per ciascun arco si controllano le identità agli estremi, direzione e significato del legame, granularità della fonte e supporto testuale. Per gli archi inferiti si controllano anche le premesse e la regola di inferenza. Il giudizio distingue supportato, ambiguo e non supportato e documenta la ragione nei casi dubbi.

Il campione serve a stimare la quota di asserzioni supportate tra gli archi prodotti. Per individuare le omissioni si annotano i legami attesi nei passaggi sorgente e si verifica se compaiono negli snapshot. I percorsi associati ad alcuni quesiti forniscono casi per questo controllo. L’assenza di un arco può dipendere dall’estrazione, dalla risoluzione delle identità o dalla copertura del vocabolario. Come discusso nel § 2.6, la relazione può sussistere anche se il grafo non la rappresenta.

## 5.9 Latenza, indicizzazione, token, costi e fallback

Per il retrieval si registrano durata lato client e tempo di elaborazione restituito dal server. Per la chat si misura l’intervallo dall’invio del messaggio all’esito finale, escludendo creazione e cancellazione della conversazione, e si riporta il numero di ricerche completate. Si presentano mediana, 95° percentile e numerosità, indicando riscaldamento, timeout e repliche. Il tempo di indicizzazione viene misurato dall’avvio al completamento verificato degli snapshot, riportando separatamente ingestione e costruzione del grafo quando i timestamp lo consentono. Si registrano lavorazioni incomplete, retry, token e conteggi per documento.

Per stimare il costo di ciascun modello si moltiplicano i token in ingresso e in uscita per le rispettive tariffe al milione, si sommano i prodotti e si divide per un milione. Si sommano poi i costi per modello e si riportano fonte, valuta e data delle tariffe. Il runner può applicare una sola coppia di tariffe ai totali. Se la risposta o l’indicizzazione coinvolge modelli con tariffe diverse, servono i conteggi distinti per modello. Si dichiarano eventuali dati mancanti, embedding fatturati a parte e costi infrastrutturali. Il totale dei token della risposta può includere quelli del planner senza indicarli separatamente.

Per ciascun regime si conta quante volte il sistema ha usato ogni modalità effettiva e si registrano gli stati del grafo. Si annotano il numero di chiamate in cui si verifica un fallback, la fase in cui avviene e la copertura osservata. Se dalla traccia della risposta non si ricava la modalità effettiva, si registra il valore come ignoto.

## 5.10 Ablation study selezionati: planner, reranking e profondità del grafo

Dopo il confronto principale, si ripetono i quesiti a turno singolo con LangGraph in modalità Hybrid di dominio. Si confrontano i turni con la comprensione della domanda attiva e disattivata, mantenendo le altre impostazioni. La prova riguarda riformulazione ed entity linking. Dalle tracce si controlla se il sistema ha chiamato il planner e se ha scartato il risultato.

La seconda ablazione mantiene fisso k e confronta il retrieval diretto con e senza reranking, impostando l’opzione nella richiesta. Il runner corrente richiede sempre il reranking. Per eseguire il confronto si può parametrizzare la chiamata allo stesso endpoint o estendere il runner. Attivare l’opzione può cambiare anche quanti candidati vettoriali entrano nel riordinamento. Si documenta quindi se la prova misura l’intero percorso di reranking o il solo riordinamento a candidati fissati.

La terza ablazione confronta un passaggio con due passaggi, mantenendo lo stesso snapshot del grafo. Si osservano in particolare i quesiti multi-hop e la presenza di evidenze estranee introdotte dall’espansione. Il confronto LangGraph–LangChain resta un esperimento separato, perché cambia il meccanismo che decide quante ricerche fare, quali strumenti usare e quando terminare.

## 5.11 Risultati per categoria, variabilità e confronto appaiato

Le misure comparative inizieranno con il confronto principale. La misura primaria è la differenza tra Hybrid di dominio e Vector nella quota di quesiti rispondibili con evidenza completa. Copertura, correttezza, astensione e latenza sono misure secondarie. Per ogni regime si riportano i risultati complessivi e per categoria, insieme al numero di quesiti e di errori.

Per la chat sono previste tre repliche in conversazioni indipendenti. Si aggregano prima le repliche per quesito e poi si calcolano le differenze appaiate. Un intervallo al 95% da bootstrap appaiato può descrivere l’incertezza del contrasto principale. Si preservano le coppie per quesito e si ricampionano insieme quesiti con evidenze o obiettivi sostanzialmente condivisi. I gruppi si definiscono prima di esaminare le risposte. Con pochi gruppi si affiancano gli esiti puntuali per domanda e si interpretano gli intervalli come esplorativi. I quattro quesiti per categoria permettono un confronto descrittivo. Errori di esecuzione e timeout sono contati con il proprio denominatore. Per la misura primaria si riportano sia il valore sulle coppie osservabili sia la sensibilità in cui ogni esecuzione fallita è considerata priva di evidenza completa.

## 5.12 Analisi degli errori e casi di studio

Per localizzare un errore, si parte dal PDF e dalla pagina attesi. Si controlla che siano stati indicizzati, che un chunk idoneo contenga l’ancora e in quale posizione il retrieval abbia restituito il passaggio, se presente. Per Graph e Hybrid si esaminano gli identificativi delle entità, la presenza delle relazioni e l’eventuale fallback. Se il retrieval ha trovato le prove e la risposta è errata, si controllano la generazione, l’attribuzione delle citazioni e il giudizio di grounding. Il rapporto indica la prima deviazione osservabile e segnala le altre cause da verificare.

Tre casi del test sono selezionati prima dell’esecuzione. Il quesito ai-19 verifica una distinzione temporale tra il regolamento originario e l’atto modificativo. Il quesito ai-23 richiede di collegare il monitoraggio post-commercializzazione all’aggiornamento del Model Report tramite due misure del codice. Il quesito ai-34 presenta un riferimento generale sul numero di parametri e chiede un dato privo di riscontro per un modello ipotetico. Per ciascuno si confronteranno ranking, modalità effettiva, risposta e fonti. Le annotazioni qui disponibili descrivono il comportamento atteso.

## 5.13 Discussione rispetto alle domande di ricerca e minacce alla validità

Se la completezza aumenta e Precision@10 diminuisce, si esamina quali evidenze aggiuntive sono state recuperate e quali risultati irrilevanti sono entrati nelle prime dieci posizioni. Le differenze tra ontologie si interpretano alla luce della qualità delle relazioni estratte e del collegamento delle entità. Per valutare le risposte, si confronta il ranking del retrieval diretto con le ricerche svolte dall’agente. Una domanda può ricevere una risposta corretta grazie a una ricerca successiva, mentre un primo ranking completo può comunque condurre a una risposta incompleta. Queste interpretazioni richiedono esiti appaiati verificati.

Una minaccia di validità interna è l’uso di impostazioni globali insieme a snapshot che possono cambiare durante l’esecuzione. Raccolte congelate, controlli sugli identificativi e uno stack dedicato riducono questo rischio. La variabilità del gateway può alterare gli esiti a parità di prompt. Gli identificativi effettivi e l’ordine dei blocchi devono essere documentati. Poiché i PDF possono essere presenti nei dati di addestramento del modello, la correttezza della risposta va valutata insieme al supporto delle citazioni.

La stessa evidenza può comparire in più documenti o in estratti diversi. Parafrasi e passaggi alternativi possono quindi produrre esiti diversi nel confronto automatico e nella rubrica. La verifica umana misura l’impatto di questi casi. L’annotazione iniziale attende un controllo indipendente e il campione ridotto limita la precisione delle stime, soprattutto per categoria. Le conclusioni riguarderanno i documenti istituzionali sull’AI Act alla data di riferimento del corpus, con domande in italiano e fonti in italiano e in inglese.

## Riferimenti documentali del capitolo

[1] Parlamento europeo e Consiglio dell’Unione europea (2024). Regolamento (UE) 2024/1689 del 13 giugno 2024. [Testo originario](https://eur-lex.europa.eu/eli/reg/2024/1689/oj/ita).

[2] Parlamento europeo e Consiglio dell’Unione europea (2026). Regolamento (UE) 2026/1744 dell’8 luglio 2026. [Digital Omnibus sull’IA](https://eur-lex.europa.eu/eli/reg/2026/1744/oj/ita).

[3] Commissione europea. [Avviso legale e condizioni di riutilizzo](https://commission.europa.eu/legal-notice_en).

I riferimenti puntuali alle evidenze sono inclusi nei blocchi JSON del § 5.3. Il [manifest del corpus](../../../backend/data/ai_act/manifest.json) riporta i nomi dei file e le fonti originali.
