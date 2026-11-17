# Capitolo 1 - Retrieval-Augmented Generation: fondamenti, applicazioni e implementazione

La consultazione di una raccolta documentale comprende almeno due attività: individuare le informazioni utili e ricomporle in una risposta alla domanda posta. La prima richiede un meccanismo di ricerca; la seconda può comportare la sintesi di passaggi, il confronto fra fonti e il riconoscimento di condizioni che limitano la validità di un'affermazione. Nei sistemi conversazionali queste attività vengono presentate attraverso un'unica interfaccia mantenendo problemi e criteri di valutazione distinti.

Questo capitolo introduce la Retrieval-Augmented Generation (RAG) nella quale un modello generativo riceve informazioni recuperate da una base esterna. Dopo averne chiarito i principi e gli ambiti di applicazione, vengono esaminate le operazioni necessarie per realizzare una pipeline documentale: estrazione, suddivisione del testo, rappresentazione vettoriale, ricerca, riordinamento dei risultati e costruzione del contesto. La discussione si concentra sul recupero vettoriale come punto di partenza per comprendere le successive estensioni a grafo e agentiche.

## 1.1 Large Language Model, conoscenza parametrica e limiti nella consultazione documentale

Un Large Language Model (LLM) è un modello linguistico di grandi dimensioni addestrato su raccolte di dati testuali per apprendere regolarità utili alla modellazione e alla generazione del linguaggio. Il Transformer, introdotto da Vaswani et al., ha proposto un'architettura basata su meccanismi di attenzione per elaborare le relazioni fra gli elementi di una sequenza [1]. Il suo contributo architetturale costituisce un riferimento per comprendere i modelli successivi; le capacità di un sistema concreto dipendono però anche dai dati, dall'obiettivo di addestramento e dalle ulteriori procedure di adattamento.

Nel caso di un modello autoregressivo, la generazione procede un token alla volta. Un token è un'unità della rappresentazione elaborata dal modello e può corrispondere a una parola, a una sua parte o a un simbolo. Indicando con \(x\) il contesto iniziale e con \(y_1,\ldots,y_T\) i token prodotti, la probabilità della sequenza si scompone come:

\[
p*\theta(y_1,\ldots,y_T\mid x)
=\prod*{t=1}^{T}p*\theta(y_t\mid x,y_1,\ldots,y*{t-1}),
\]

dove \(\theta\) rappresenta i parametri del modello. Questa formulazione descrive la generazione condizionata su un contesto; non costituisce, da sola, una verifica della verità delle frasi generate. Brown et al. hanno mostrato che un modello autoregressivo può svolgere diversi compiti attraverso istruzioni ed esempi forniti nel contesto, senza aggiornamenti dei parametri durante l'esecuzione di ciascun compito [2].

Le informazioni apprese attraverso l'addestramento vengono spesso indicate come conoscenza parametrica. Si tratta di una conoscenza distribuita nei pesi del modello, che non offre necessariamente un collegamento esplicito fra ogni affermazione generata e un documento identificabile. L'accesso a questa conoscenza differisce quindi dalla consultazione di un archivio nel quale ogni record conserva una fonte e una versione.

Per un'applicazione documentale occorre inoltre distinguere ciò che un modello può aver appreso da ciò che l'utente vuole interrogare. Un manuale interno, una procedura aggiornata o un documento caricato dopo l'addestramento non diventano automaticamente disponibili al modello. Anche una risposta plausibile rispetto alla conoscenza generale può risultare inadeguata quando la richiesta riguarda esclusivamente una determinata raccolta. Il requisito applicativo consiste allora nel collegare la generazione a informazioni accessibili al momento dell'interrogazione, mantenendo la possibilità di risalire alle fonti effettivamente utilizzate.

## 1.2 Il paradigma RAG: recupero delle evidenze e generazione condizionata

La Retrieval-Augmented Generation combina un meccanismo di recupero delle informazioni con un modello generativo. Lewis et al. hanno formalizzato un'architettura nella quale una memoria parametrica, costituita dal generatore, interagisce con una memoria non parametrica, rappresentata da un indice documentale esterno [3]. Nel loro lavoro il retriever e il generatore sono inseriti in un modello probabilistico addestrato congiuntamente. Le applicazioni indicate oggi come sistemi RAG comprendono anche pipeline modulari che usano modelli già addestrati e inseriscono nel prompt i passaggi recuperati, senza riprodurre quel processo di addestramento.

