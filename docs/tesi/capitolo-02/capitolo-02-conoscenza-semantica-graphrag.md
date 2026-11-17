# Capitolo 2 - Rappresentazione semantica della conoscenza e GraphRAG

Nel recupero vettoriale descritto nel capitolo precedente, la selezione dei passaggi dipende dalla loro vicinanza alla domanda nello spazio degli embedding. Alcune richieste richiedono però di collegare informazioni distribuite: identificare un oggetto, riconoscerne la categoria e trovare una condizione associata a quella categoria. Per sostenere questo percorso, un sistema può affiancare ai testi una rappresentazione esplicita delle entità e delle relazioni.

La costruzione di tale rappresentazione pone problemi diversi dalla generazione della risposta. Occorre decidere che cosa identifica un'entità, quali relazioni sono ammesse, come interpretarle e come risalire alle fonti. Questo capitolo introduce RDF, RDFS e OWL per chiarire tali decisioni, quindi distingue inferenza, interrogazione e recupero a grafo. Il termine GraphRAG viene usato indicando il meccanismo concreto: attraversamento locale di entità e relazioni oppure consultazione di sintesi di comunità. La fusione con il recupero vettoriale conclude il percorso e prepara la discussione sull'orchestrazione agentica.

## 2.1 Dal testo alla conoscenza strutturata: entità, relazioni e identificazione

Una rappresentazione strutturata seleziona alcuni elementi del testo e assegna loro un ruolo. Si consideri la frase inventata: «La procedura Aurora appartiene alla categoria Procedure critiche, per la quale è prevista una revisione periodica». Si possono riconoscere una procedura, una categoria e un requisito, collegati da relazioni. L'esempio sarà usato nel capitolo a fini didattici: non riproduce una disposizione dell'AI Act e non deriva dai risultati del prototipo.

Il primo passaggio consiste nel distinguere la menzione dall'entità. Una menzione è un'espressione che compare in un testo; l'entità è ciò a cui l'espressione si riferisce. «Aurora», «procedura Aurora» e «questa procedura» possono indicare lo stesso oggetto, ma l'associazione va stabilita nel contesto. Due procedure di organizzazioni diverse potrebbero invece condividere il nome. Eliminare maiuscole e spazi superflui aiuta il confronto delle stringhe, ma non risolve da solo l'identità.

Per rendere l'esempio verificabile, si immagini una seconda fonte che usi lo stesso nome per una procedura amministrativa ordinaria. Un'unificazione basata solo su «Aurora» potrebbe trasferire il requisito della prima procedura alla seconda. L'errore non riguarda il calcolo della similarità: nasce prima, quando si costruiscono i nodi. È quindi utile conservare etichetta, descrizione, ambito e fonte della decisione di collegamento, oltre a un identificatore stabile.

La selezione delle relazioni richiede un'attenzione analoga. Nell'esempio, «appartiene a» collega una procedura a una categoria, mentre «richiede» collega la categoria a un requisito. Nessuna delle due espressioni autorizza automaticamente la relazione inversa con lo stesso significato. Inoltre, trasformare una frase condizionale in un arco incondizionato può eliminare proprio la circostanza necessaria a rispondere. La rappresentazione deve poter conservare qualificazioni, eccezioni e riferimenti al passaggio originale, oppure dichiarare che non li modella.

L'estrazione è dunque una trasformazione del documento, con scelte di granularità e possibili perdite. Il grafo risultante va trattato come una rappresentazione da controllare. Perché le sue relazioni siano interpretabili anche al di fuori del singolo estrattore, serve un modello condiviso per esprimerle.

## 2.2 RDF: triple, identificatori e serializzazione Turtle

Resource Description Framework (RDF) rappresenta le informazioni attraverso triple ordinate di soggetto, predicato e oggetto. In RDF 1.1 il soggetto è un IRI o un nodo anonimo; il predicato è un IRI; l'oggetto può essere un IRI, un nodo anonimo o un letterale. Un grafo RDF è un insieme di triple [1]. La notazione seguente riassume questa struttura:

