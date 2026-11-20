# Capitolo 2 - Rappresentazione semantica della conoscenza e GraphRAG

Quale requisito è associato alla categoria di una procedura? Per rispondere può servire un passaggio che identifica la categoria e un altro che la collega al requisito. Il recupero vettoriale del capitolo precedente cerca i passaggi più vicini alla domanda nello spazio degli embedding. Un grafo può affiancare questa ricerca rendendo espliciti i legami fra procedura, categoria e requisito.

Per costruire il grafo occorre decidere quando due menzioni indicano la stessa entità, come rappresentare le relazioni e a quali passaggi ricondurle. RDF, RDFS e OWL intervengono nella rappresentazione dei dati e nel ragionamento su di essi. Il capitolo distingue l'inferenza, l'interrogazione e il recupero a grafo, poi esamina due approcci GraphRAG. Il primo esplora le relazioni attorno alle entità citate nella domanda. Il secondo usa sintesi di comunità per rispondere a domande sull'intera raccolta. La fusione del recupero locale con quello vettoriale introduce la discussione sull'orchestrazione agentica.

## 2.1 Dal testo alla conoscenza strutturata: entità, relazioni e identificazione

La frase «La procedura Aurora appartiene alla categoria Procedure critiche, per la quale è prevista una revisione periodica» è tratta da un esempio inventato a scopo didattico. Nel grafo, una relazione collega Aurora alla categoria e un'altra collega la categoria al requisito della revisione periodica.

Nel testo compare una menzione, cioè un'espressione che rimanda a un oggetto. L'oggetto a cui rimanda è l'entità. «Aurora», «procedura Aurora» e «questa procedura» possono indicare lo stesso oggetto, ma l'associazione va stabilita nel contesto. Due procedure di organizzazioni diverse potrebbero invece condividere il nome. Eliminare maiuscole e spazi superflui aiuta il confronto delle stringhe, ma non risolve da solo l'identità.

Si immagini ora una seconda fonte che usi lo stesso nome per una procedura amministrativa ordinaria. Un'unificazione basata solo su «Aurora» potrebbe trasferire il requisito della prima procedura alla seconda. In questo esempio, l'errore nasce durante la costruzione del grafo, quando due procedure omonime vengono rappresentate dallo stesso nodo. È quindi utile conservare etichetta, descrizione, ambito e fonte della decisione di collegamento, oltre a un identificatore stabile.

Nell'esempio, «appartiene a» collega una procedura a una categoria, mentre «richiede» collega la categoria a un requisito. Nessuna delle due espressioni autorizza automaticamente la relazione inversa con lo stesso significato. Inoltre, trasformare una frase condizionale in un arco incondizionato può eliminare proprio la circostanza necessaria a rispondere. La rappresentazione deve poter conservare qualificazioni, eccezioni e riferimenti al passaggio originale, oppure dichiarare che non li modella.

La granularità dell'estrazione determina quali dettagli del documento possono andare persi nel grafo. Per controllare le relazioni estratte e interpretarle indipendentemente dall'estrattore serve un modello condiviso.

## 2.2 RDF: triple, identificatori e serializzazione Turtle

Resource Description Framework (RDF) rappresenta le informazioni attraverso triple ordinate di soggetto, predicato e oggetto. In RDF 1.1 il soggetto è un IRI o un nodo anonimo; il predicato è un IRI; l'oggetto può essere un IRI, un nodo anonimo o un letterale. Un grafo RDF è un insieme di triple [1]. La notazione seguente riassume questa struttura:

\[
t=(s,p,o),\qquad G=\{t_1,\ldots,t_n\}.
\]

Nella formula, s, p e o rappresentano i tre elementi della tripla; G indica il grafo mentre n corrisponde al numero di triple che lo costituiscono. La sequenza con cui vengono scritte nel file non definisce un ordine di esecuzione.