Per descrivere una pipeline applicativa, si consideri una raccolta di documenti \(\mathcal{D}\), suddivisa in segmenti testuali \(\mathcal{Z}=\{z_1,\ldots,z_N\}\). Ricevuta una domanda \(q\), il componente di recupero seleziona un insieme ordinato di candidati. Questi vengono eventualmente filtrati, riordinati ed espansi, formando il contesto \(\mathcal{C}(q)\) fornito al generatore. Il funzionamento può essere rappresentato schematicamente come:

\[
\mathcal{D}\longrightarrow\mathcal{Z},
\qquad
q\longrightarrow R(q,\mathcal{Z})\longrightarrow\mathcal{C}(q),
\qquad
\hat{a}=G\_\theta\bigl(q,\mathcal{C}(q)\bigr).
\]

In questa notazione \(R\) è la procedura di recupero, \(G\_\theta\) il generatore e \(\hat{a}\) la risposta prodotta. È uno schema funzionale della pipeline, non la formulazione probabilistica completa del modello originale di Lewis et al.

Sul piano implementativo conviene separare la preparazione della raccolta dall'elaborazione della domanda. Durante l'indicizzazione il sistema estrae i contenuti, li organizza in unità recuperabili e costruisce gli indici. Durante l'interrogazione seleziona il materiale pertinente e prepara l'input per il modello. La separazione consente di evitare che ogni domanda richieda una nuova elaborazione integrale dei documenti, pur lasciando da gestire gli aggiornamenti della raccolta.

```mermaid
flowchart LR
    subgraph I[Indicizzazione]
        D[Documenti] --> E[Estrazione e normalizzazione]
        E --> S[Segmenti e metadati]
        S --> V[Embedding e indice vettoriale]
    end
    subgraph Q[Interrogazione]
        U[Domanda] --> R[Recupero dei candidati]
        R --> C[Selezione e costruzione del contesto]
        C --> G[Generazione della risposta]
        G --> A[Risposta e riferimenti alle fonti]
    end
    V --> R
    U --> G
```

_Figura 1.1 - Schema concettuale originale di una pipeline RAG vettoriale. Il recupero comprende la rappresentazione della domanda nello spazio di ricerca. Il collegamento fra risposta e fonti deve essere implementato e controllato: non discende automaticamente dalla presenza dell'indice._

Si consideri, come esempio illustrativo, una raccolta di procedure tecniche. Alla domanda sulle condizioni necessarie per eseguire un intervento, il sistema dovrebbe selezionare sia il passaggio che descrive l'operazione sia quelli che ne specificano i prerequisiti. La generazione deve integrare tali informazioni conservandone le condizioni. Se viene recuperata soltanto la descrizione dell'intervento, una risposta scorrevole può comunque omettere un requisito necessario. La distinzione fra materiale recuperato e materiale sufficiente a rispondere attraversa l'intera progettazione del sistema.

## 1.3 Applicazioni: question answering documentale, assistenti aziendali e corpus specialistici

Una prima applicazione del RAG è il question answering documentale: l'utente formula una domanda e riceve una risposta costruita su uno o più passaggi della raccolta. Rispetto alla semplice restituzione di documenti, l'interfaccia conversazionale richiede al sistema di selezionare le informazioni pertinenti e presentarle nel formato richiesto. Nei compiti che prevedono citazioni è necessario valutare anche se i riferimenti sostengano le affermazioni e se coprano il contenuto della risposta; il lavoro di Gao et al. su ALCE considera esplicitamente queste dimensioni [4].

Un assistente aziendale può essere progettato per interrogare procedure, documentazione di prodotto o istruzioni operative. In tale scenario, la raccolta non è soltanto un insieme di testi: comprende confini di accesso, versioni e responsabilità di aggiornamento. Un documento recuperato perché linguisticamente pertinente può essere inutilizzabile se appartiene a un ambito non autorizzato o a una versione superata. La selezione deve quindi applicare i vincoli documentali prima di costruire il contesto del modello.

Nei manuali tecnici, il contenuto utile può trovarsi in elementi strutturalmente diversi: una definizione in un paragrafo, una condizione in una tabella e un'eccezione in una nota. L'applicazione deve preservare queste relazioni durante l'estrazione e la suddivisione. Anche la risposta richiede una forma adeguata al compito: un elenco di prerequisiti non è equivalente a una spiegazione generale dello stesso argomento.