\[
t=(s,p,o),\qquad G=\{t_1,\ldots,t_n\}.
\]

Nella formula, s, p e o sono i tre termini della tripla; G è il grafo e n il numero delle triple che lo compongono. L'ordine con cui esse vengono scritte nel file non determina un ordine di esecuzione.

Un Internationalized Resource Identifier (IRI) identifica una risorsa. L'etichetta leggibile non coincide necessariamente con l'identificatore: due risorse possono avere etichette uguali mantenendo IRI diversi. Un letterale rappresenta invece un valore, eventualmente dotato di tipo o indicazione linguistica. I nodi anonimi consentono di rappresentare risorse senza assegnare loro un IRI; quando è necessario citare e aggiornare un oggetto nel tempo, la scelta di un identificatore esplicito facilita la gestione applicativa [1].

Turtle è una sintassi testuale per serializzare grafi RDF. I prefissi abbreviano gli IRI, il punto termina un'istruzione e il punto e virgola permette di mantenere il soggetto cambiando predicato. L'abbreviazione `a` corrisponde a `rdf:type` [2]. Il seguente listato costituisce un grafo completo per l'esempio:

```turtle
@prefix ex: <https://example.org/tesi/> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

ex:aurora a ex:Procedura ;
    rdfs:label "Procedura Aurora"@it ;
    ex:appartieneA ex:categoriaCritica .

ex:categoriaCritica a ex:Categoria ;
    ex:richiede ex:revisionePeriodica .

ex:revisionePeriodica a ex:Requisito ;
    rdfs:label "Revisione periodica"@it .
```

**Listato 2.1.** Esempio originale di dati RDF in Turtle. Gli IRI sotto `example.org` sono illustrativi; le classi e le proprietà sono scelte per spiegare il modello.

Il file esprime che Aurora è un'istanza di Procedura e che appartiene a una risorsa di tipo Categoria. Non stabilisce ancora una regola generale per trasferire ogni requisito della categoria alla procedura. Tale interpretazione richiede una decisione ulteriore sul significato delle relazioni. Separare ciò che il file afferma da ciò che si vorrebbe dedurre evita di attribuire alla sola sintassi capacità che dipendono dallo schema e dalle regole.

## 2.3 RDFS e OWL: classi, proprietà, gerarchie e semantica

RDF Schema (RDFS) fornisce un vocabolario per descrivere classi e proprietà. `rdf:type` associa una risorsa a una classe; `rdfs:subClassOf` afferma che le istanze di una classe appartengono anche a un'altra. Si distingue così «Aurora è una procedura critica» da «Procedura critica è una sottoclasse di Procedura» [3]. Usando A e B per le classi e x per un individuo, la conseguenza può essere espressa come:

\[
A\subseteq B,\qquad x\in A\quad\Longrightarrow\quad x\in B.
\]

La formula illustra il significato dell'inclusione fra classi, senza identificare una classe con una sua istanza. Nell'esempio precedente, `ex:categoriaCritica` è invece una risorsa della classe Categoria. Una categoria modellata come individuo e una classe di procedure sono scelte differenti: non si deve passare dall'una all'altra implicitamente durante l'estrazione o la ricerca.

RDFS consente anche di dichiarare dominio e codominio delle proprietà. Se il dominio di `ex:appartieneA` è Procedura, l'uso della proprietà permette di inferire l'appartenenza del soggetto a tale classe. Non è, da solo, un controllo che respinge un soggetto privo del tipo dichiarato [3]. Questa distinzione cambia il comportamento atteso: un errore di estrazione potrebbe produrre una classificazione aggiuntiva, anziché una segnalazione applicativa.

OWL 2, Web Ontology Language, aggiunge costrutti per esprimere assiomi quali disgiunzione fra classi, equivalenza, proprietà inverse e restrizioni. Permette quindi di precisare il significato del modello oltre la descrizione di una gerarchia [4]. La scelta di un costrutto va commisurata a ciò che si intende affermare. Dichiarare due classi equivalenti è più forte che osservare etichette simili; dichiarare inverse due proprietà implica una relazione logica, non una semplice somiglianza linguistica.