Un Internationalized Resource Identifier (IRI) identifica una risorsa. L'etichetta leggibile non coincide necessariamente con l'identificatore: due risorse possono avere etichette uguali mantenendo IRI diversi. Un letterale rappresenta invece un valore, eventualmente dotato di tipo o indicazione linguistica. I nodi anonimi consentono di rappresentare risorse senza assegnare loro un IRI; quando è necessario citare e aggiornare un oggetto nel tempo, la scelta di un identificatore esplicito facilita la gestione applicativa [1].

La sintassi Turtle serializza grafi RDF in forma testuale. I prefissi consentono di abbreviare gli IRI; il punto conclude ogni istruzione, mentre il punto e virgola mantiene il soggetto consentendo di variare il predicato. L'abbreviazione `a` equivale a `rdf:type` [2]. Nel listato 2.1 vengono serializzate in Turtle le triple dell'esempio.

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

RDF Schema (RDFS) definisce un vocabolario per rappresentare classi e proprietà. La proprietà `rdf:type` collega una risorsa a una classe; `rdfs:subClassOf` indica che le istanze di una classe sono anche istanze di un'altra. Per mostrare l'inferenza, prendiamo un modello diverso da quello nel listato 2.1. In questo contesto ProceduraCritica rappresenta una classe. L'enunciato «Aurora è un'istanza di ProceduraCritica» assegna un tipo a un individuo, mentre «ProceduraCritica è una sottoclasse di Procedura» pone in relazione due classi [3]. Utilizzando A e B per le classi e x per un individuo, la conseguenza si può formulare come:

\[
A\subseteq B,\qquad x\in A\quad\Longrightarrow\quad x\in B.
\]

La formula illustra il significato dell'inclusione fra classi, senza identificare una classe con una sua istanza. Nel listato 2.1, `ex:categoriaCritica` è invece una risorsa della classe Categoria. Una categoria modellata come individuo e una classe di procedure sono scelte differenti: non si deve passare dall'una all'altra implicitamente durante l'estrazione o la ricerca.

RDFS consente anche di dichiarare dominio e codominio delle proprietà. Se il dominio di `ex:appartieneA` è Procedura, l'uso della proprietà permette di inferire l'appartenenza del soggetto a tale classe. Un errore di estrazione può quindi produrre una classificazione aggiuntiva [3]. Il §2.6 presenta i controlli di conformità dei dati a vincoli espliciti.

OWL 2, Web Ontology Language, aggiunge costrutti per esprimere assiomi quali disgiunzione fra classi, equivalenza, proprietà inverse e restrizioni. Permette quindi di precisare il significato del modello oltre la descrizione di una gerarchia [4]. La scelta di un costrutto va commisurata a ciò che si intende affermare. Dichiarare due classi equivalenti è più forte che osservare etichette simili; dichiarare inverse due proprietà implica una relazione logica, non una semplice somiglianza linguistica.

La lettura usuale di OWL segue l'assunzione di mondo aperto: ciò che non è noto non viene per questo considerato falso. Inoltre, nomi diversi non impongono automaticamente individui distinti [4, 5]. Per l'esempio didattico, l'assenza di una relazione verso un requisito non dimostra che Aurora ne sia esente. Analogamente, due IRI diversi non autorizzano a concludere che descrivano oggetti diversi in ogni interpretazione. Nella progettazione di un sistema documentale, occorre rendere esplicito quando si sta applicando una regola operativa su un archivio incompleto.

## 2.4 Knowledge Graph, interrogazioni SPARQL e provenienza documentale

La presente tesi utilizza un Knowledge Graph (KG) per rappresentare entità e relazioni attraverso uno schema interpretabile, collegandole alle evidenze. Tale definizione consente modelli differenti da RDF nonché schemi formulati in linguaggi ontologici distinti.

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

Il risultato della query identifica il requisito associato alla categoria di Aurora. Per stabilire in quali condizioni si applichi alla procedura serve una regola esplicita, verificata sulle fonti. Anche una query sintatticamente valida può rispondere a un'altra domanda o tralasciare una condizione essenziale.