Un corpus specialistico, come quello relativo al regolamento europeo sull'intelligenza artificiale comunemente chiamato AI Act, permette di formulare domande che coinvolgono definizioni, ruoli, condizioni e collegamenti fra fonti. Nel presente lavoro la raccolta comprende testi normativi, orientamenti e capitoli del codice di buone pratiche sui modelli di IA per finalità generali; la sua composizione sarà descritta nel capitolo sperimentale. Il dominio viene qui richiamato come caso di consultazione documentale. Una domanda che chiede di confrontare il contenuto di due documenti richiede di identificarli e mantenere distinti i rispettivi riferimenti, senza trattare qualsiasi testo della raccolta come equivalente per natura, data o funzione.

Da questi esempi emergono requisiti diversi, che non possono essere riassunti nella sola fluidità della risposta. Il sistema deve consentire di identificare la raccolta interrogata, distinguere le fonti, ricostruire il passaggio citato e segnalare quando la documentazione non copre la richiesta. Questi requisiti definiscono il comportamento atteso dell'applicazione e devono trovare riscontro tanto nella pipeline quanto nella valutazione sperimentale.

## 1.4 RAG, ricerca tradizionale, fine-tuning e contesto lungo: obiettivi e differenze

Il RAG riunisce funzioni che possono essere realizzate anche separatamente. Un sistema di ricerca restituisce documenti o passaggi ordinati secondo una misura di pertinenza; un modello generativo produce testo; l'adattamento mediante fine-tuning modifica i parametri di un modello sulla base di dati e obiettivi aggiuntivi. La scelta dipende da quale funzione debba essere migliorata e da quali informazioni debbano rimanere esplicitamente consultabili.

La ricerca lessicale usa la corrispondenza fra termini della domanda e dei documenti. Metodi come BM25 costituiscono un riferimento nel recupero documentale, mentre il retrieval denso rappresenta domande e passaggi attraverso vettori appresi [5]. La ricerca vettoriale è quindi una scelta del componente di recupero, non una condizione necessaria per definire un RAG. Un sistema può impiegare ricerca lessicale, vettoriale o una loro combinazione e fornire comunque i risultati a un generatore.

Il fine-tuning interviene sui parametri del modello. Nel disegno di un'applicazione può essere considerato, per esempio, per adattare il comportamento a un compito o a un formato di risposta. Il RAG fornisce invece un percorso esplicito per selezionare contenuti esterni durante l'interrogazione. I due interventi possono coesistere: un generatore adattato può ricevere materiale recuperato. Tuttavia, aggiornare un documento nell'archivio e aggiornare i parametri mediante addestramento restano operazioni distinte, con procedure di verifica differenti.

Un'altra possibilità consiste nel fornire direttamente al modello documenti estesi, sfruttandone la finestra di contesto, ossia lo spazio disponibile per elaborare i token dell'interazione. Istruzioni, domanda e documenti occupano questo spazio secondo i limiti di input e output del modello. In questo caso si può evitare un passaggio di selezione, se tutto il materiale necessario rientra nell'input consentito. Il confronto di Li et al. mostra che, nelle configurazioni studiate, gli approcci a contesto lungo possono ottenere risultati medi migliori quando dispongono di risorse sufficienti, mentre il RAG presenta vantaggi di costo [6]. Questo risultato non stabilisce una superiorità valida per qualunque raccolta o modello.

Anche quando un testo rientra nella finestra disponibile, resta da verificare come venga utilizzato. Liu et al. hanno osservato, nei modelli e nei compiti esaminati, variazioni delle prestazioni al cambiare della posizione delle informazioni rilevanti, con difficoltà nel recuperare informazioni collocate nel mezzo di contesti lunghi [7]. La capacità nominale della finestra e l'uso efficace del contenuto sono quindi proprietà da valutare separatamente.

| Approccio           | Operazione centrale                               | Aspetto da verificare nel compito documentale                       |
| ------------------- | ------------------------------------------------- | ------------------------------------------------------------------- |
| Ricerca documentale | Ordinare documenti o passaggi                     | Se l'utente trova le evidenze necessarie                            |
| Fine-tuning         | Aggiornare i parametri del modello                | Se l'adattamento migliora il comportamento previsto                 |
| RAG                 | Selezionare fonti e usarle durante la generazione | Se il recupero è sufficiente e la risposta è supportata             |
| Contesto lungo      | Fornire direttamente materiale esteso             | Se il modello usa correttamente le informazioni e con quali risorse |

_Tabella 1.1 - Confronto funzionale degli approcci. Le righe descrivono operazioni e criteri di verifica, non alternative mutuamente esclusive né una graduatoria delle prestazioni._

