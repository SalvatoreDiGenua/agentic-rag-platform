# Capitolo 1: piano di scrittura e note di revisione

Stato: bozza in preparazione, 17 novembre 2026. Documento destinato al lavoro redazionale, separato dal testo del capitolo.

## Mandato e perimetro

Scrivere in italiano il primo capitolo di una tesi sperimentale di master in AI Engineering, seguendo le sezioni 1.1-1.9 dell'indice approvato dall'autore. Il lettore conosce le basi dell'informatica e dell'apprendimento automatico, ma non necessariamente i sistemi RAG. Il capitolo deve spiegare problema, funzionamento e principali scelte implementative; non deve riportare risultati del prototipo, interpretazioni giuridiche o descrizioni di funzionalità non verificate. Gli esempi di dominio saranno illustrativi e distinti da risultati e risposte normative.

## Piano registrato prima della stesura

| Sezione | Percorso del lettore e funzione | Evidenze e limite inferenziale |
| --- | --- | --- |
| 1.1 | Dalla generazione di sequenze al problema della conoscenza documentale; distinguere parametri e contesto | Vaswani; Brown; nessuna generalizzazione delle prestazioni ai modelli attuali |
| 1.2 | Definire retrieval e generazione; distinguere il modello originale dalle pipeline applicative; mostrare i due flussi | Lewis; diagramma concettuale originale, non riproduzione di una figura pubblicata |
| 1.3 | Tradurre il meccanismo in esigenze applicative e requisiti di verifica | Esempi progettuali originali; Gao per il rapporto fra risposta e citazioni; nessuna risposta giuridica |
| 1.4 | Chiarire quali problemi affrontano ricerca, fine-tuning, RAG e contesto lungo | Brown; Li; Liu; nessuna graduatoria universale fra approcci |
| 1.5 | Seguire il documento dalla fonte al segmento rintracciabile | Chen; ragionamento progettuale su PDF, metadati e versioni; nessuna dimensione ottimale universale dei chunk |
| 1.6 | Spiegare come domanda e segmenti diventano vettori e come si cercano i candidati | Reimers; Karpukhin; Malkov; distinguere vicinanza vettoriale, pertinenza e supporto |
| 1.7 | Dai candidati al contesto effettivo: k, soglie, reranking, ridondanza e budget | Nogueira; Liu; definire le variabili e non trattare i punteggi come probabilità calibrate |
| 1.8 | Motivare la separazione fra unità di recupero e di contesto; spiegare padre/figli | Esempio originale; Sarthi per una diversa gerarchia basata su sintesi, esplicitamente distinta |
| 1.9 | Distinguere errori di recupero, generazione e verifica; collegare ai capitoli successivi | Gao; Es; Asai; Edge; non affermare che il grafo o l'agente risolvano necessariamente gli errori |

La progressione interna di ogni sezione seguirà definizione del problema, spiegazione del meccanismo, conseguenza progettuale ed eventuale limite. I risultati della letteratura saranno riferiti ai rispettivi studi, senza trasferirne valori o superiorità al progetto di tesi.

## Stato delle fonti

Sono stati aperti i record primari arXiv delle opere citate e, per i passaggi tecnici principali, le relative versioni HTML. I riferimenti numerati del capitolo costituiscono la mappa leggibile delle evidenze. Titoli, autori principali e identificatori sono stati controllati dall'assistente; la revisione bibliografica e scientifica dell'autore resta da svolgere. Nessuna fonte viene qualificata come verificata da una persona che non abbia effettuato tale verifica.

Il formato bibliografico è provvisorio, basato su riferimenti numerati e collegamenti ai record primari. La numerazione è locale al capitolo e andrà riconciliata con la bibliografia complessiva. Le regole editoriali specifiche del master non sono state fornite; non viene dichiarata conformità a un regolamento universitario.

## Strumenti e trattamento del testo