La lettura usuale di OWL segue l'assunzione di mondo aperto: ciò che non è noto non viene per questo considerato falso. Inoltre, nomi diversi non impongono automaticamente individui distinti [4, 5]. Per l'esempio didattico, l'assenza di una relazione verso un requisito non dimostra che Aurora ne sia esente. Analogamente, due IRI diversi non autorizzano a concludere che descrivano oggetti diversi in ogni interpretazione. Nella progettazione di un sistema documentale, occorre rendere esplicito quando si sta applicando una regola operativa su un archivio incompleto.

## 2.4 Knowledge Graph, interrogazioni SPARQL e provenienza documentale

Nel seguito, per Knowledge Graph (KG) si intende una rappresentazione di entità e relazioni accompagnata da uno schema interpretabile e da collegamenti alle evidenze. Questa definizione operativa chiarisce il ruolo richiesto al grafo nella tesi; non impone che ogni sistema chiamato Knowledge Graph utilizzi RDF o lo stesso linguaggio ontologico.

SPARQL permette di interrogare grafi RDF mediante schemi di triple contenenti variabili. Una query `SELECT` restituisce associazioni di valori alle variabili che soddisfano lo schema richiesto [6]. Sul grafo del listato 2.1, la domanda «quale requisito è associato alla categoria di Aurora?» può essere tradotta così:

```sparql
PREFIX ex: <https://example.org/tesi/>

SELECT DISTINCT ?requisito
WHERE {
    ex:aurora ex:appartieneA ?categoria .
    ?categoria ex:richiede ?requisito .
}
```

**Listato 2.2.** Query originale che collega due relazioni attraverso la stessa variabile `?categoria`. Sul solo grafo del listato 2.1 restituisce `ex:revisionePeriodica`.

La query dimostra un collegamento presente nei dati. Non dimostra che il requisito sia applicabile ad Aurora in qualsiasi circostanza: per quella conclusione servirebbe aver modellato e verificato la regola di applicabilità. La distinzione è utile anche quando la domanda viene tradotta in SPARQL da un LLM. Una query sintatticamente valida può esprimere una domanda diversa da quella dell'utente oppure tralasciare una condizione essenziale.

Per costruire una risposta documentata occorre poi passare dal risultato alla fonte. Un arco dovrebbe essere riconducibile al documento, alla sua versione e alla porzione di testo da cui è stato ricavato. Se più fonti sostengono la stessa relazione, l'identità della relazione e le singole attestazioni devono poter essere conservate separatamente. Altrimenti si perde la possibilità di distinguere conferma indipendente, duplicazione del documento e ripetizione dello stesso passaggio.

PROV-O offre un modello di provenienza basato su entità, attività e agenti, con relazioni che descrivono uso, generazione e derivazione [7]. Un'applicazione può usarlo per collegare un artefatto estratto al documento e all'attività che lo ha prodotto. La provenienza resta però una descrizione dell'origine: il fatto che una relazione sia stata estratta da una pagina non garantisce che quella pagina la sostenga. Alla rintracciabilità deve affiancarsi il controllo del contenuto, soprattutto per negazioni, condizioni e citazioni attribuite a terzi.

## 2.5 Ontologie generiche e di dominio; schema, istanze e versionamento

Un'ontologia definisce il vocabolario e gli assiomi con cui si descrivono le conoscenze. Nel caso qui considerato, lo schema contiene classi e proprietà ammesse; le istanze rappresentano gli oggetti e le relazioni ricavati dai documenti. I due livelli possono essere espressi entrambi in RDF, ma svolgono funzioni diverse. Aggiornare un documento può cambiare le istanze senza cambiare il significato di una proprietà; modificare quel significato può invece rendere inadeguate istanze già estratte.