Per scegliere fra queste soluzioni occorre definire il bisogno informativo. Se l'obiettivo è localizzare una pagina, un motore di ricerca può già soddisfare il compito. Se si richiede una risposta integrata e citata, occorre valutare il processo di sintesi. Se il problema riguarda un comportamento sistematico del modello, l'adattamento dei parametri può costituire un intervento diverso dalla modifica dell'indice. Una sperimentazione interpretabile deve isolare questi obiettivi prima di confrontare le architetture.

## 1.5 La pipeline di indicizzazione: estrazione, normalizzazione, metadati e chunking

L'indicizzazione trasforma i documenti originali in una rappresentazione interrogabile. Per una raccolta di PDF, il primo problema è ricostruire il testo in un ordine compatibile con la lettura. Colonne, intestazioni, tabelle e note possono produrre una sequenza diversa da quella suggerita dalla pagina visualizzata. Un PDF acquisito come immagine richiede inoltre un passaggio di riconoscimento ottico dei caratteri, o OCR, quando non contiene uno strato testuale utilizzabile. Il formato PDF, da solo, non garantisce dunque la disponibilità di un testo adatto al recupero.

La normalizzazione deve migliorare la consistenza del testo senza eliminare informazioni necessarie. Ricomporre una parola separata a fine riga può rendere più efficace la ricerca; rimuovere indiscriminatamente numeri, segni o struttura può invece alterare formule, elenchi e riferimenti. La trasformazione richiede perciò una strategia coerente con il tipo di documenti, accompagnata da controlli su casi rappresentativi.

Un esempio chiarisce il rapporto fra normalizzazione e provenienza. Il testo usato per calcolare una rappresentazione vettoriale, o _embedding_, può contenere spazi ricomposti, mentre il passaggio da mostrare all'utente deve rimanere riconducibile alla pagina originale. Se le posizioni dei caratteri, dette _offset_, vengono calcolate sul testo normalizzato e poi applicate senza conversione al testo originario, possono identificare intervalli diversi. La rappresentazione destinata alla ricerca e quella usata per verificare una citazione devono quindi essere collegate esplicitamente. La sezione 1.6 descriverà come si costruiscono e si confrontano gli embedding.

Per ogni unità indicizzata è utile conservare metadati quali identificativo del documento, pagina, posizione del passaggio, raccolta e versione della fonte. Queste informazioni permettono di applicare filtri, presentare riferimenti e verificare quali contenuti siano stati usati. In una sperimentazione, identificatori e hash dei documenti servono inoltre a distinguere un cambiamento dell'algoritmo da un cambiamento del materiale interrogato.

Il testo viene poi suddiviso in unità recuperabili, chiamate _chunk_. Il chunking determina quali porzioni saranno rappresentate e selezionate insieme. Segmentare per lunghezza fissa è semplice da descrivere, ma può interrompere una frase o separare un titolo dal testo che ne precisa l'ambito. Segmentare per frasi, paragrafi o sezioni mantiene altri confini, senza eliminare il problema della dimensione. Chen et al. hanno studiato l'effetto della granularità del recupero, confrontando passaggi, frasi e proposizioni; il loro lavoro mostra che la scelta dell'unità può influire sia sul recupero sia sul question answering successivo [8].

La lunghezza dovrebbe essere espressa tenendo conto della tokenizzazione dei modelli impiegati. Un numero di caratteri non corrisponde a una quantità fissa di token fra lingue, contenuti e tokenizer diversi. Occorre anche distinguere il limite del modello di embedding da quello del generatore: il primo deve rappresentare il segmento, il secondo riceve il contesto assemblato per la domanda. Un segmento che supera il limite dell'encoder può essere troncato, rendendo la sua rappresentazione incoerente con il testo che l'applicazione mostra come recuperato.

L'eventuale sovrapposizione fra chunk, o _overlap_, conserva porzioni comuni ai segmenti adiacenti. Può evitare che un confine elimini il contesto locale, ma introduce duplicazioni nell'indice e nei risultati. Come scelta progettuale, va confrontata con alternative quali il rispetto dei confini strutturali e l'espansione del contesto dopo il recupero. Non esiste una dimensione del chunk o una sovrapposizione che il presente capitolo possa assumere come ottimale per ogni corpus.

L'aggiornamento della raccolta completa il ciclo di indicizzazione. Quando un documento cambia, il sistema deve stabilire quali segmenti e vettori siano ancora validi e quali debbano essere ricostruiti. La stessa attenzione riguarda le modifiche al modello di embedding o alla procedura di segmentazione. Un indice sperimentale è riproducibile soltanto se si conoscono le fonti e le trasformazioni che lo hanno prodotto.

## 1.6 Embedding, similarità semantica, vector store e ricerca approssimata

