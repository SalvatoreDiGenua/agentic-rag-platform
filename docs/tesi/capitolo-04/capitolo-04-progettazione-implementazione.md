# Capitolo 4 - Progettazione e implementazione di Agentic RAG Platform

All’interno di Agentic RAG Platform, documento e pagina costituiscono il riferimento condiviso per il recupero, il grafo e le citazioni. L’identificatore assegnato a ciascuna pagina in fase di ingestione può successivamente figurare tra le evidenze di una relazione, tra le fonti collegate a una risposta e nella vista del PDF. Seguire tale riferimento consente di ricostruire il percorso attraverso cui il sistema giunge dai documenti alla risposta.

La raccolta AI Act accompagna la descrizione dell’ontologia e del recupero a grafo. Nel corpus, il testo originario del regolamento, gli orientamenti e i capitoli del codice di buone pratiche trattano concetti comuni e contengono rimandi espliciti. Un esempio è il richiamo all’articolo 53 nel capitolo sulla trasparenza e in quello sul diritto d’autore. Questi rimandi permettono di osservare quali entità e relazioni convenga rappresentare per raggiungere più fonti a partire da uno stesso articolo.

## 4.1 Obiettivi, scenari d’uso e requisiti funzionali e non funzionali

Il prototipo consente di organizzare documenti PDF in raccolte, avviare una conversazione entro una raccolta e risalire ai passaggi impiegati per costruire una risposta. Un utente può chiedere la definizione di un termine, cercare una disposizione e i documenti che la richiamano oppure precisare una domanda in un turno successivo. Il perimetro documentale stabilito all’apertura della conversazione vale anche per la lettura delle singole pagine. I documenti indipendenti costituiscono un perimetro distinto.

L’utente può consultare le attività degli strumenti, aprire le citazioni e visualizzare il grafo di una raccolta. Il ciclo dell’ontologia prevede un passaggio di revisione prima che un nuovo vocabolario incida sull’indicizzazione. L’ingestione espone lo stato e l’avanzamento perché l’estrazione, il calcolo degli embedding e l’eventuale costruzione del grafo richiedono tempi diversi da quelli di un’interazione con la chat.

Sul piano non funzionale, il progetto prescrive la tracciabilità delle fonti, il contenimento del lavoro per richiesta e il recupero dei lavori interrotti. La tracciabilità dipende da identificatori e intervalli di testo conservati lungo la pipeline. Il contenimento dipende da limiti sui PDF, sulla dimensione del grafo caricato e sulle operazioni degli agenti. Le operazioni asincrone salvano il proprio stato così che il worker possa riprendere il lavoro. Questi requisiti descrivono proprietà e meccanismi del prototipo. Le misure di latenza e qualità del recupero appartengono alla valutazione sperimentale del capitolo 5.

## 4.2 Architettura generale: frontend Angular, API FastAPI, PostgreSQL/pgvector, worker e gateway LLM

Il frontend Angular mostra le viste per documenti, raccolte e conversazioni. L’API FastAPI riceve le richieste, verifica la sessione e crea i servizi necessari per l’operazione. I repository applicano i vincoli di persistenza e di accesso al perimetro documentale. PostgreSQL archivia PDF, testo estratto, vettori, conversazioni, stati dei lavori e snapshot RDF. L’estensione pgvector supporta la ricerca sugli embedding. Il gateway LLM riceve le richieste dei componenti che generano o valutano testo e di quelli che estraggono strutture dal corpus.

Il worker esegue le operazioni differite. Dopo la registrazione del caricamento, può estrarre pagine, calcolare embedding e pubblicare il documento con il relativo indice. I lavori sulle raccolte possono aggiornare i metadati, generare una proposta ontologica o ricostruire il grafo. La conversazione è invece gestita dall’API. Per ogni turno il servizio carica la cronologia utile, configura gli strumenti nel perimetro della conversazione e salva l’esito. Lo streaming rende disponibili gli aggiornamenti mentre l’elaborazione è in corso.

![Architettura del prototipo con utente, frontend, API, database, worker e gateway LLM](assets/figura-04-01-architettura-piattaforma.png)

**Figura 4.1.** Componenti e flussi principali del prototipo.