Uno schema generico può prevedere categorie ampie, come Entità, Documento e Concetto, e relazioni quali «parte di» o «richiede». Il suo vantaggio progettuale è poter essere riutilizzato su raccolte differenti. Tuttavia, una relazione molto ampia può accorpare significati che il compito dovrebbe distinguere. Nel nostro esempio, «richiede» potrebbe indicare una prescrizione associata a una categoria, un prerequisito tecnico o una raccomandazione: trattarli allo stesso modo renderebbe ambigua la risposta.

Un'ontologia di dominio introduce distinzioni pertinenti alla raccolta. Per un corpus sull'AI Act si può valutare, per esempio, la necessità di rappresentare separatamente attori, sistemi, requisiti, definizioni e ambiti di applicazione. Questo elenco indica possibili esigenze di modellazione, non una classificazione normativa già validata. Le classi, i nomi e le condizioni effettive devono essere ricavati dalle fonti e controllati nel lavoro sperimentale. Lo schema non acquisisce autorità giuridica perché è stato generato da un modello.

La specializzazione introduce anche un costo di manutenzione. Una classe troppo specifica può essere difficile da riconoscere in formulazioni linguistiche diverse; proprietà sovrapposte possono produrre estrazioni incoerenti. Conviene perciò motivare ogni distinzione attraverso domande a cui il sistema deve rispondere e casi in cui lo schema generico sarebbe insufficiente. Si tratta di una scelta da valutare, non di un miglioramento garantito dal maggior numero di classi.

La riproducibilità richiede di registrare la versione dello schema insieme a quelle del corpus e della procedura di estrazione. Se una proprietà viene divisa in due relazioni più precise, occorre stabilire se migrare i fatti precedenti o riestrarli dai testi. Conservare uno snapshot del grafo consente di ricostruire quale rappresentazione fosse disponibile durante una prova; non rende automaticamente confrontabili prove eseguite con schemi differenti.

| Livello | Esempio originale | Verifica pertinente |
| --- | --- | --- |
| Documento | Frase sulla procedura Aurora | Presenza, versione e contesto del passaggio |
| Schema | Classi Procedura e Categoria; proprietà appartieneA | Significato e distinzioni richieste dal compito |
| Istanza | Aurora appartiene alla categoria critica | Identità delle risorse e supporto della fonte |
| Derivazione | Tipo aggiunto tramite una gerarchia | Premesse e regola effettivamente applicata |

**Tabella 2.1.** Livelli da mantenere distinti nella rappresentazione documentale. La tabella è una sintesi progettuale del capitolo, non una misura della qualità dell'ontologia.

## 2.6 Fatti asseriti, inferenza OWL-RL e limiti della validazione

Un fatto asserito è una relazione inserita esplicitamente nel grafo. Nel sistema documentale può provenire da un'estrazione, ma il termine «asserito» non ne certifica la verità. Un fatto inferito è invece ottenuto applicando regole alle conoscenze disponibili. Se Aurora appartiene alla classe ProceduraCritica e questa è sottoclasse di Procedura, il tipo Procedura è una conseguenza delle premesse secondo la regola illustrata nella sezione 2.3.

OWL 2 RL è un profilo progettato per consentire ragionamento basato su regole limitando l'espressività rispetto all'intero linguaggio. Le garanzie dipendono dalle restrizioni del profilo e dal regime effettivamente implementato; applicare alcune regole a un grafo arbitrario non equivale a disporre di ogni inferenza esprimibile in OWL [8]. Una schematizzazione della materializzazione è:

\[
G_{i+1}=G_i\cup\mathcal{R}(G_i).
\]

Qui G con indice i è il grafo al passo i e la funzione R indica le triple producibili con l'insieme di regole scelto. Si parte dal grafo iniziale G con indice zero e si applicano le regole fino a quando non vengono aggiunte nuove triple, se il procedimento raggiunge tale condizione. La formula è uno schema operativo, non una dimostrazione di completezza del motore adottato.

La derivazione conserva il legame con le premesse. Se un tipo iniziale è stato attribuito in modo errato, anche una conclusione logicamente corretta rispetto a quel tipo può essere inadeguata rispetto al documento. È utile pertanto distinguere il supporto documentale delle premesse dalla validità del passaggio inferenziale. Per una risposta, mostrare soltanto la tripla derivata può nascondere il punto in cui è entrato l'errore.