Un embedding rappresenta un contenuto attraverso un vettore numerico. Per il recupero testuale si cerca una rappresentazione nella quale la vicinanza fra vettori sia informativa rispetto alla pertinenza di domanda e passaggio. Sentence-BERT, proposto da Reimers e Gurevych, costituisce un riferimento per la produzione di rappresentazioni di frasi confrontabili mediante similarità coseno [9]. Questo risultato non implica che qualsiasi vettore prodotto da un modello linguistico sia adatto alla ricerca documentale.

Nell'architettura a due encoder, domanda e passaggi vengono rappresentati separatamente. Indicando con \(f_Q\) e \(f_Z\) le funzioni di codifica, si ottengono i vettori \(\mathbf{u}=f_Q(q)\) e \(\mathbf{v}\_j=f_Z(z_j)\). I due encoder possono condividere componenti o essere distinti, secondo il modello adottato. Dense Passage Retrieval usa encoder dedicati a domande e passaggi e confronta le rappresentazioni mediante prodotto scalare [5]. Il vantaggio operativo è poter calcolare in anticipo i vettori dei passaggi, lasciando all'interrogazione la codifica della domanda e la ricerca.

Una misura usata per confrontare vettori non nulli è la similarità coseno:

\[
\operatorname{sim}\_{\cos}(\mathbf{u},\mathbf{v}\_j)
=\frac{\mathbf{u}^{\mathsf T}\mathbf{v}\_j}
{\lVert\mathbf{u}\rVert_2\lVert\mathbf{v}\_j\rVert_2}.
\]

Il numeratore è il prodotto scalare e il denominatore è il prodotto delle norme euclidee. Per vettori normalizzati a norma unitaria, il coseno coincide con il prodotto scalare. La metrica effettiva deve essere compatibile con l'addestramento e le istruzioni d'uso del modello: scegliere la similarità coseno non rende automaticamente confrontabili rappresentazioni costruite con encoder incompatibili.

Lo spazio vettoriale serve a ordinare candidati, ma il punteggio ottenuto non è una probabilità di correttezza della risposta. Due passaggi possono essere simili perché trattano lo stesso argomento pur sostenendo affermazioni diverse. Per esempio, una descrizione delle condizioni di utilizzo di un prodotto e una descrizione dei casi in cui non può essere usato possono condividere gran parte del lessico e del tema. La selezione deve mantenere visibili negazioni e condizioni, che il generatore dovrà poi interpretare.

Il _vector store_ conserva vettori, identificatori e metadati e fornisce operazioni di ricerca. Per una raccolta piccola è possibile confrontare la domanda con tutti i vettori; al crescere del numero di segmenti, si può introdurre un indice per la ricerca approssimata dei vicini più prossimi, o Approximate Nearest Neighbor (ANN). L'approssimazione riguarda la selezione dei vicini nello spazio vettoriale e aggiunge un compromesso fra risorse impiegate e vicini effettivamente ritrovati.

HNSW, Hierarchical Navigable Small World, organizza i vettori attraverso una gerarchia di grafi di prossimità. La ricerca attraversa livelli diversi della struttura per raggiungere candidati vicini al vettore della domanda [10]. Il grafo di HNSW descrive la prossimità fra vettori: non rappresenta, di per sé, entità e relazioni del dominio. Un sistema che usa HNSW per accelerare la ricerca vettoriale non diventa per questo un sistema GraphRAG.

Nella progettazione di un indice occorre distinguere due verifiche. La prima riguarda la fedeltà della ricerca approssimata rispetto ai vicini che una ricerca esaustiva restituirebbe con la stessa metrica. La seconda riguarda la presenza delle evidenze necessarie fra i passaggi recuperati. Un indice può riprodurre bene l'ordinamento vettoriale anche quando l'encoder non assegna una posizione favorevole al passaggio che risponde alla domanda.

## 1.7 Recupero top-k, soglie, reranking e costruzione del contesto

Il recupero top-k mira a selezionare i \(k\) candidati con punteggio maggiore nell'insieme ammesso dalla ricerca. Con una ricerca approssimata, i risultati possono differire da quelli della ricerca esaustiva. Il parametro \(k\) esprime una quantità di risultati da considerare, non il numero di evidenze necessario a rispondere. Se nessun segmento contiene la risposta, un ordinamento può comunque restituire dei candidati. Se la risposta richiede più fonti, un valore troppo piccolo può escludere un passaggio necessario anche quando l'indice lo contiene.