Applicate le istruzioni delle skill `scientific-writing` e `academic-writing-skills` per pianificazione, distinzione fra evidenze e interpretazioni, citazioni e revisione della leggibilità.

Alla prima stesura, la skill `remove-ai-marks` era stata letta ma il relativo servizio non era raggiungibile. Dopo che l'autore ne ha comunicato la disponibilità, il 17 novembre 2026 sono stati eseguiti `/health`, `/capabilities`, `/inspect` e `/clean` tramite il servizio versione 0.7.0. Non sono stati usati strumenti locali in sostituzione del servizio.

L'ispezione non ha rilevato metadati AI, C2PA o caratteri Unicode sospetti: `suspicious_total=0`, `findings=[]`, `layer_a_hits=[]`. La pulizia Markdown è stata comunque eseguita e ha restituito `changed=false`: 36.587 byte in ingresso e in uscita, senza rilievi residui. La copia `capitolo-01-rag-fondamenti-applicazioni-implementazione.cleaned.md` è identica all'originale, con hash SHA-256 `7f23fc411001ea820b21a92abaaf11ba5879dbe74babce1f08cb7b2b03235486`. Formule, citazioni, testo e indicazione di bozza sono rimasti invariati.

Il servizio non disponeva di rilevatori di watermark statistici configurati (`markllm`, `gumbel` e `claude-text` disabilitati). Non è stata eseguita una riscrittura Layer B e non viene attestata l'assenza di watermark statistici o la non rilevabilità del testo. Una eventuale successiva revisione stilistica dovrà preservare significato, citazioni e dichiarazioni d'uso richieste dall'ateneo.

Su successiva richiesta dell'autore è stato eseguito anche `POST /detect` sulla copia `.cleaned.md`. Il servizio ha restituito `ok=true`, `kind=container`, `detections=[]`, nessun metadato AI/C2PA e `suspicious_total=0`. Un nuovo controllo delle capacità ha confermato che `markllm`, `gumbel` e `claude-text` erano ancora disabilitati. La risposta vuota non costituisce quindi una verifica negativa tramite quei rilevatori statistici. Il comando non ha modificato il file.

### Successiva attivazione del backend statistico

Il 17 novembre 2026 è stato attivato MarkLLM con schema KGW e modello CPU `facebook/opt-125m`. Il servizio esteso è disponibile sulla porta locale 8765, nel container `watermarks-remover-statistical`; quello originale è conservato e arrestato per consentire il ripristino. Configurazione e istruzioni sono in `docs/tesi/strumenti/watermarks-statistical/`.

Il controllo del codice del servizio ha chiarito che `/detect` sui Markdown esegue l'ispezione del contenitore e non i rilevatori testuali. La precedente risposta `detections=[]` riguardava quindi quel percorso. Per il nuovo controllo sono stati inviati gli stessi byte del capitolo con nome logico `capitolo-01.txt`, senza rinominare né modificare il file sul disco.

Il backend è stato collaudato con due campioni generati nella stessa configurazione KGW: il campione marcato è stato riconosciuto, con score `8.74989986591569`; quello non marcato non è stato segnalato, con score `-1.6406062248591917`; la soglia era `4.0`. Il collaudo positivo/negativo è superato.

La successiva chiamata `/detect` sul capitolo ha restituito `kind=text` e `markllm.available=true`: il rilevatore ha effettivamente eseguito l'analisi, con score `2.3440136247268097`, soglia `4.0` e `is_watermarked=false`. La stilometria ha riportato score `0.1225` e densità `low`; è un indicatore euristico, non una determinazione della paternità del testo. Il report integrale è salvato in `docs/tesi/strumenti/watermarks-statistical/capitolo-01-detect.json`.