Per documentare la risposta, ogni arco recuperato dovrebbe essere associato al passaggio da cui deriva e alla versione del documento che lo contiene. Quando più fonti sostengono la stessa relazione, occorre poter conservare separatamente l'identità della relazione e le singole attestazioni. Si può così distinguere una conferma indipendente dalla duplicazione del documento o dalla ripetizione dello stesso passaggio.

PROV-O offre un modello di provenienza basato su entità, attività e agenti, con relazioni che descrivono uso, generazione e derivazione [7]. Un'applicazione può usarlo per collegare un artefatto estratto al documento e all'attività che lo ha prodotto. La provenienza resta però una descrizione dell'origine: il fatto che una relazione sia stata estratta da una pagina non garantisce che quella pagina la sostenga. Alla rintracciabilità deve affiancarsi il controllo del contenuto, soprattutto per negazioni, condizioni e citazioni attribuite a terzi.

## 2.5 Ontologie generiche e di dominio; schema, istanze e versionamento

Un'ontologia definisce il vocabolario e gli assiomi con cui si descrivono le conoscenze. Nel caso qui considerato, lo schema definisce le classi e le proprietà previste per l'estrazione. Le istanze rappresentano gli oggetti e le relazioni ricavati dai documenti. RDF può esprimere entrambi i livelli. Un aggiornamento del documento può cambiare le istanze, lasciando intatto il significato delle proprietà. Se cambia il significato di una proprietà, alcune istanze già estratte possono diventare inadeguate.

Uno schema generico può prevedere categorie ampie, come Entità, Documento e Concetto, e relazioni quali «parte di» o «richiede». Lo stesso schema si può usare con raccolte diverse. Una proprietà generica può però riunire significati che per il compito vanno tenuti distinti. Nel nostro esempio, «richiede» potrebbe indicare una prescrizione associata a una categoria, un prerequisito tecnico o una raccomandazione: trattarli allo stesso modo renderebbe ambigua la risposta.

Un'ontologia di dominio introduce distinzioni pertinenti alla raccolta. Per un corpus sull'AI Act si può valutare, per esempio, la necessità di rappresentare separatamente attori, sistemi, requisiti, definizioni e ambiti di applicazione. Questo elenco indica possibili esigenze di modellazione, non una classificazione normativa già validata. Le classi, i nomi e le condizioni effettive devono essere ricavati dalle fonti e controllati nel lavoro sperimentale. Lo schema non acquisisce autorità giuridica perché è stato generato da un modello.

Una classe molto specifica può essere difficile da riconoscere quando i documenti descrivono lo stesso concetto con formulazioni diverse. Se due proprietà hanno significati sovrapposti, anche l'estrazione può diventare incoerente. Una domanda che richiede una distinzione assente nello schema generico offre un criterio per valutare l'aggiunta di una classe o di una proprietà. Ogni distinzione introdotta aumenta il lavoro necessario per mantenere lo schema.

Per riprodurre una prova occorre registrare le versioni dello schema, del corpus e della procedura di estrazione. Se una proprietà viene sostituita da due relazioni più specifiche, bisogna decidere se migrare i fatti esistenti o estrarli di nuovo dai documenti. Uno snapshot conserva il grafo disponibile al momento della prova. La confrontabilità di prove condotte con schemi diversi va comunque verificata.

| Livello | Esempio originale | Verifica pertinente |
| --- | --- | --- |
| Documento | Frase sulla procedura Aurora | Presenza, versione e contesto del passaggio |
| Schema | Classi Procedura e Categoria; proprietà appartieneA | Significato e distinzioni richieste dal compito |
| Istanza | Aurora appartiene alla categoria critica | Identità delle risorse e supporto della fonte |
| Derivazione | Tipo aggiunto tramite una gerarchia | Premesse e regola effettivamente applicata |

**Tabella 2.1.** Livelli da mantenere distinti nella rappresentazione documentale. La tabella è una sintesi progettuale del capitolo, non una misura della qualità dell'ontologia.