Il backend configura tramite il gateway le chiamate ai modelli linguistici. Il calcolo degli embedding e il reranking seguono percorsi applicativi separati. Il processo che serve la chat e il worker condividono la configurazione di base del backend, ma assumono ruoli distinti nella distribuzione Docker.

## 4.3 Modello dei dati: documenti, pagine, chunk, conversazioni, raccolte e snapshot del grafo

Il documento contiene il PDF e il riferimento alla raccolta, quando presente. Una pagina conserva il testo estratto e il numero fisico nel PDF. Un chunk possiede un identificatore, il testo normalizzato e il riferimento alla pagina iniziale. Gli intervalli associati al chunk indicano le pagine e le posizioni effettivamente occupate dal testo sorgente. Questa rappresentazione consente a uno stesso chunk di attraversare un confine di pagina e permette di ricostruire una citazione per ciascuna porzione pertinente.

**Tabella 4.1.** Oggetti persistiti e funzione nella pipeline.

| Oggetto | Funzione |
| --- | --- |
| Documento e pagina | Conservano il PDF, il testo estraibile e il riferimento alla posizione nel documento. |
| Chunk padre e foglia | Collegano il contesto esteso alle unità di ricerca. Il vettore è calcolato per le foglie. |
| Raccolta | Definisce il perimetro documentale e può puntare a una versione ontologica approvata. |
| Conversazione e messaggi | Conservano il perimetro, la cronologia, le risorse citate, le attività degli strumenti e lo stato della verifica quando disponibile. |
| Snapshot RDF | Conserva per documento le asserzioni in Turtle e la versione ontologica usata per l’indicizzazione. |

Il repository del grafo può sostituire in modo atomico lo snapshot di un documento. Il recupero a grafo richiede uno snapshot compatibile con l’ontologia attiva per ogni documento della raccolta. Anche un solo snapshot mancante o incompatibile rende indisponibile il grafo della raccolta. Per esempio, subito dopo l’approvazione di una nuova ontologia gli snapshot precedenti possono ancora esistere nel database, ma il recupero a grafo richiede quelli compatibili con la versione ora attiva. Gli embedding rimangono associati ai chunk e sono disponibili al recupero vettoriale secondo il perimetro applicato.

## 4.4 Ingestione dei PDF: estrazione, chunking gerarchico, embedding in batch e riferimenti alla fonte

Il processore legge il PDF con `pypdf` e percorre le pagine in ordine fisico. Per le pagine non ruotate, l’estrattore prova a conservare la disposizione del testo e ripiega sulla modalità ordinaria se l’estrazione con layout fallisce. Se rileva righe ripetutamente divise in due colonne, usa l’estrazione in ordine di flusso per ridurre l’interferenza fra colonne. Applica limiti al numero di pagine e alla quantità di testo estratto. Le pagine prive di testo vengono omesse dall’indice testuale e un PDF che richiede interamente OCR non è indicizzabile con il processore disponibile.

Il servizio di chunking costruisce una gerarchia con separazione per frasi e paragrafi e senza sovrapposizione. Il budget delle foglie è ricavato dal tokenizer usato per gli embedding. Nel caso di un padre con un solo figlio, il servizio mantiene il figlio ed evita di conservare la rappresentazione ridondante del padre. Durante la costruzione della gerarchia il servizio ricostruisce la posizione di ciascun segmento nel testo estratto. Conserva gli intervalli necessari per ritrovare i passaggi sulla pagina anche quando indicizzazione e ricerca operano su una forma normalizzata.

Il calcolo degli embedding avviene dopo la costruzione dei chunk e raggruppa le foglie in batch. Il servizio verifica che il numero di vettori corrisponda al numero di testi e che ciascun vettore rispetti i controlli dimensionali e sui valori. Tenere separati foglia e padre permette di trovare con il vettore un passaggio breve e di recuperare, se necessario, un contesto più ampio già associato allo stesso documento.

## 4.5 Ingestione asincrona: avanzamento, annullamento, retry, lease e recupero da interruzioni