Una soglia sul punteggio permette di scartare candidati poco vicini secondo la misura adottata. La soglia va scelta sul compito e sul modello: lo stesso valore numerico non conserva necessariamente il proprio significato dopo un cambio di encoder, metrica o corpus. Nel protocollo sperimentale, k e soglie sono pertanto parametri da registrare e selezionare senza usare le domande riservate alla valutazione finale.

Il riordinamento, o _reranking_, introduce un secondo stadio. Una ricerca iniziale individua un insieme di candidati; un modello successivo valuta più attentamente ciascuna coppia domanda-passaggio. Nel reranking con BERT descritto da Nogueira e Cho, domanda e passaggio sono elaborati congiuntamente per stimarne la rilevanza [11]. Questa architettura, comunemente indicata come cross-encoder, si distingue dalla codifica separata usata nel primo recupero. La valutazione congiunta richiede lavoro aggiuntivo per ogni coppia, motivo per cui viene applicata a un insieme già selezionato.

Si possono distinguere il numero \(k_c\) di candidati iniziali e il numero \(k_f\) di risultati conservati dopo il riordinamento, con \(k_f\leq k_c\). Il reranker cambia l'ordine o la selezione all'interno di quell'insieme: non può recuperare un passaggio che il primo stadio non gli ha fornito. Anche il suo punteggio può avere scala e significato diversi da quelli dell'indice vettoriale e non deve essere trattato automaticamente come una probabilità calibrata.

La costruzione del contesto comprende altre decisioni oltre all'ordinamento. Passaggi sovrapposti possono ripetere la stessa informazione; risultati appartenenti a documenti diversi possono usare la stessa terminologia in ambiti differenti. Conviene quindi mantenere i riferimenti documentali, eliminare le duplicazioni prive di utilità e stabilire un criterio per conservare informazioni complementari. Ogni trasformazione deve preservare il collegamento fra il testo fornito al generatore e la relativa fonte.

Il contesto disponibile è limitato. Se \(B\) indica il budget complessivo di token assegnato a input e output e \(\ell(\cdot)\) la lunghezza misurata con il tokenizer del generatore, una condizione di costruzione è:

\[
\ell(I)+\ell(H)+\ell(q)+\ell\bigl(\mathcal{C}(q)\bigr)+B\_{\mathrm{out}}
\leq B,
\]

dove \(I\) rappresenta le istruzioni, \(H\) la cronologia eventualmente inclusa e \(B\_{\mathrm{out}}\) lo spazio riservato alla risposta. La formula esprime un vincolo di progetto; i limiti effettivi di input e output dipendono dal modello e dall'interfaccia usata. Un'applicazione deve rispettarli anche quando il formato dei messaggi introduce ulteriore occupazione del contesto.

Il generatore deve poter distinguere domanda, istruzioni, fonti e riferimenti. Per esempio, una richiesta può prescrivere di usare soltanto i passaggi forniti e indicare gli aspetti non documentati. La presenza di tale istruzione definisce il comportamento desiderato, ma la sua osservanza resta da controllare. Aggiungere testo senza verificare il suo ruolo non equivale ad aumentare le evidenze utili: nei compiti analizzati da Liu et al., anche la posizione delle informazioni nel contesto influenza il risultato [7].

## 1.8 Chunking gerarchico e recupero del contesto padre

Una strategia per costruire il contesto consiste nel recuperare segmenti brevi ed espanderli attraverso la struttura del documento. La stessa porzione di testo può infatti avere una dimensione adatta alla ricerca e una dimensione diversa adatta alla lettura. Un segmento breve può essere specifico rispetto alla domanda, ma omettere il titolo, il soggetto o le condizioni espresse nel paragrafo precedente. Un segmento molto ampio può contenere queste informazioni insieme a materiale non necessario. Il chunking gerarchico consente di organizzare esplicitamente più livelli di contesto.

In una gerarchia padre-figli, un segmento padre contiene una porzione di documento e i segmenti figli ne rappresentano parti più piccole. Una pipeline può indicizzare i figli per individuare i passaggi più specifici e, dopo il recupero, risalire al padre per fornire un contesto più ampio al generatore. L'unità usata per cercare e quella effettivamente consegnata al modello vengono così separate.

Si consideri un esempio costruito a fini illustrativi. Una procedura contiene un'introduzione che definisce l'ambito, due paragrafi operativi e una nota che specifica un'esclusione. Il recupero di un paragrafo operativo può individuare l'argomento richiesto, ma non mostrare l'esclusione. Se il padre comprende l'intera sezione, l'espansione rende disponibile anche quella condizione. Il vantaggio deriva dal contenuto aggiunto, non dalla semplice presenza di una relazione gerarchica nell'indice.