## 2.6 Fatti asseriti, inferenza OWL 2 RL e limiti della validazione

Un fatto asserito è un enunciato rappresentato esplicitamente nel grafo. Nel sistema documentale può provenire da un'estrazione, ma il termine «asserito» non ne certifica la verità. Un fatto inferito è invece ottenuto applicando regole alle conoscenze disponibili. Riprendendo il modello a classi della sezione 2.3, se Aurora è un'istanza di ProceduraCritica e ProceduraCritica è una sottoclasse di Procedura, dalle due premesse si inferisce che Aurora è un'istanza di Procedura.

OWL 2 RL è un profilo che limita l'espressività di OWL per consentire il ragionamento basato su regole. Le garanzie dell'inferenza dipendono sia dal rispetto delle restrizioni del profilo sia dal regime implementato. Su un grafo arbitrario, le regole applicate possono ricavare solo una parte delle conseguenze esprimibili in OWL [8]. Nello schema seguente, ogni passo di materializzazione aggiunge al grafo le triple prodotte dalle regole.

\[
G_{i+1}=G_i\cup\mathcal{R}(G_i).
\]

Qui G con indice i è il grafo al passo i e la funzione R indica le triple producibili con l'insieme di regole scelto. Si parte dal grafo iniziale G con indice zero e si applicano le regole fino a quando non vengono aggiunte nuove triple, se il procedimento raggiunge tale condizione. La formula è uno schema operativo, non una dimostrazione di completezza del motore adottato.

Un tipo attribuito in modo errato può condurre a una conclusione formalmente valida in base alle premesse, ma inadeguata rispetto al documento. Occorre risalire alle premesse, verificare come le fonti le sostengono e infine controllare l'inferenza. La sola tripla derivata può nascondere l'origine dell'errore. Nel prototipo, quando la domanda suggerisce la relazione `hasPart`, l'inferenza sulla relazione inversa può dare priorità ai fatti `partOf` asseriti. I riferimenti documentali sono recuperati dalle attestazioni di questi fatti.

La validazione controlla se il grafo rispetta i vincoli applicativi. SHACL esprime condizioni mediante un grafo di shape e produce risultati di validazione sul grafo dei dati. Fra i vincoli disponibili vi sono conteggi minimi o massimi e controlli sui valori [9]. Si potrebbe richiedere, per esempio, che ogni attestazione possieda almeno un riferimento alla fonte. Il superamento del vincolo dimostra la presenza strutturale del riferimento, non la correttezza del contenuto citato.

L'inferenza ricava conseguenze dalle premesse. La validazione SHACL controlla i vincoli sul grafo. Il riscontro sulle fonti verifica se i passaggi sostengono i fatti. In questo capitolo SHACL è un riferimento concettuale per la validazione. L'analisi non presuppone che il prototipo implementi un validatore SHACL.

## 2.7 GraphRAG basato su entity-relation retrieval e attraversamento multi-hop

Nel recupero locale a grafo, la domanda viene collegata a una o più entità iniziali, dette seed. Il sistema esplora le relazioni vicine e seleziona le evidenze associate. Il collegamento iniziale, o entity linking, può usare nomi, alias, descrizioni e segnali contestuali; deve distinguere una corrispondenza plausibile da un'identità accertata. Un errore nei seed può indirizzare l'intera ricerca verso un oggetto diverso da quello richiesto.

Per rappresentare l'espansione, si prenda un insieme di partenza S e si stabilisca N(X) come l'insieme dei nodi adiacenti ai nodi di X secondo le direzioni e le proprietà permesse. Un modello esemplificativo dell'insieme raggiungibile è:

\[
V_0=S,\qquad V_{h+1}=V_h\cup N(V_h).
\]