L’API accetta il PDF e registra un lavoro persistente. Il worker riceve le operazioni attraverso Procrastinate, usando come origine i lavori già registrati nelle transazioni del database. Il dispatch può ripetere la scansione delle operazioni da pubblicare. La revisione del lavoro e il token di esecuzione permettono di riconoscere una consegna relativa a uno stato precedente. Il repository acquisisce il lavoro e assegna un *lease*, cioè un diritto temporaneo di proseguire, rinnovato periodicamente con un heartbeat.

Lo stato del lavoro distingue le fasi di estrazione, suddivisione, calcolo dei vettori e persistenza. Nel corso dell’estrazione per pagina e del calcolo per batch, il worker verifica più volte che il lavoro sia ancora valido. L’annullamento modifica lo stato persistente. Il worker interrompe l’elaborazione al controllo successivo. Prima della pubblicazione, il repository verifica di nuovo che il worker possa completare il lavoro. Pagine, chunk e stato finale vengono pubblicati nella transazione che rende disponibile il documento indicizzato.

La perdita del lease consente un nuovo tentativo dopo la scadenza. Gli errori temporanei possono essere riprovati entro i limiti previsti. Un PDF invalido o oltre i limiti di capacità richiede invece un intervento sul documento. Per il grafo esistono checkpoint distinti dall’ingestione vettoriale. I risultati intermedi dell’estrazione possono essere riusati quando corrispondono al documento, alla versione ontologica e alla configurazione di estrazione previste dal lavoro corrente.

## 4.6 Raccolte documentali, metadati automatici e routing iniziale della conversazione

La raccolta lega documenti, metadati descrittivi e configurazione ontologica. Il worker può proporre nome, descrizione e parole chiave da estratti del corpus. I campi marcati come manuali vengono preservati anche in caso di aggiornamento automatico. La descrizione della raccolta alimenta il catalogo consultato dal servizio di routing iniziale.

L’API di avvio riceve la prima domanda e la modalità di selezione. In modalità manuale, il servizio controlla che il perimetro scelto esista. In modalità automatica, usa il catalogo disponibile e verifica che gli identificatori restituiti dal classificatore appartengano a quel catalogo. Se occorre scegliere fra più opzioni oppure il classificatore non individua una corrispondenza, il servizio restituisce un esito da risolvere prima di creare la conversazione. Quando la conversazione è creata, l’identificatore del perimetro è persistito. I turni successivi caricano tale valore dal database e lo applicano ai servizi di ricerca e di lettura delle pagine.

Nel caso AI Act, il routing iniziale può scegliere la raccolta che contiene i documenti europei. Il recupero dovrà poi trovare l’articolo o il passaggio richiesto entro quella raccolta. Le relazioni dell’ontologia intervengono nella seconda operazione perché organizzano il materiale già incluso nel perimetro.

## 4.7 Ontologie di dominio: generazione, modifica, approvazione umana, versionamento e reindicizzazione

Nel prototipo l’ontologia è il vocabolario con cui si descrive un dominio. Definisce quali tipi di entità si possono estrarre, come sono organizzati e quali tipi possono comparire ai due estremi di una relazione. Per esempio, `Articolo` può essere una classe e l’articolo 53 del regolamento una sua istanza. Un predicato `richiamaArticolo` con dominio `SezioneGuida` e codominio `Articolo` descrive un rimando da una sezione a un articolo. L’asserzione secondo cui una sezione specifica richiama l’articolo 53 appartiene al grafo delle istanze e può essere collegata alla pagina in cui il rimando compare.

La creazione di una proposta avviene in modo asincrono. Gli estratti della raccolta vengono inviati al modello, che produce uno schema strutturato. Tale schema può includere etichette, descrizioni, sinonimi, classi superiori e riferimenti documentali per le definizioni. Il backend controlla l’unicità degli identificatori, l’assenza di cicli nella gerarchia e l’esistenza delle classi dichiarate come dominio e codominio. Quando un termine contiene un’evidenza, il servizio verifica che la pagina appartenga a un documento della stessa raccolta e contenga il testo citato. La proposta viene quindi tradotta in Turtle dal compilatore, che assegna le risorse a uno spazio di nomi della raccolta mantenendo il vocabolario generico.

