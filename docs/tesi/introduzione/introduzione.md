# Introduzione

Consultare una raccolta di documenti richiede spesso di individuare e mettere in relazione informazioni distribuite tra file diversi. Chi cerca, per esempio, le condizioni di applicazione di una procedura può trovare la regola generale in un manuale e le relative eccezioni in un allegato. La ricerca per parole chiave permette di localizzare i passaggi che contengono determinati termini, ma può trascurare informazioni espresse con formulazioni differenti. Anche quando i documenti pertinenti vengono individuati, rimane il problema di ricostruire i collegamenti tra le informazioni e stabilire quali passaggi siano necessari per rispondere alla domanda.

I Large Language Model (LLM) permettono di formulare richieste in linguaggio naturale e generare risposte discorsive. La conoscenza acquisita durante l'addestramento, tuttavia, non comprende necessariamente i documenti che un utente intende consultare. Una risposta plausibile può quindi essere priva di riscontro nella raccolta interrogata. Lewis et al. [1] hanno formalizzato un'architettura di Retrieval-Augmented Generation (RAG) che combina un modello generativo con il recupero da una memoria documentale esterna. Nelle pipeline applicative, i passaggi recuperati vengono forniti al generatore come contesto per costruire la risposta.

Nelle implementazioni basate sulla ricerca vettoriale, i documenti vengono suddivisi in segmenti di testo rappresentati attraverso embedding e recuperati in funzione della similarità con la domanda. Una richiesta che coinvolge più documenti può però dipendere da un passaggio intermedio poco simile alla sua formulazione. Per ricostruire una condizione di applicabilità, per esempio, può servire prima identificare la categoria di una procedura e poi cercare la regola prevista per quella categoria. La qualità della risposta dipende dalla disponibilità di tutti i passaggi necessari e dal modo in cui il modello ne interpreta il contenuto.

Un Knowledge Graph (KG) rappresenta informazioni attraverso entità e relazioni. Il Resource Description Framework (RDF) permette di esprimerle mediante triple di soggetto, predicato e oggetto [2]; il Web Ontology Language (OWL) consente di definire classi, proprietà e assiomi [3]. Nel sistema documentale studiato in questa tesi, gli archi del grafo guidano la ricerca verso i passaggi che documentano le relazioni. Il collegamento alle fonti permette di controllare se l'estrazione abbia conservato il significato del testo, comprese le condizioni e le eccezioni.

Il termine GraphRAG comprende architetture differenti. Nel recupero locale, la ricerca parte dalle entità della domanda e ne attraversa le relazioni. Altri metodi preparano sintesi di comunità di entità per rispondere a domande sull'intero corpus, come nell'approccio di Edge et al. [4]. Il prototipo qui sviluppato implementa il recupero locale e la sua combinazione con quello vettoriale. Le architetture basate su comunità sono esaminate nel quadro teorico del secondo capitolo.

## Obiettivi e perimetro del lavoro

La tesi riguarda la progettazione e l'implementazione di Agentic RAG Platform, un'applicazione web per la consultazione conversazionale di documenti PDF. Il lavoro affronta il problema di recuperare evidenze distribuite tra più fonti e di conservarne i riferimenti fino alla risposta mostrata all'utente. La piattaforma permette di confrontare il recupero vettoriale, quello a grafo e la loro combinazione sulla stessa raccolta documentale.

L'applicazione ha un frontend Angular e un backend Python basato su FastAPI. PostgreSQL, con estensione pgvector, conserva i documenti e i dati della ricerca. L'ingestione costruisce segmenti organizzati gerarchicamente e ne registra la provenienza nelle pagine del PDF. Alla ricerca vettoriale si affianca l'estrazione di entità e relazioni, rappresentate in RDF e collegate ai passaggi sorgente. Per ciascuna raccolta è possibile proporre e revisionare un'ontologia di dominio prima di approvarla e ricostruire il grafo con la versione attiva. Questa scelta consente di studiare come il vocabolario usato per l'estrazione incida sulle evidenze recuperabili.

La gestione del turno comprende la valutazione dei passaggi trovati e la verifica del supporto documentale della bozza, qui indicato come grounding. Il sistema può cercare ulteriori evidenze prima di verificare la risposta, correggere una bozza contestata o comunicare che le informazioni sono insufficienti. I percorsi implementati con LangGraph e LangChain organizzano queste decisioni entro budget di esecuzione e timeout. Le citazioni rimandano alle pagine del PDF; lo stato di verifica segnala l'esito del controllo interno. La correttezza della risposta richiede una valutazione ulteriore rispetto al giudizio del verificatore.

Il contributo del lavoro comprende il prototipo e la predisposizione di un protocollo di confronto con un dataset annotato. Il corpus reale riguarda il regolamento europeo sull'intelligenza artificiale, o AI Act, e comprende testi normativi, orientamenti e capitoli del codice di buone pratiche per i modelli di IA per finalità generali. Questi documenti permettono di formulare domande su rimandi e informazioni distribuite tra fonti diverse. La valutazione riguarda il recupero e l'attribuzione delle informazioni nel corpus selezionato.