L'indice h conta gli stadi di espansione. Un hop corrisponde all'attraversamento di un arco ammesso: la direzione può essere seguita, invertita o ignorata per la navigazione, purché la politica sia esplicita. Raggiungere un nodo non modifica il significato del predicato attraversato. La formula descrive l'espansione senza potatura; un sistema reale può limitare nodi, relazioni e budget, ottenendo soltanto una parte del vicinato.

![Grafo illustrativo con procedura, categoria, requisito e collegamenti alle fonti](assets/figura-02-01-grafo-evidenze.png)

**Figura 2.1.** Percorso illustrativo Aurora → categoria critica → revisione periodica. Le frecce continue rappresentano relazioni del dominio; quelle tratteggiate collegano le relazioni alle rispettive evidenze. Il percorso suggerisce quali passaggi consultare e non costituisce, da solo, una regola di applicabilità del requisito.

Con due hop si può ricostruire il percorso dalla procedura al requisito passando per la categoria. Per formulare la risposta, il generatore deve poter consultare i passaggi da cui derivano entrambe le relazioni. Gli archi orientano la scelta dei passaggi da esaminare. Il testo originale consente di verificare l'affermazione e recuperare eventuali condizioni omesse nel grafo.

L'attraversamento è distinto dall'inferenza logica. Seguire il percorso da Aurora alla categoria e dalla categoria al requisito non autorizza a inserire una relazione diretta «Aurora richiede il requisito». Il primo procedimento cerca informazioni connesse; il secondo richiederebbe una regola aggiuntiva e premesse adeguate. Anche il numero di hop va interpretato con questa cautela: un'espansione più profonda può aumentare la copertura ma anche introdurre nodi generici e consumare il budget disponibile.

Nel prototipo, `search_evidence` esplora gli archi entranti e uscenti per uno o due hop, entro i limiti di espansione. Dopo aver ordinato i fatti asseriti, la funzione risale alle fonti attraverso le attestazioni associate. Il capitolo sull'implementazione descrive configurazioni, filtri e gestione dei casi senza evidenze.

## 2.8 Architetture basate su comunità e sintesi globali: confronto con la letteratura

Una domanda circoscritta a un'entità e una richiesta sui temi prevalenti dell'intero corpus richiedono una diversa organizzazione del contesto. Edge et al. affrontano il secondo problema costruendo un grafo da entità e relazioni, individuando comunità gerarchiche con Leiden e preparando sintesi delle comunità. Alla domanda, le sintesi contribuiscono a risposte parziali poi aggregate in una risposta globale [10]. Si fa qui riferimento alla versione 2 del preprint, pubblicata nel febbraio 2025; il lavoro è apparso inizialmente nel 2024.

Per le domande globali su raccolte estese, Edge et al. confrontano configurazioni basate su diversi livelli della gerarchia delle comunità con altri metodi di recupero e sintesi [10]. I risultati riguardano le raccolte e le configurazioni esaminate nello studio. Le prestazioni sul corpus AI Act e sul prototipo richiedono una valutazione dedicata.

La differenza progettuale può essere chiarita sull'esempio ricorrente. Per sapere quale requisito compare accanto alla categoria di Aurora, è possibile cercare pochi collegamenti e risalire ai testi. Per descrivere come i requisiti siano distribuiti fra molte categorie, una rappresentazione aggregata potrebbe risultare utile. Questa utilità dipenderebbe però da quali informazioni vengono conservate nelle sintesi e dalla domanda posta. La presenza di una gerarchia di comunità non assicura che un'eccezione rara resti visibile.

Le sintesi dipendono dalle fonti. Quando cambia un documento, occorre individuare le estrazioni e le aggregazioni che ne dipendono. Una sintesi rimasta alla versione precedente può portare a una risposta incoerente con il corpus corrente. Per verificare gli aggiornamenti occorre tenere distinti il passaggio originale, la relazione estratta e la sintesi generata. Il costo degli aggiornamenti andrebbe misurato con esperimenti dedicati.