Una proposta rimane modificabile finché è in bozza. L’approvazione rende attiva la versione, sostituisce l’eventuale versione approvata precedente e accoda la reindicizzazione nella stessa transazione. La versione attiva vincola sia l’estrattore sia la scrittura delle asserzioni RDF, comprese le verifiche sui tipi degli estremi. Durante la reindicizzazione il recupero a grafo può risultare temporaneamente indisponibile, perché per la raccolta richiede snapshot compatibili con la versione attiva.

### La raccolta AI Act nel prototipo

Nell’ontologia della raccolta AI Act, `CodeOfPractice` e `Provider` sono sottoclassi di `Regulation`. La relazione `covers` ammette quindi agli estremi anche entità con ruoli diversi, come un codice di buone pratiche e un fornitore. Per recuperare passaggi a partire da un rimando preciso, serve distinguere l’articolo richiamato, la sezione che lo cita e il tema trattato da quella sezione. La tabella 4.2 propone uno schema che rende espliciti questi legami.

**Tabella 4.2.** Schema illustrativo per i rimandi fra il regolamento e i documenti del corpus AI Act.

| Tipo di elemento | Identificatore | Significato e vincoli |
| --- | --- | --- |
| Classe | `AttoNormativo` | Atto identificato da numero e anno. |
| Classe | `Articolo` | Disposizione identificata dal numero dell’atto e dal numero dell’articolo. |
| Classe | `DocumentoDiSupporto` | Documento del corpus che accompagna o discute il testo normativo. |
| Sottoclasse | `CodiceBuonePratiche` | Sottotipo di `DocumentoDiSupporto`. |
| Classe | `SezioneGuida` | Capitolo o sezione identificabile di un documento di supporto. |
| Classe | `Tema` | Argomento identificabile, come trasparenza o diritto d’autore. |
| Relazione | `appartieneAdAtto` | `Articolo` → `AttoNormativo`. |
| Relazione | `appartieneADocumento` | `SezioneGuida` → `DocumentoDiSupporto`. |
| Relazione | `richiamaArticolo` | `SezioneGuida` → `Articolo`. |
| Relazione | `trattaTema` | `SezioneGuida` → `Tema`. |

I rimandi che motivano `richiamaArticolo` sono verificabili nel corpus. L’articolo 53 compare a pagina PDF 84 del regolamento originario [1]. Il capitolo sulla trasparenza lo richiama, per esempio, a pagina PDF 2 [2]. Il capitolo sul diritto d’autore lo richiama a pagina PDF 3 [3]. Le due sezioni possono quindi avere archi distinti verso la stessa istanza `Regolamento (UE) 2024/1689, art. 53`. Ogni arco avrebbe la propria evidenza. Il numero dell’atto nell’identità dell’articolo aiuta a distinguere disposizioni omonime di atti diversi.

![I capitoli sulla trasparenza e sul diritto d’autore richiamano l’articolo 53 del regolamento](assets/figura-04-02-rimandi-articolo-53.png)

**Figura 4.2.** Due rimandi documentali verso la stessa istanza di `Articolo`. Gli archi illustrano il vocabolario proposto nella tabella 4.2.

Il percorso corrisponde alla domanda «Quali capitoli del codice di buone pratiche richiamano l’articolo 53 e quali temi trattano?». A partire dall’articolo, il primo passaggio individua le sezioni che lo citano e il secondo raggiunge i temi. In una prova locale, le asserzioni sono state costruite a mano a partire dalle due pagine del codice e l’entità iniziale è stata passata esplicitamente al retriever. A un passaggio il retriever ha restituito le due evidenze dei rimandi. A due passaggi ha restituito anche le due evidenze associate ai temi. La prova mostra il funzionamento dell’attraversamento su istanze predisposte. In una conversazione, la stessa operazione dipenderebbe dall’approvazione del vocabolario, dall’estrazione corretta delle istanze e dal collegamento della domanda all’entità giusta.

## 4.8 Costruzione del KG: estrazione strutturata, verifica delle citazioni, identità delle entità e provenienza