## Domande di ricerca

La prima domanda riguarda la completezza delle evidenze: affiancare il recupero a grafo a quello vettoriale permette di trovare più spesso tutti i passaggi necessari per rispondere? Il confronto considera soprattutto i quesiti che richiedono di comporre informazioni, mentre le domande fattuali permettono di osservare il comportamento sulle richieste risolvibili con un singolo passaggio.

La seconda domanda riguarda il vocabolario del grafo: a parità di modalità di recupero, un'ontologia di dominio permette di recuperare evidenze che rimangono escluse quando si usa lo schema generico? La risposta richiede di esaminare anche le relazioni estratte e le identità delle entità. Una distinzione prevista nello schema può incidere sul recupero soltanto se trova una rappresentazione adeguata nelle istanze.

La terza domanda riguarda il sistema completo: in quali condizioni le evidenze recuperate conducono a risposte corrette, complete e sostenute dalle citazioni, e come si comporta il sistema quando le fonti sono insufficienti? La valutazione delle risposte deve considerare l'astensione e gli eventuali errori del controllo interno. Le misure di latenza e consumo di token permettono di esaminare il costo dei tentativi aggiuntivi e della verifica.

## Metodo di valutazione

Il protocollo distingue il recupero diretto dalla prova conversazionale. Il confronto principale prevede cinque configurazioni: Vector come riferimento comune, Graph generico, Hybrid generico, Graph di dominio e Hybrid di dominio. A ciascuna vengono sottoposti gli stessi quesiti, mantenendo comparabili corpus e pipeline documentale. In modalità Hybrid, la Reciprocal Rank Fusion combina gli ordinamenti dei due canali quando entrambi restituiscono candidati. Le prove registrano anche i casi di fallback, nei quali la modalità effettiva differisce da quella richiesta.

Il corpus AI Act comprende otto PDF, per un totale di 430 pagine, in italiano e in inglese. Il dataset contiene 36 quesiti in italiano, suddivisi in sei casi per lo sviluppo, sei per la taratura e 24 per il test. Le categorie distinguono domande fattuali, multi-documento, multi-hop e relazionali; comprendono inoltre condizioni ed eccezioni e richieste per le quali le fonti non offrono evidenze sufficienti. Ogni quesito rispondibile ha riferimenti al documento, alla pagina e a un'ancora testuale. Un corpus sintetico più piccolo serve al collaudo preliminare della procedura.

Per il recupero si misurano Precision@10, Recall@10 e la quota di quesiti per i quali vengono trovate tutte le evidenze annotate. Per le risposte, una rubrica distingue correttezza, copertura e supporto delle affermazioni; nei casi senza evidenza si valuta se il sistema riconosce la lacuna. Si rilevano anche i tempi di indicizzazione e i dati di consumo disponibili per stimare i costi. Il confronto è appaiato per quesito e conserva errori di esecuzione e timeout. L'esame dei casi discordanti segue il percorso dalla pagina sorgente al passaggio recuperato e alla citazione nella risposta.

Il corpus e il dataset annotato sono stati predisposti; il confronto tra le cinque configurazioni resta da eseguire. Il quarto capitolo documenta una prova locale di attraversamento su istanze costruite a mano, con entità iniziale fornita al retriever. La valutazione prevista nel quinto capitolo estende il controllo all'estrazione automatica e al collegamento della domanda alle entità. Le annotazioni richiedono ancora una revisione indipendente. Le conclusioni del sesto capitolo distinguono perciò i contributi realizzati dalle ipotesi che attendono misure comparative.

## Struttura della tesi

Il primo capitolo introduce il RAG e segue la costruzione di una pipeline documentale, dall'indicizzazione alla preparazione del contesto. Il secondo presenta la rappresentazione semantica della conoscenza e distingue il recupero locale a grafo dalle architetture basate su sintesi di comunità. Il terzo esamina le decisioni del ciclo agentico e il controllo del supporto documentale delle risposte.

Il quarto capitolo descrive l'implementazione di Agentic RAG Platform, compreso il ciclo di revisione delle ontologie e la gestione della provenienza. Il quinto definisce le domande di ricerca e il protocollo sperimentale, presenta il dataset e specifica le misure e l'analisi degli errori previste. Il sesto raccoglie i contributi del lavoro e discute i limiti e le verifiche ancora necessarie.

## Riferimenti bibliografici

[1] Lewis, P., et al. (2020). _Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks_. Advances in Neural Information Processing Systems, 33, 9459–9474. [arXiv:2005.11401](https://arxiv.org/abs/2005.11401).

[2] W3C (2014). _RDF 1.1 Primer_. W3C Working Group Note. [Documento](https://www.w3.org/TR/rdf11-primer/).

[3] W3C (2012). _OWL 2 Web Ontology Language Primer (Second Edition)_. W3C Recommendation. [Documento](https://www.w3.org/TR/owl2-primer/).

[4] Edge, D., et al. (2024, versione 2 del 2025). _From Local to Global: A Graph RAG Approach to Query-Focused Summarization_. [arXiv:2404.16130v2](https://arxiv.org/abs/2404.16130v2).