La validazione dei dati risponde a una domanda diversa: il grafo soddisfa le condizioni richieste dall'applicazione? SHACL esprime condizioni mediante un grafo di shape e produce risultati di validazione sul grafo dei dati. Fra i vincoli disponibili vi sono conteggi minimi o massimi e controlli sui valori [9]. Si potrebbe richiedere, per esempio, che ogni attestazione possieda almeno un riferimento alla fonte. Il superamento del vincolo dimostra la presenza strutturale del riferimento, non la correttezza del contenuto citato.

Ragionamento, validazione e verifica semantica della fonte vanno quindi documentati separatamente. SHACL è qui introdotto come termine di confronto concettuale: il capitolo non afferma che un validatore SHACL sia implementato nel prototipo. Questa separazione consente di valutare ciò che ciascun controllo può effettivamente stabilire.

## 2.7 GraphRAG basato su entity-relation retrieval e attraversamento multi-hop

Nel recupero locale a grafo, la domanda viene collegata a una o più entità iniziali, dette seed. Il sistema esplora le relazioni vicine e seleziona le evidenze associate. Il collegamento iniziale, o entity linking, può usare nomi, alias, descrizioni e segnali contestuali; deve distinguere una corrispondenza plausibile da un'identità accertata. Un errore nei seed può indirizzare l'intera ricerca verso un oggetto diverso da quello richiesto.

Per descrivere l'espansione, si consideri un insieme iniziale S e si definisca N(X) come l'insieme dei nodi adiacenti ai nodi di X secondo le direzioni e le proprietà ammesse. Un modello illustrativo dell'insieme raggiungibile è:

\[
V_0=S,\qquad V_{h+1}=V_h\cup N(V_h).
\]

L'indice h conta gli stadi di espansione. Un hop corrisponde all'attraversamento di un arco ammesso: la direzione può essere seguita, invertita o ignorata per la navigazione, purché la politica sia esplicita. Raggiungere un nodo non modifica il significato del predicato attraversato. La formula descrive l'espansione senza potatura; un sistema reale può limitare nodi, relazioni e budget, ottenendo soltanto una parte del vicinato.

![Grafo illustrativo con procedura, categoria, requisito e collegamenti alle fonti](assets/figura-02-01-grafo-evidenze.png)

**Figura 2.1.** Percorso illustrativo Aurora → categoria critica → revisione periodica. Le frecce continue rappresentano relazioni del dominio; quelle tratteggiate collegano le relazioni alle rispettive evidenze. Il percorso suggerisce quali passaggi consultare e non costituisce, da solo, una regola di applicabilità del requisito.

Nell'esempio, una ricerca a due hop può trovare il requisito attraverso la categoria. Per generare una risposta servono tuttavia le fonti di entrambe le relazioni, comprese le condizioni che il grafo potrebbe aver omesso. Il risultato utile del recupero può quindi essere un insieme di passaggi originali, arricchiti dai collegamenti che ne motivano la selezione. Un elenco di nomi e archi, privo di evidenze, offrirebbe al generatore meno possibilità di controllare l'affermazione finale.

L'attraversamento è distinto dall'inferenza logica. Trovare il cammino Aurora–categoria–requisito non autorizza a creare automaticamente l'arco Aurora–richiede–requisito. Il primo procedimento cerca informazioni connesse; il secondo richiederebbe una regola aggiuntiva e premesse adeguate. Anche il numero di hop va interpretato con questa cautela: un'espansione più profonda può aumentare la copertura ma anche introdurre nodi generici e consumare il budget disponibile.

Nel codice esaminato del prototipo, `search_evidence` supporta espansioni a uno o due hop, ordina fatti asseriti e ne risolve la provenienza. Questa osservazione delimita il collegamento applicativo del capitolo; non attesta la qualità delle risposte reali. Configurazioni, filtri e gestione dei casi senza evidenze saranno descritti nel capitolo sull'implementazione.