L’estrattore riceve segmenti testuali con indicazione delle pagine di origine. Il modello propone entità e relazioni in un formato strutturato e restituisce, per ciascuna evidenza candidata, una citazione del testo. Il codice localizza la citazione negli intervalli sorgente, controlla i riferimenti alle pagine e richiede riscontro per gli estremi della relazione. Se è attiva un’ontologia di dominio, l’estrattore accetta soltanto i predicati e le classi ammessi e controlla i tipi di soggetto e oggetto. Questo riduce le asserzioni incompatibili con il vocabolario. Il controllo riscontra la citazione e i tipi degli estremi. La validità della relazione dipende dal significato del passaggio citato.

L’identità di un’entità determina se i suoi collegamenti possono essere riuniti fra più documenti. Il codice normalizza i nomi e costruisce identificatori stabili che tengono conto del tipo e del perimetro. Per le entità di dominio può usare una descrizione definitoria riscontrata nel testo. Il sistema mantiene una distinzione fra nomi omonimi quando mancano elementi per collegarli in modo affidabile. Nel caso dell’AI Act, usare una dicitura come «articolo 53» senza contesto espone a collisioni. Identificare esplicitamente atto e articolo rende controllabile l’unificazione delle menzioni.

Il grafo registra sia la tripla soggetto–predicato–oggetto sia una risorsa che rappresenta l’asserzione e la collega alle evidenze. L’evidenza conserva riferimenti a documento, pagina e chunk, inoltre riporta il testo e le posizioni di inizio e fine. Anche una menzione può avere un’evidenza. La separazione permette di risalire alla premessa testuale usata dal recupero. Quando una regola OWL 2 RL orienta la scelta di una relazione, come nella consultazione della direzione inversa di `partOf`, la citazione risale alla premessa asserita che porta l’evidenza.

## 4.9 Implementazione del retrieval vettoriale, a grafo e ibrido; fallback e modalità effettiva

Il servizio calcola l’embedding della query e cerca i chunk foglia nel perimetro della conversazione. Filtra i candidati per similarità coseno, li ordina per distanza coseno crescente e limita il risultato a `top_k`, salvo l’ampliamento dei candidati per il reranking. Lo schema PostgreSQL definisce un indice HNSW sul vettore. Se il reranker è richiesto e disponibile, il servizio recupera un insieme più ampio di candidati e lo riordina prima di restituire i primi `top_k`. Il contesto può essere esteso sostituendo un gruppo di foglie con il padre quando almeno due risultati condividono quello stesso segmento padre.

Entro un limite di byte, il recupero a grafo carica gli snapshot compatibili. Collega la query a entità candidate mediante nomi ed etichette oppure, dopo averli verificati nel grafo, usa gli identificatori forniti dal planner. Interroga le relazioni asserite adiacenti e percorre al massimo due passaggi. L’ordinamento considera la distanza dalle entità iniziali e la pertinenza dei predicati. Il recupero può usare menzioni documentate e promuovere un contesto definitorio quando lo richiede il tipo di domanda. In entrambi i casi, il risultato viene ricondotto ai chunk e ai passaggi sorgente; il testo incluso nella risposta rimane verificabile nelle pagine.

In modalità ibrida i ranking vengono fusi con la Reciprocal Rank Fusion descritta al §2.9. Un chunk presente in entrambe le liste compare una volta sola e riceve il contributo delle due posizioni. Se solo il grafo produce risultati, il servizio restituisce quelli con modalità a grafo. Se il grafo non produce risultati, il servizio restituisce l’esito vettoriale, anche quando è vuoto. L’esito riporta il motivo del ripiego quando disponibile. La modalità esclusivamente a grafo, invece, può restituire un insieme vuoto senza inizializzare il modello vettoriale. La distinzione fra modalità richiesta ed effettiva è rilevante anche per interpretare un confronto del capitolo 5.

## 4.10 Implementazione dei due percorsi agentici e della comprensione opzionale della domanda

La configurazione applicativa seleziona il percorso LangGraph o LangChain. I due percorsi condividono i servizi di retrieval e verifica, mentre la sequenza di controllo è organizzata in modo diverso. In LangGraph i nodi esplicitano le operazioni del turno. Dopo l’inquadramento della richiesta, il grafo può cercare, valutare i passaggi, leggere ulteriori evidenze, preparare una bozza e verificarla. L’esito della valutazione può condurre a un nuovo tentativo mirato. Il grafo può anche indirizzare una richiesta al catalogo o rispondere direttamente quando il compito lo consente.