| Approccio | Organizzazione del recupero | Materiale da verificare |
| --- | --- | --- |
| Vettoriale | Ranking di segmenti tramite rappresentazioni numeriche | Pertinenza e sufficienza dei passaggi |
| Grafo locale | Seed, relazioni e vicinato entro un budget | Identità, percorso e fonti degli archi |
| Sintesi di comunità | Aggregazioni di gruppi di entità e risposte parziali | Fedeltà, copertura e aggiornamento delle sintesi |
| Ibrido vettore–grafo | Combinazione di candidati da percorsi differenti | Unità comuni, fusione e contributo di ciascun canale |

**Tabella 2.2.** Confronto funzionale degli approcci discussi. Le righe identificano scelte di recupero e non una graduatoria di prestazioni. La famiglia basata su comunità è un riferimento di letteratura, distinto dalle funzionalità del prototipo esaminate qui.

## 2.9 Hybrid GraphRAG e fusione dei ranking mediante RRF

Nel presente lavoro, Hybrid GraphRAG indica la combinazione del recupero vettoriale con il recupero locale a grafo. Il canale vettoriale seleziona passaggi in base alla rappresentazione della domanda. Il grafo può aggiungere evidenze individuate seguendo le relazioni. Per combinarli occorre riportare entrambi a unità confrontabili. Se il canale vettoriale restituisce chunk e quello a grafo restituisce fatti, questi ultimi devono essere collegati ai chunk di provenienza prima di fondere i risultati a livello di passaggio.

I punteggi dei due canali possono avere scale e significati differenti. Reciprocal Rank Fusion (RRF), proposta da Cormack, Clarke e Büttcher, combina gli ordinamenti usando le posizioni anziché richiedere punteggi originali direttamente confrontabili [11]. Per liste troncate, una forma applicativa è:

\[
\mathrm{RRF}(d)=\sum_{r\in\mathcal{L}(d)}\frac{1}{c+\mathrm{rank}_r(d)}.
\]

Qui d è il candidato identificato in modo univoco; L(d) è l'insieme delle liste in cui compare; rank con indice r è la posizione nella lista r, a partire da uno; c è una costante positiva che attenua il vantaggio delle prime posizioni. L'assenza da una lista non produce contributo. Questa convenzione rende esplicito il trattamento delle liste incomplete; prima del calcolo, le duplicazioni interne a ciascuna lista vanno risolte.

Il parametro c non corrisponde al numero di risultati top-k. Nell'esempio originale della tabella 2.3, c viene impostato uguale a 60 e si considerano due liste ordinate: A seguita da B per il vettoriale e B seguita da C per il grafo. I valori vengono calcolati mediante la formula e arrotondati a sei cifre decimali; non rappresentano risultati sperimentali.

| Chunk | Posizione vettoriale | Posizione grafo | Punteggio RRF |
| --- | --- | --- | --- |
| A | 1 | Assente | 0,016393 |
| B | 2 | 1 | 0,032522 |
| C | Assente | 2 | 0,016129 |

**Tabella 2.3.** Esempio numerico di fusione. B riceve contributi da entrambi i canali e precede A e C; i punteggi non esprimono probabilità di correttezza.

Un candidato assente da entrambe le liste resta fuori dalla fusione. Per trovare un'evidenza mancante o correggere una relazione estratta male occorre intervenire sulle fasi precedenti. Anche un passaggio in cima alla graduatoria può contenere un errore. Il supporto documentale va verificato sui passaggi selezionati, indipendentemente dalla loro posizione.

Nel prototipo, la funzione `_fuse` deduplica i chunk per identificatore all'interno dei canali, applica contributi con denominatore 60 più la posizione e conserva i canali che hanno proposto ciascun risultato. In modalità Hybrid, la fusione si applica quando entrambi i canali restituiscono candidati. Se contribuisce un solo canale, il servizio restituisce i suoi candidati e indica come effettiva la modalità corrispondente. Quando è richiesta la modalità Hybrid e nessun canale restituisce candidati, il servizio restituisce una lista vuota e riporta Vector come modalità effettiva. Una richiesta in modalità Graph conserva invece la modalità Graph anche in assenza di candidati. La valutazione deve registrare il numero di candidati insieme alle modalità richiesta ed effettiva.