La regola di espansione deve essere esplicita. Recuperare sempre il padre può occupare il contesto con sezioni molto estese; non espanderlo mai può lasciare informazioni necessarie fuori dall'input. Si può decidere, per esempio, di espandere quando più risultati appartengono allo stesso padre o quando l'unità recuperata dipende da informazioni circostanti. Sono strategie progettuali da confrontare, senza assumere che una sia migliore in ogni raccolta.

I confini del padre devono inoltre riflettere una porzione interpretabile del documento. Due passaggi su pagine consecutive non appartengono necessariamente alla stessa sezione, mentre una sezione può attraversare un cambio di pagina. La struttura testuale e la provenienza fisica rispondono a esigenze diverse: la prima serve a costruire il contesto, la seconda a ricondurre le informazioni alla fonte. La gerarchia dovrebbe mantenere entrambe.

Le gerarchie non si limitano al contenimento del testo originale. RAPTOR costruisce un albero attraverso operazioni ricorsive di rappresentazione vettoriale, raggruppamento e sintesi dei segmenti, rendendo recuperabili contenuti a livelli diversi di astrazione [12]. In una gerarchia basata su sintesi, il padre è un testo generato; in una gerarchia di contenimento, il padre è una porzione della fonte. I due meccanismi non devono essere confusi: nel primo caso occorre verificare anche la fedeltà delle sintesi intermedie.

La valutazione deve tenere conto dell'espansione. Una ricerca può restituire una foglia pertinente e fornire poi al generatore un padre che include l'evidenza completa. Per interpretare il risultato occorre registrare ciò che è stato selezionato dal retriever e ciò che è stato inserito nel contesto. Il solo conteggio dei chunk non descrive necessariamente né la quantità di testo né la copertura delle informazioni.

## 1.9 Limiti: evidenze incomplete, risposte prive di supporto e domande relazionali

Un errore nella risposta può originarsi in stadi diversi. Il documento può non appartenere alla raccolta; il testo utile può essere stato estratto in modo errato; il chunking può aver separato una condizione dalla regola; il recupero può aver escluso un passaggio; il modello può aver interpretato male informazioni presenti nel contesto. Attribuire tutti questi casi alla generazione rende difficile capire quale componente debba essere corretta.

Occorre distinguere la pertinenza di un passaggio dalla sufficienza dell'insieme recuperato. Una domanda può chiedere una definizione e le relative esclusioni, mentre i risultati contengono soltanto la definizione. I passaggi disponibili sono pertinenti, ma coprono solo una parte della richiesta. Il sistema può allora cercare ulteriori evidenze oppure limitare esplicitamente la risposta alla parte documentata.

Anche con evidenze sufficienti, il generatore può produrre affermazioni non sostenute dal contesto. La verifica delle citazioni deve quindi distinguere almeno la rintracciabilità del riferimento dalla relazione di supporto fra fonte e affermazione. ALCE tratta separatamente correttezza della risposta e qualità delle citazioni [4]. Nel disegno di una valutazione, trovare una pagina corrispondente non basta a stabilire che il testo citato giustifichi la proposizione generata.

La valutazione del RAG richiede misure su più componenti. Ragas propone una valutazione automatizzata che considera dimensioni del recupero e della generazione [13]. Per una tesi sperimentale, il protocollo deve specificare quali aspetti siano misurati attraverso annotazioni, quali tramite regole e quali mediante un modello valutatore. Il giudizio di un LLM è a sua volta un output da controllare, soprattutto quando viene usato per sostenere conclusioni sulla fedeltà delle risposte.

Le strategie correttive cercano di rendere il processo sensibile all'esito del recupero e alla qualità del testo generato. Self-RAG, per esempio, studia un modello che apprende a recuperare e criticare il proprio output mediante specifici token di riflessione [14]. Self-RAG interviene anche sull'addestramento e va distinto dalle pipeline che aggiungono soltanto un controllo finale. Architettura, addestramento e controlli effettivi devono essere descritti separatamente.

Resta inoltre il problema dei collegamenti necessari a rispondere che la similarità vettoriale non rappresenta esplicitamente. Una domanda può richiedere di individuare un soggetto, risalire alla categoria cui appartiene e ricavare un requisito associato a quella categoria. I passaggi intermedi potrebbero non essere i più vicini alla domanda iniziale. Questo è un limite della selezione basata soltanto sul ranking locale, non una dimostrazione che qualsiasi soluzione a grafo produca una risposta migliore.