## 2.8 Architetture basate su comunità e sintesi globali: confronto con la letteratura

Una domanda circoscritta a un'entità e una richiesta sui temi prevalenti dell'intero corpus richiedono una diversa organizzazione del contesto. Edge et al. affrontano il secondo problema costruendo un grafo da entità e relazioni, individuando comunità gerarchiche con Leiden e preparando sintesi delle comunità. Alla domanda, le sintesi contribuiscono a risposte parziali poi aggregate in una risposta globale [10]. Si fa qui riferimento alla versione 2 del preprint, pubblicata nel febbraio 2025; il lavoro è apparso inizialmente nel 2024.

Il contributo discusso riguarda dunque una forma di sintesi guidata dalla domanda su raccolte estese. La valutazione dell'articolo considera domande globali e confronta diversi livelli di comunità con alternative di recupero e sintesi [10]. I suoi risultati non vengono trasferiti al corpus AI Act né assunti come previsione delle prestazioni del prototipo.

La differenza progettuale può essere chiarita sull'esempio ricorrente. Per sapere quale requisito compare accanto alla categoria di Aurora, è possibile cercare pochi collegamenti e risalire ai testi. Per descrivere come i requisiti siano distribuiti fra molte categorie, una rappresentazione aggregata potrebbe risultare utile. Questa utilità dipenderebbe però da quali informazioni vengono conservate nelle sintesi e dalla domanda posta. La presenza di una gerarchia di comunità non assicura che un'eccezione rara resti visibile.

Le sintesi sono inoltre artefatti derivati. Quando cambia una fonte, occorre identificare quali estrazioni e aggregazioni ne dipendano; una risposta basata su una sintesi non aggiornata potrebbe risultare incoerente con il corpus corrente. Per la tesi, questa considerazione motiva la distinzione fra passaggio originale, relazione estratta e sintesi generata. Non costituisce una misura del costo di aggiornamento, che richiederebbe esperimenti dedicati.

| Approccio | Organizzazione del recupero | Materiale da verificare |
| --- | --- | --- |
| Vettoriale | Ranking di segmenti tramite rappresentazioni numeriche | Pertinenza e sufficienza dei passaggi |
| Grafo locale | Seed, relazioni e vicinato entro un budget | Identità, percorso e fonti degli archi |
| Sintesi di comunità | Aggregazioni di gruppi di entità e risposte parziali | Fedeltà, copertura e aggiornamento delle sintesi |
| Ibrido vettore–grafo | Combinazione di candidati da percorsi differenti | Unità comuni, fusione e contributo di ciascun canale |

**Tabella 2.2.** Confronto funzionale degli approcci discussi. Le righe identificano scelte di recupero e non una graduatoria di prestazioni. La famiglia basata su comunità è un riferimento di letteratura, distinto dalle funzionalità del prototipo esaminate qui.

## 2.9 Hybrid GraphRAG e fusione dei ranking mediante RRF

Nel presente lavoro, Hybrid GraphRAG indica la combinazione del recupero vettoriale con il recupero locale a grafo. Il primo seleziona passaggi in base alla rappresentazione della domanda; il secondo può aggiungere evidenze raggiunte tramite relazioni. Per combinarli occorre riportare entrambi a unità confrontabili. Se il canale vettoriale restituisce chunk e quello a grafo restituisce fatti, questi ultimi devono essere collegati ai chunk di provenienza prima di fondere i risultati a livello di passaggio.

I punteggi dei due canali possono avere scale e significati differenti. Reciprocal Rank Fusion (RRF), proposta da Cormack, Clarke e Büttcher, combina gli ordinamenti usando le posizioni anziché richiedere punteggi originali direttamente confrontabili [11]. Per liste troncate, una forma applicativa è:

\[
\mathrm{RRF}(d)=\sum_{r\in\mathcal{L}(d)}\frac{1}{c+\mathrm{rank}_r(d)}.
\]