## 2.10 Architetture logiche dei sistemi GraphRAG

Nelle architetture considerate in questo capitolo il grafo affianca l'archivio dei segmenti introdotto nella Figura 1.1. Durante l'indicizzazione, la pipeline estrae le entità e le relazioni, risolve le identità e registra il collegamento fra i fatti estratti e i passaggi di origine. Tale collegamento permette di tornare al testo da un risultato del grafo (§2.4). La variante a comunità prepara anche le sintesi a partire dalla struttura del grafo [10]. La scelta degli artefatti da costruire dipende dal percorso disponibile quando arriva la domanda.

![Architetture logiche GraphRAG con indicizzazione e tre percorsi di interrogazione](assets/figura-02-02-architetture-graphrag.png)

**Figura 2.2.** Architetture logiche GraphRAG. I tre percorsi di interrogazione rappresentano configurazioni alternative. Le sintesi di comunità si costruiscono per il percorso globale e l'indice vettoriale serve il ramo vettoriale del percorso ibrido. Elaborazione originale sulla base dei §§2.7–2.9.

Nel **recupero locale**, il servizio di risposta collega la domanda alle entità iniziali, esplora le relazioni entro un budget e recupera i passaggi associati agli archi selezionati (§2.7). Per la procedura Aurora, il generatore può così ricevere sia il passaggio che associa la procedura alla categoria sia quello relativo al requisito. Nel **recupero ibrido vettore–grafo**, il servizio interroga anche l'indice vettoriale e riconduce le evidenze del grafo agli identificatori dei segmenti prima di fondere le due graduatorie (§2.9). Nell'**architettura a comunità**, una domanda sui temi dell'intero corpus viene elaborata usando le sintesi preparate in fase di indicizzazione. Nel metodo di Edge et al. le sintesi alimentano risposte parziali poi aggregate dal generatore [10]. Il contesto immediato del percorso globale è formato dalle sintesi di comunità. Per risalire ai passaggi originali occorre conservare i collegamenti fra sintesi, elementi del grafo e documenti.

Nel §1.3 la ricerca _ibrida_ combina segnali testuali e vettoriali. Nella Figura 2.2 il percorso _ibrido_ fonde invece i risultati del recupero vettoriale con quelli del recupero a grafo. La Tabella 2.4 indica dove si collocano le tecnologie citate nell'architettura [12–14].

| Tecnologia commerciale | Ruolo nell'architettura logica |
| --- | --- |
| Neo4j Aura con Neo4j GraphRAG per Python [12] | Il database ospita il grafo con proprietà. Il componente di recupero può selezionare nodi per similarità vettoriale e proseguire con una query Cypher sulle relazioni. Il risultato del primo stadio alimenta il secondo. |
| Amazon Bedrock Knowledge Bases con Neptune Analytics [13] | Bedrock gestisce la costruzione e l'aggiornamento del grafo dai documenti in Amazon S3. Neptune Analytics conserva il grafo e i vettori usati per il recupero. |
| Ontotext GraphDB [14] | Fornisce l'archivio RDF e l'interrogazione SPARQL. Il servizio applicativo può usare i risultati delle query per selezionare evidenze e costruire il contesto per il modello. |

**Tabella 2.4.** Esempi di tecnologie commerciali per componenti e servizi GraphRAG.

Il progetto open source **Microsoft GraphRAG**, associato al lavoro di Edge et al., documenta un'implementazione dell'indicizzazione per comunità e della ricerca globale [10, 15]. Il capitolo 4 descrive i percorsi effettivamente realizzati nel prototipo della tesi, ossia il recupero locale e quello ibrido.

## 2.11 Benefici attesi, costi, limiti e condizioni di applicabilità