In LangChain il modello può scegliere gli strumenti esposti, fra cui ricerca, valutazione dei chunk, lettura della pagina e verifica. Il middleware stabilisce limiti per gli strumenti e controlla se la risposta finale è coerente con la bozza che ha ricevuto la verifica. I due percorsi condividono il contesto della singola esecuzione, che conserva la modalità di retrieval, il perimetro, le evidenze disponibili e lo stato della verifica.

La comprensione della domanda può essere abilitata con `QUERY_UNDERSTANDING_ENABLED`, disattivata per impostazione predefinita nel sorgente. Il planner può proporre una domanda autonoma, una query principale, una variante per il recupero e identificatori di entità fra quelli disponibili. Può inoltre indicare che serve un chiarimento. La politica di ricerca controlla le ripetizioni e, nei tentativi correttivi, può tener conto degli aspetti lasciati scoperti dal recupero precedente. Il percorso LangGraph dispone anche di una riformulazione nel nodo di instradamento quando il planner opzionale è inattivo.

## 4.11 Verifica, attribuzione delle evidenze, risposte parziali e stati di validazione

La verifica della bozza avviene dopo aver valutato i passaggi. Un controllo iniziale stima la pertinenza degli estratti recuperati e identifica quali parti della domanda sono coperte. Un secondo controllo analizza le affermazioni della risposta proposta confrontandole con passaggi numerati. Il contesto di esecuzione tiene traccia delle fonti rese disponibili dagli strumenti e risolve i riferimenti del verificatore usando quel registro. L’attribuzione può quindi collegare ciascuna affermazione a chunk e pagine compresi nel perimetro del turno.

Se il verificatore approva la bozza e la valutazione del recupero ha registrato una copertura incompleta della domanda, il servizio assegna lo stato `partial_verified`. Negli altri casi di grounding positivo assegna `verified`. Quando il grounding non dà esito positivo, la finalizzazione può restituire un testo di ripiego senza le attribuzioni riservate al testo verificato. Altri stati rappresentano esiti differenti, fra cui `insufficient_evidence`, `unavailable` ed `execution_limit_reached`. Rispettivamente segnalano evidenze insufficienti, indisponibilità del controllo e raggiungimento di un limite di esecuzione. Il servizio applica le proprie regole di finalizzazione prima di salvare testo, risorse e stato. Un esito positivo attesta il giudizio del verificatore nei limiti discussi al §3.10.

Un’aggiunta successiva può introdurre una nuova condizione, una data o un riferimento privo di supporto. Il percorso LangChain controlla tale corrispondenza nel middleware, mentre LangGraph affida la transizione dalla verifica alla finalizzazione ai propri nodi. Le fonti attribuite al messaggio sono salvate nella cronologia. La risposta sincrona può inoltre esporre la mappatura affermazione–evidenze del turno, che il modello dati corrente tratta come transitoria.

## 4.12 Esperienza d’uso: chat, cronologia, attività degli strumenti, citazioni e consultazione del PDF

La schermata di chat consente di avviare la conversazione e riprenderla dalla cronologia. Durante un turno l’endpoint di streaming invia oggetti JSON su righe separate, nel formato NDJSON. Gli eventi `tool_activity` descrivono l’avvio e l’esito delle operazioni. Il contenuto della risposta è inviato dopo la conclusione dell’elaborazione del turno. Seguono le citazioni e l’evento finale con identificativi, stato di verifica, agente e, se disponibile, rilevazione dei token. Il frontend può mostrare l’avanzamento degli strumenti mentre attende la risposta.

Le citazioni collegano ogni estratto al nome del documento e alla sua pagina fisica. Se un chunk oltrepassa il confine di una pagina, il backend espone i frammenti con le rispettive pagine. La vista di dettaglio apre il PDF e cerca l’estratto nella pagina corrispondente. La lettura del passaggio nel suo contesto permette di verificare la formulazione e di capire, per esempio, se il brano provenga dall’articolo stesso o da un documento di supporto che lo richiama.