Un'altra direzione riguarda l'organizzazione delle informazioni in strutture che rendano espliciti collegamenti fra entità. Il termine GraphRAG comprende approcci differenti; Edge et al. studiano, in particolare, un'architettura che costruisce un grafo di entità e sintesi di comunità per rispondere a domande globali sul corpus [15]. Il capitolo successivo distinguerà queste famiglie dal recupero locale attraverso entità e relazioni, chiarendo il ruolo di RDF, ontologie e provenienza documentale.

Per il lavoro sperimentale, il RAG vettoriale costituisce dunque un riferimento da descrivere attraverso componenti e parametri verificabili. Il confronto con recupero a grafo e orchestrazione agentica dovrà misurare quali errori cambiano, per quali domande e con quali costi. La presenza di una componente aggiuntiva, da sola, non stabilisce un miglioramento: sono le evidenze sperimentali a delimitare il beneficio e le condizioni in cui si manifesta.

## Riferimenti bibliografici del capitolo

I riferimenti seguenti identificano le opere consultate. Gli anni seguono la prima pubblicazione dei preprint; eventuali sedi editoriali e versioni definitive saranno uniformate nella bibliografia generale della tesi.

[1] Vaswani, A., Shazeer, N., Parmar, N., Uszkoreit, J., Jones, L., Gomez, A. N., Kaiser, Ł., e Polosukhin, I. (2017). _Attention Is All You Need_. [arXiv:1706.03762](https://arxiv.org/abs/1706.03762).

[2] Brown, T. B., et al. (2020). _Language Models are Few-Shot Learners_. [arXiv:2005.14165](https://arxiv.org/abs/2005.14165).

[3] Lewis, P., et al. (2020). _Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks_. [arXiv:2005.11401](https://arxiv.org/abs/2005.11401).

[4] Gao, T., Yen, H., Yu, J., e Chen, D. (2023). _Enabling Large Language Models to Generate Text with Citations_. [arXiv:2305.14627](https://arxiv.org/abs/2305.14627).

[5] Karpukhin, V., Oğuz, B., Min, S., Lewis, P., Wu, L., Edunov, S., Chen, D., e Yih, W. (2020). _Dense Passage Retrieval for Open-Domain Question Answering_. [arXiv:2004.04906](https://arxiv.org/abs/2004.04906).

[6] Li, Z., Li, C., Zhang, M., Mei, Q., e Bendersky, M. (2024). _Retrieval Augmented Generation or Long-Context LLMs? A Comprehensive Study and Hybrid Approach_. [arXiv:2407.16833](https://arxiv.org/abs/2407.16833).

[7] Liu, N. F., Lin, K., Hewitt, J., Paranjape, A., Bevilacqua, M., Petroni, F., e Liang, P. (2023). _Lost in the Middle: How Language Models Use Long Contexts_. [arXiv:2307.03172](https://arxiv.org/abs/2307.03172).

[8] Chen, T., Wang, H., Chen, S., Yu, W., Ma, K., Zhao, X., Zhang, H., e Yu, D. (2023). _Dense X Retrieval: What Retrieval Granularity Should We Use?_ [arXiv:2312.06648](https://arxiv.org/abs/2312.06648).

[9] Reimers, N., e Gurevych, I. (2019). _Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks_. [arXiv:1908.10084](https://arxiv.org/abs/1908.10084).

[10] Malkov, Y. A., e Yashunin, D. A. (2016). _Efficient and robust approximate nearest neighbor search using Hierarchical Navigable Small World graphs_. [arXiv:1603.09320](https://arxiv.org/abs/1603.09320).

[11] Nogueira, R., e Cho, K. (2019). _Passage Re-ranking with BERT_. [arXiv:1901.04085](https://arxiv.org/abs/1901.04085).

[12] Sarthi, P., Abdullah, S., Tuli, A., Khanna, S., Goldie, A., e Manning, C. D. (2024). _RAPTOR: Recursive Abstractive Processing for Tree-Organized Retrieval_. [arXiv:2401.18059](https://arxiv.org/abs/2401.18059).

[13] Es, S., James, J., Espinosa-Anke, L., e Schockaert, S. (2023). _Ragas: Automated Evaluation of Retrieval Augmented Generation_. [arXiv:2309.15217](https://arxiv.org/abs/2309.15217).

[14] Asai, A., Wu, Z., Wang, Y., Sil, A., e Hajishirzi, H. (2023). _Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection_. [arXiv:2310.11511](https://arxiv.org/abs/2310.11511).

[15] Edge, D., et al. (2024). _From Local to Global: A Graph RAG Approach to Query-Focused Summarization_. [arXiv:2404.16130](https://arxiv.org/abs/2404.16130).