La rappresentazione a grafo rende espliciti collegamenti che un ranking di segmenti non descrive direttamente. Il beneficio atteso è poter cercare evidenze attraverso identità e relazioni e ricostruire il percorso seguito per selezionarle. Nell'esempio di Aurora, il percorso è utile quando gli archi riportano correttamente le relazioni estratte e conducono ai passaggi che le sostengono. Se il grafo omette una limitazione presente nella fonte, il percorso può comunque fornire un contesto insufficiente.

I costi iniziano prima della domanda: occorre definire lo schema, estrarre le informazioni, risolvere le identità e costruire i collegamenti alle fonti. Aggiornamenti del corpus o dell'ontologia possono richiedere nuove elaborazioni. Il recupero a grafo comporta espansione, applicazione dei filtri e risoluzione dei riferimenti. In modalità ibrida, queste operazioni si affiancano al recupero vettoriale. Il costo va misurato per ciascuna modalità.

Anche la granularità influenza il confronto. Una relazione può comparire in più documenti, mentre più relazioni possono provenire dallo stesso chunk. Contare gli archi non equivale a contare le evidenze indipendenti. Per un confronto fra modalità servono pertanto unità definite, lo stesso corpus di riferimento e una registrazione di ciò che raggiunge effettivamente il generatore. Una maggiore quantità di contesto non dimostra, da sola, una maggiore copertura della domanda.

I casi di valutazione dovrebbero separare domande risolvibili con un singolo passaggio, domande che richiedono collegamenti e richieste per le quali mancano evidenze. Per ricondurre un errore alla componente che lo ha prodotto, conviene distinguere i problemi di identificazione dalle relazioni errate e registrare quando si perde il riferimento alla fonte o una condizione d'uso. Il protocollo e le misure effettive saranno definiti nel capitolo sperimentale.

Una distinzione introdotta dall'ontologia di dominio è utile se conserva informazioni richieste e l'estrazione riesce ad applicarla con sufficiente affidabilità. Il numero di classi e la profondità della gerarchia descrivono lo schema. Per valutare l'utilità delle distinzioni introdotte occorre misurare come cambiano il recupero delle evidenze, gli errori e le risorse impiegate.

Il capitolo successivo esamina come un agente usa lo stato e gli strumenti per decidere quando consultare il grafo. Le verifiche e le condizioni di arresto guidano la scelta di cercare ancora o limitare la risposta quando le evidenze sono incomplete.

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

[10] Edge, D., et al. (2024, versione 2 del 2025). _From Local to Global: A Graph RAG Approach to Query-Focused Summarization_. [arXiv:2404.16130v2](https://arxiv.org/abs/2404.16130v2).

[11] Cormack, G. V., Clarke, C. L. A., e Büttcher, S. (2009). _Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods_. Proceedings of SIGIR '09, pp. 758–759. [DOI: 10.1145/1571941.1572114](https://doi.org/10.1145/1571941.1572114).

[12] Neo4j. _GraphRAG for Python_, guida utente e compatibilità con Neo4j Aura, consultata il 19 novembre 2026. [Guida RAG](https://neo4j.com/docs/neo4j-graphrag-python/current/user_guide_rag.html#retriever-configuration) · [Versioni supportate](https://neo4j.com/docs/neo4j-graphrag-python/current/index.html).

[13] Amazon Web Services. _Create an Amazon Bedrock knowledge base with Amazon Neptune Analytics graphs_, consultata il 19 novembre 2026. [Documentazione](https://docs.aws.amazon.com/bedrock/latest/userguide/knowledge-base-build-graphs-build.html).

[14] Ontotext. _GraphDB 11.3 documentation: SPARQL queries_, consultata il 19 novembre 2026. [Documentazione](https://graphdb.ontotext.com/documentation/11.3/sparql-queries.html).

[15] Microsoft. _GraphRAG_, documentazione del progetto open source, consultata il 19 novembre 2026. [Documentazione](https://microsoft.github.io/graphrag/) · [Repository](https://github.com/microsoft/graphrag).