Questi risultati sono riferiti al profilo KGW di ricerca. La configurazione e la chiave eventualmente usate nella generazione del capitolo non sono note: il risultato non dimostra l'assenza di watermark proprietari. Gumbel resta non configurato perché richiede la chiave effettiva di generazione; il connettore Claude nel codice installato è un segnaposto non implementato. Non sono state inventate chiavi per far comparire questi rilevatori come attivi. Il capitolo e la copia `.cleaned.md` non sono stati modificati.

Per la provenienza degli strumenti di scrittura, si registra qui, fuori dalla bibliografia scientifica sul RAG: Kassis, T., Agarwal, V., He, Y., Patel, D., e Brueckner, A. M. (2026). *Scientific Agent Skills: A Library of Procedural Knowledge for Research Agents*. [arXiv:2609.00065](https://arxiv.org/abs/2609.00065). Record consultato il 17 novembre 2026. La forma dell'eventuale dichiarazione d'uso degli strumenti nella tesi dovrà essere concordata con l'autore e con le indicazioni dell'ateneo.

## Revisione del candidato

File esaminato: `capitolo-01-rag-fondamenti-applicazioni-implementazione.md`. Dopo le correzioni, il corpo del capitolo contiene circa 4.600 parole; la bibliografia comprende 15 riferimenti. Hash SHA-256 del candidato controllato: `7f23fc411001ea820b21a92abaaf11ba5879dbe74babce1f08cb7b2b03235486`.

Due agenti hanno effettuato letture indipendenti dell'intero candidato precedente, rispettivamente per prerequisiti concettuali e progressione del discorso. Sono revisioni AI, non verifiche umane delle fonti. Le modifiche successive sono state ricontrollate dall'assistente principale; non si attribuisce ai due revisori la lettura di una versione diversa da quella loro fornita.

### Rilievi e correzioni

- **Sezioni 1.4 e 1.5:** il lettore incontrava finestra di contesto, embedding e offset prima di una spiegazione sufficiente. Sono state aggiunte definizioni locali; il collegamento alla trattazione degli embedding in 1.6 resta esplicito.
- **Sezione 1.7:** la definizione di top-k poteva essere letta come garanzia di trovare i migliori k risultati anche con un indice approssimato. È stato esplicitato che il risultato può differire dalla ricerca esaustiva.
- **Sezione 1.3:** il riferimento al caso AI Act presupponeva la conoscenza della raccolta. È stata aggiunta una presentazione minima dei tipi di documento e un rinvio alla descrizione del corpus nel capitolo sperimentale. Non sono state introdotte interpretazioni normative.
- **Passaggio 1.7 -> 1.8:** l'apertura della gerarchia dei chunk è stata collegata direttamente alla costruzione del contesto.
- **Sezione 1.9:** il problema delle domande relazionali è stato avvicinato alla discussione di GraphRAG, dopo errori, valutazione e strategie correttive. La descrizione di Self-RAG distingue positivamente il suo addestramento dalle pipeline con solo controllo finale.
- **Bibliografia:** la numerazione è stata riordinata secondo la prima comparsa. Ogni riferimento del corpo ha una voce e tutte le 15 voci sono richiamate.

### Esito dei quattro passaggi entro il perimetro del capitolo

1. **Argomentazione e struttura:** ricontrollate le nove sezioni e la progressione problema -> paradigma -> applicazioni -> scelte -> pipeline -> limiti. La chiusura prepara il capitolo sulla rappresentazione semantica senza anticipare risultati sperimentali.
2. **Evidenze e portata:** controllati i richiami ai lavori originali e i confini fra risultati della letteratura, schemi concettuali ed esempi progettuali. Il testo distingue RAG originale e pipeline modulari, HNSW e knowledge graph, gerarchia di contenimento e sintesi RAPTOR. La revisione delle fonti da parte dell'autore resta aperta.
3. **Prosa e comprensibilità:** riviste le definizioni al primo uso e i collegamenti segnalati dai lettori. Il controllo locale non ha individuato paragrafi integralmente duplicati; questo non equivale a un test di originalità o a un rilevatore di paternità del testo.
4. **Integrità della consegna:** verificate sezioni 1.1-1.9, corrispondenza e ordine dei riferimenti, unicità dei 15 identificatori arXiv, delimitatori delle quattro formule e del blocco Mermaid, assenza di segnaposto TODO/TBD/FIXME. Non è stata prodotta o verificata una resa impaginata PDF/Word; la destinazione richiesta è Markdown.

### Controllo conclusivo dei punti ciechi

I controlli conclusivi si sono concentrati su tre possibili confusioni: assumere che pertinenza equivalga a supporto; trasferire al prototipo la superiorità osservata in altri studi; trattare una struttura tecnica a grafo come conoscenza semantica. Il capitolo mantiene separate queste nozioni. Non vengono riportati valori di accuratezza, latenza o costo della piattaforma, né conclusioni sull'ontologia in elaborazione.

### Traccia delle fonti principali

| Riferimento nel capitolo | Fonte primaria e punto di supporto consultato | Stato |
| --- | --- | --- |
| [1] | arXiv:1706.03762, record e abstract: architettura Transformer | Controllo dell'assistente; revisione umana aperta |
| [2] | arXiv:2005.14165, record e abstract: esecuzione few-shot senza aggiornamenti dei parametri | Controllo dell'assistente; revisione umana aperta |
| [3] | arXiv:2005.11401v4, introduzione e sezione 2: memoria parametrica/non parametrica e modello RAG | Controllo dell'assistente; revisione umana aperta |
| [4] | arXiv:2305.14627v2, sezione 3: correttezza, precisione e copertura delle citazioni | Controllo dell'assistente; revisione umana aperta |
| [5] | arXiv:2004.04906v3, background e sezione 3.1: BM25 come riferimento, encoder e prodotto scalare | Controllo dell'assistente; revisione umana aperta |
| [6] | arXiv:2407.16833, record aggiornato; HTML v1, abstract e sezione 3: confronto condizionato alle configurazioni e ai costi studiati | Controllo dell'assistente; revisione umana aperta |
| [7] | arXiv:2307.03172v3, abstract e sezioni 2-3: posizione dell'informazione nel contesto | Controllo dell'assistente; revisione umana aperta |
| [8] | arXiv:2312.06648v3, abstract e introduzione: granularità di recupero | Controllo dell'assistente; revisione umana aperta |
| [9] | arXiv:1908.10084, record e abstract: rappresentazioni Sentence-BERT e similarità coseno | Controllo dell'assistente; revisione umana aperta |
| [10] | arXiv:1603.09320, record e abstract della v4: gerarchia di grafi di prossimità | Controllo dell'assistente; revisione umana aperta |
| [11] | arXiv:1901.04085v5, sezione 2: reranking con codifica congiunta domanda-passaggio | Controllo dell'assistente; revisione umana aperta |
| [12] | arXiv:2401.18059v1, abstract e introduzione: albero di sintesi ricorsive | Controllo dell'assistente; revisione umana aperta |
| [13] | arXiv:2309.15217v2, abstract e struttura della sezione 3: dimensioni distinte della valutazione | Controllo dell'assistente; revisione umana aperta |
| [14] | arXiv:2310.11511v1, abstract e introduzione: addestramento e token di riflessione | Controllo dell'assistente; revisione umana aperta |
| [15] | arXiv:2404.16130, record e abstract della v2: grafo di entità e sintesi di comunità | Controllo dell'assistente; revisione umana aperta |

La notazione matematica, il diagramma e gli esempi sono elaborazioni espositive originali della bozza; non sono presentati come risultati della piattaforma o riproduzioni di figure delle fonti. Prima dell'integrazione nella tesi vanno uniformati stile bibliografico, notazione e numerazione con gli altri capitoli. La pulizia tecnica tramite `remove-ai-marks` è stata successivamente eseguita senza modifiche al contenuto, come documentato nella sezione sugli strumenti.


## Revisione li-human del 17 novembre 2026

Revisione editoriale applicata ai file Markdown e DOCX; report corrente in `audit/li-human-2026-11-17/revision-summary.json` e riepilogo comune in `../revisione-li-human-capitoli-01-02.md`. Hash, confronti prima/dopo, originali, controlli del contenitore e rendering sono registrati per la nuova versione. I report precedenti con hash diversi sono storici. Il pannello locale conserva il verdetto FLAGGED, senza qualificarlo come prova di paternità. Equazioni, dati, riferimenti e significato tecnico preservati; nessuna nuova verifica integrale della letteratura.

## Integrazione sull’architettura applicativa del 19 novembre 2026

**Perimetro.** Nuovo §1.2.1 e sostituzione della Figura 1.1 con una vista dei componenti applicativi. Il flusso esplicita gli identificatori e la provenienza dei passaggi. Microsoft Learn [16], sezioni sul RAG classico e sulla ricerca ibrida, documenta il ruolo di Azure AI Search. Azure OpenAI è l’esempio per embedding e generazione. La distinzione fra presenza di un riferimento e supporto all’affermazione conserva il rimando [4].

**Revisione.** Workflow 2.0 in modalità `revised_existing` per il capitolo e `writing_and_revision` per il nuovo §1.2.1. Lettura per paragrafi e per sezione con `academic-writing-skills` e `scientific-writing`, poi verifica scientifica con `paper-review` e confronto mirato con `revisione-prosa-tecnica`. Schemi originali composti localmente. Verificati i rimandi nell’indice e la continuità con i capitoli 3 e 4. I rimandi nelle note storiche si riferiscono alle versioni indicate nelle stesse note.

**Controlli.** Confronto dei passaggi aggiunti fra Markdown e Word e controllo strutturale degli elementi preesistenti. Rendering Microsoft Word e ispezione delle 13 pagine, con maggiore ingrandimento per le aree modificate. Hash del candidato in `../stato-redazione.json`. [Diff dei Markdown](C:/Users/Salvatore%20Di%20Genua/.codex/visualizations/2026/11/19/01a1f5ce-a142-7ea3-ad55-082125c0ddd0/qa-tesi-architetture/diff-architetture-tesi.patch). I controlli precedenti di `li-human`, `humanizer` e `remove-ai-marks` si riferiscono agli hash registrati all’epoca. I controlli di marcatura e l’audit globale S15 restano fuori dal perimetro di questa revisione.

## Allineamento della numerazione del 19 novembre 2026

La sezione sull’architettura logica del RAG è ora il §1.3, allo stesso livello delle altre sezioni. Le sezioni successive occupano i §§1.4–1.10. Il rimando interno agli embedding ora indica il §1.7. L’indice è allineato in Markdown e in Word. Controllati il diff, la struttura dei DOCX e l’impaginazione in Microsoft Word. I numeri nelle note storiche identificano le sezioni delle versioni cui si riferiscono.

## Applicazione delle correzioni approvate del 19 novembre 2026

Condensato il raccordo del §1.2, esplicitati embedding della domanda e trasferimento dei passaggi nella Figura 1.1 e nel §1.3, allineato il rimando al capitolo sperimentale nel §1.10. Verificati il diff, la corrispondenza con Word, gli elementi preesistenti e l’impaginazione del nuovo candidato. Gli hash sono nel registro di redazione. La verifica riguarda le correzioni approvate in questa tornata.

## Applicazione delle proposte stilistiche approvate

Applicate le quattro modifiche ai §§1.3, 1.8, 1.9 e 1.10. Verificati i passaggi in Markdown e Word e confrontata l’impaginazione del DOCX in Microsoft Word. Il controllo locale li-human sul campione finale riporta FLAGGED e un punteggio di 34,5 in entrambi i formati. Il registro riporta gli hash dei file consegnati. I punteggi sono euristiche locali sulla prosa campionata.