## 4.13 Ispezione della conoscenza: editor ontologico, mappa del grafo e visualizzazione degli embedding

L’editor dell’ontologia mostra classi e relazioni con le rispettive proprietà. L’utente può intervenire sulla bozza prima di approvarla e consultare le versioni disponibili. Nel caso AI Act, per esempio, permette di vedere che il dominio e il codominio di `covers` sono entrambi `Regulation`. Questa informazione spiega quali estremi può accettare l’estrattore quando usa la versione attiva.

La mappa della conoscenza espone entità e relazioni estratte, con informazioni sullo stato dei documenti e accesso alle evidenze disponibili. La visualizzazione separa il vocabolario dalle asserzioni del corpus. Selezionare un collegamento serve a risalire ai passaggi che lo documentano, mentre l’editor serve a ispezionare il tipo di collegamento consentito. I limiti di visualizzazione e la versione degli snapshot condizionano ciò che la mappa può mostrare in una determinata richiesta.

Una vista distinta proietta i vettori in due dimensioni con la Principal Component Analysis (PCA). Consente di esplorare la disposizione dei chunk nel piano e, quando presente, l’embedding della query. Il retrieval vettoriale usa lo spazio originario. Le vicinanze nella proiezione aiutano quindi a esaminare esempi e a formulare ipotesi sul corpus. Le prestazioni del retrieval vanno misurate sui risultati restituiti per le domande di valutazione.

## 4.14 Distribuzione Docker, configurazione, autenticazione e limiti operativi del prototipo

Docker Compose configura quattro servizi, per database, backend, worker e frontend. L’API dipende dal controllo di disponibilità del database. Il worker usa l’immagine del backend con un comando dedicato e senza porte pubblicate. La configurazione di Compose pubblica l’API sull’indirizzo di loopback dell’host e rende disponibile il frontend sulla porta 8080. I volumi conservano i dati PostgreSQL e la cache dei modelli. Il gateway può essere raggiunto dall’API e dal worker tramite l’indirizzo configurato per l’host. La ricognizione dello stack locale ha confermato l’avvio dei quattro servizi e la risposta positiva del controllo di salute per API e database.

L’accesso all’API protetta richiede una sessione. Il login verifica le credenziali e imposta un cookie firmato con attributo `HttpOnly`. La configurazione controlla gli attributi del cookie e le origini delle richieste ammesse. La raccolta delimita il contesto consultato dall’agente, mentre la sessione protegge l’accesso all’applicazione. Le due funzioni operano a livelli distinti.

Il prototipo dipende dalla qualità del testo estraibile, dalla disponibilità dei modelli e dalla compatibilità degli snapshot. La ricostruzione del grafo estrae entità e relazioni dai segmenti testuali, conservando gli intervalli delle pagine di origine. Durante la reindicizzazione il recupero a grafo può risultare indisponibile. I limiti sul numero di passaggi e sulla quantità di Turtle caricata restringono l’ampiezza della ricerca. Anche con i controlli implementati, la qualità dell’estrazione, l’utilità del vocabolario di dominio e la correttezza delle risposte rimangono proprietà da misurare. Il confronto previsto nel capitolo 5 usa lo stesso corpus e gli stessi quesiti per le diverse configurazioni.

## Riferimenti documentali del capitolo

[1] Parlamento europeo e Consiglio dell’Unione europea. *Regolamento (UE) 2024/1689*, testo originario in italiano, articolo 53, p. PDF 84. [PDF ufficiale](https://op.europa.eu/o/opportal-service/download-handler?identifier=dc8116a1-3fe6-11ef-865a-01aa75ed71a1&format=pdfa2a&language=it&productionSystem=cellar&part=).

[2] *General-Purpose AI Code of Practice. Transparency Chapter*, versione inglese, p. PDF 2. [PDF ufficiale](https://ec.europa.eu/newsroom/dae/redirection/document/118120).

[3] *General-Purpose AI Code of Practice. Copyright Chapter*, versione inglese, p. PDF 3. [PDF ufficiale](https://ec.europa.eu/newsroom/dae/redirection/document/118115).