Qui d è il candidato identificato in modo univoco; L(d) è l'insieme delle liste in cui compare; rank con indice r è la posizione nella lista r, a partire da uno; c è una costante positiva che attenua il vantaggio delle prime posizioni. L'assenza da una lista non produce contributo. Questa convenzione rende esplicito il trattamento delle liste incomplete; prima del calcolo, le duplicazioni interne a ciascuna lista vanno risolte.

Il parametro c non è il numero di risultati top-k. Nell'esempio originale della tabella 2.3 si pone c uguale a 60 e si considerano due liste: A–B per il vettoriale e B–C per il grafo. I valori sono calcolati dalla formula e arrotondati a sei cifre decimali; non sono risultati sperimentali.

| Chunk | Posizione vettoriale | Posizione grafo | Punteggio RRF |
| --- | --- | --- | --- |
| A | 1 | Assente | 0,016393 |
| B | 2 | 1 | 0,032522 |
| C | Assente | 2 | 0,016129 |

**Tabella 2.3.** Esempio numerico di fusione. B riceve contributi da entrambi i canali e precede A e C; i punteggi non esprimono probabilità di correttezza.

La fusione premia in questo caso il consenso tra liste, ma non corregge una relazione estratta male né introduce evidenze assenti da tutti i candidati. Se entrambi i canali selezionano lo stesso passaggio errato, il consenso può consolidare l'errore. È quindi necessario distinguere il criterio di ordinamento dal controllo del supporto documentale.

Nel prototipo, la funzione `_fuse` deduplica i chunk per identificatore all'interno dei canali, applica contributi con denominatore 60 più la posizione e conserva i canali che hanno proposto ciascun risultato. Il codice distingue anche la modalità richiesta da quella effettiva quando uno dei percorsi non fornisce evidenze. Sono proprietà dell'implementazione letta, non un'attestazione dell'esito di nuove prove. La valutazione dovrà registrarle per evitare di attribuire a un confronto ibrido risultati prodotti dal solo canale vettoriale o dal solo grafo.

## 2.10 Benefici attesi, costi, limiti e condizioni di applicabilità

La rappresentazione a grafo rende espliciti collegamenti che un ranking di segmenti non descrive direttamente. Il beneficio atteso è poter cercare evidenze attraverso identità e relazioni, mantenendo visibile il percorso che ha portato a selezionarle. L'esempio di Aurora mostra la condizione essenziale: gli archi devono rappresentare correttamente le premesse e rimandare a testi sufficienti a interpretarle. Un cammino formalmente disponibile può restare inadeguato se la fonte contiene una limitazione omessa.

Il costo va analizzato lungo l'intero ciclo di vita. Definizione dello schema, estrazione, risoluzione delle identità e costruzione dei collegamenti alle fonti precedono la domanda. Aggiornamenti del corpus o dell'ontologia possono richiedere nuove elaborazioni. Durante il recupero, espansione, filtri e risoluzione dei riferimenti aggiungono operazioni al percorso vettoriale. Queste voci identificano ciò che deve essere misurato; non fissano a priori il costo relativo dei due approcci.

Anche la granularità influenza il confronto. Una relazione può comparire in più documenti, mentre più relazioni possono provenire dallo stesso chunk. Contare gli archi non equivale a contare le evidenze indipendenti. Per un confronto fra modalità servono pertanto unità definite, lo stesso corpus di riferimento e una registrazione di ciò che raggiunge effettivamente il generatore. Una maggiore quantità di contesto non dimostra, da sola, una maggiore copertura della domanda.

I casi di valutazione dovrebbero separare domande risolvibili con un singolo passaggio, domande che richiedono collegamenti e richieste per le quali mancano evidenze. Sarebbe inoltre utile analizzare separatamente errori di identità, relazioni errate, mancato collegamento alla fonte e perdita di condizioni. In questo modo, un esito insoddisfacente può essere ricondotto alla componente pertinente anziché attribuito genericamente al grafo o al modello generativo. Il protocollo e le misure effettive saranno definiti nel capitolo sperimentale.

La scelta di un'ontologia di dominio resta parte di questo confronto: una distinzione più precisa è utile se permette di conservare informazioni richieste e se l'estrazione riesce ad applicarla con sufficiente affidabilità. Non basta aumentare il numero di classi o la profondità della gerarchia. Occorre osservare come cambiano il recupero delle evidenze, gli errori e le risorse impiegate.

Il grafo fornisce dunque una struttura entro cui cercare e controllare collegamenti. Resta da stabilire quando consultarlo, come reagire a un risultato incompleto e quando limitare la risposta. Queste decisioni introducono il tema del capitolo successivo: il passaggio da una pipeline di recupero a un comportamento agentico, con stato, strumenti, verifiche e condizioni di arresto.

## Riferimenti bibliografici del capitolo

I riferimenti sono numerati localmente al capitolo. Per gli standard si indica l'edizione consultata; per GraphRAG si distingue la prima pubblicazione dalla versione letta. La numerazione sarà armonizzata nella bibliografia generale.

[1] Cyganiak, R., Wood, D., e Lanthaler, M. (a cura di) (2014). _RDF 1.1 Concepts and Abstract Syntax_. W3C Recommendation, 25 febbraio 2014. [Specifica](https://www.w3.org/TR/2014/REC-rdf11-concepts-20140225/).

[2] Beckett, D., Berners-Lee, T., Prud'hommeaux, E., e Carothers, G. (a cura di) (2014). _RDF 1.1 Turtle_. W3C Recommendation, 25 febbraio 2014. [Specifica](https://www.w3.org/TR/2014/REC-turtle-20140225/).

[3] Brickley, D., e Guha, R. V. (a cura di) (2014). _RDF Schema 1.1_. W3C Recommendation, 25 febbraio 2014. [Specifica](https://www.w3.org/TR/2014/REC-rdf-schema-20140225/).

[4] Hitzler, P., Krötzsch, M., Parsia, B., Patel-Schneider, P. F., e Rudolph, S. (a cura di) (2012). _OWL 2 Web Ontology Language Primer, Second Edition_. W3C Recommendation, 11 dicembre 2012. [Specifica](https://www.w3.org/TR/2012/REC-owl2-primer-20121211/).

[5] Motik, B., Patel-Schneider, P. F., e Cuenca Grau, B. (a cura di) (2012). _OWL 2 Web Ontology Language Direct Semantics, Second Edition_. W3C Recommendation, 11 dicembre 2012. [Specifica](https://www.w3.org/TR/2012/REC-owl2-direct-semantics-20121211/).

[6] Harris, S., e Seaborne, A. (a cura di) (2013). _SPARQL 1.1 Query Language_. W3C Recommendation, 21 marzo 2013. [Specifica](https://www.w3.org/TR/2013/REC-sparql11-query-20130321/).

[7] Lebo, T., Sahoo, S., e McGuinness, D. (a cura di) (2013). _PROV-O: The PROV Ontology_. W3C Recommendation, 30 aprile 2013. [Specifica](https://www.w3.org/TR/2013/REC-prov-o-20130430/).

[8] Motik, B., Cuenca Grau, B., Horrocks, I., Wu, Z., Fokoue, A., e Lutz, C. (a cura di) (2012). _OWL 2 Web Ontology Language Profiles, Second Edition_. W3C Recommendation, 11 dicembre 2012. [Specifica](https://www.w3.org/TR/2012/REC-owl2-profiles-20121211/).

[9] Knublauch, H., e Kontokostas, D. (a cura di) (2017). _Shapes Constraint Language (SHACL)_. W3C Recommendation, 20 luglio 2017. [Specifica](https://www.w3.org/TR/2017/REC-shacl-20170720/).

[10] Edge, D., et al. (2024; versione 2 del 2025). _From Local to Global: A GraphRAG Approach to Query-Focused Summarization_. [arXiv:2404.16130v2](https://arxiv.org/abs/2404.16130v2).

[11] Cormack, G. V., Clarke, C. L. A., e Büttcher, S. (2009). _Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods_. Proceedings of SIGIR '09, pp. 758–759. [DOI: 10.1145/1571941.1572114](https://doi.org/10.1145/1571941.1572114).
