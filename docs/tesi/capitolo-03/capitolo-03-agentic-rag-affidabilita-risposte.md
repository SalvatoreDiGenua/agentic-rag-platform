# Capitolo 3 - Agentic RAG e affidabilità delle risposte

Il capitolo 1 ha descritto come recuperare passaggi da una raccolta documentale. Il capitolo 2 ha mostrato come le relazioni di un grafo possano condurre a evidenze distribuite fra più fonti. In entrambi i casi resta da decidere che cosa fare quando i primi passaggi rispondono soltanto a una parte della domanda. Un sistema conversazionale può cercare l'informazione mancante, chiedere di precisare la richiesta oppure delimitare la risposta a ciò che le fonti consentono di affermare.

Nel seguito il termine *agentico* indica la capacità di scegliere e usare strumenti in funzione dello stato del turno, aggiornato con l'esito delle operazioni precedenti. L'affidabilità della risposta dipende anche dal modo in cui il sistema valuta le evidenze, conserva i riferimenti alle fonti e comunica l'esito della verifica.

## 3.1 Dalla pipeline RAG statica al ciclo agentico: stato, decisioni e strumenti

In una pipeline con sequenza fissa, la domanda alimenta il recupero, i passaggi selezionati compongono il contesto e il generatore produce la risposta. L'ordinamento dei passaggi cambia con la domanda, mentre la sequenza delle operazioni è prestabilita. In un ciclo agentico anche la prossima operazione può cambiare con l'esito di quella precedente. Per esempio, il sistema può passare alla stesura dopo un recupero sufficiente oppure cercare un passaggio che documenti un'eccezione ancora scoperta.

Lo stato di un turno comprende la domanda, le informazioni conversazionali necessarie a interpretarla, il perimetro documentale, i risultati degli strumenti e i tentativi già effettuati. Una ricerca aggiunge allo stato i passaggi candidati. Il sistema registra quindi il giudizio di pertinenza e gli aspetti scoperti per decidere se cercare ancora o procedere alla stesura. La verifica della bozza può segnalare affermazioni prive di supporto e richiedere una correzione.

ReAct offre un esempio di interazione in cui il modello alterna passi di ragionamento e azioni, usando le osservazioni dell'ambiente per orientare i passi successivi [1]. Nel prototipo la proprietà rilevante si osserva nelle azioni eseguite e nei loro esiti, come il passaggio dalla valutazione dei chunk a una seconda ricerca. Le decisioni possono provenire dal modello, da regole applicative o dalla combinazione dei due. Il turno è affidato a un singolo assistente documentale, eseguito nel percorso selezionato dalla configurazione. In un sistema multi-agente il controllo sarebbe distribuito fra più agenti chiamati a coordinare le rispettive decisioni.

## 3.2 Selezione del contesto documentale e gestione delle ambiguità

Prima di ordinare i passaggi occorre stabilire entro quale insieme di documenti cercare. Una raccolta definisce questo perimetro per la conversazione, mentre il retrieval seleziona singoli passaggi all'interno del perimetro. Le due operazioni risolvono problemi diversi. La prima determina quali fonti possono concorrere alla risposta. La seconda stima quali parti delle fonti possano aiutare a rispondere alla domanda.

All'apertura della conversazione, l'utente può scegliere manualmente il perimetro documentale o affidarne la scelta al servizio di classificazione. Il catalogo può includere anche i documenti indipendenti. Se questi sono l'unico perimetro disponibile, il servizio lo seleziona direttamente. Quando interviene, il classificatore usa la prima domanda e i metadati del catalogo disponibili, come nomi, descrizioni e parole chiave. Il servizio controlla che la decisione usi identificatori presenti nel catalogo. Quando emergono più raccolte plausibili, restituisce le alternative per la scelta dell'utente. Una mancata corrispondenza e un errore del classificatore danno esiti distinti. La selezione, una volta risolta, determina il perimetro delle ricerche della conversazione.

Una raccolta pertinente può contenere a sua volta riferimenti ambigui. Si riprenda l'esempio fittizio del capitolo 2. Il nome «Aurora» può indicare due procedure distinte. Scegliere la raccolta corretta riduce le alternative, ma entro la stessa raccolta può ancora servire il nome della categoria, l'ufficio responsabile o un riferimento emerso nel dialogo. Se i referenti possibili portano a risposte diverse e il contesto lascia aperta la scelta, una domanda mirata di chiarimento evita di impostare la ricerca su un'identità arbitraria.

## 3.3 Comprensione della domanda, riformulazione conversazionale ed entity linking

Si supponga che l'utente chieda prima a quale categoria appartiene la procedura Aurora e poi domandi «E quando si riesamina?». Il secondo turno contiene un riferimento implicito alla procedura. La domanda autonoma «Quando si riesamina la procedura Aurora?» rende esplicito il referente e può essere interpretata fuori dalla conversazione. Elgohary et al. definiscono il compito di riscrittura conversazionale richiedendo che la domanda riformulata sia autosufficiente e mantenga la stessa risposta [2].

La domanda autonoma e la query di ricerca hanno scopi diversi. La prima conserva l'intento dell'utente, inclusi vincoli, confronti ed eccezioni. La seconda privilegia termini utili a trovare il testo, per esempio «Aurora revisione periodicità eccezioni». Una query abbreviata può orientare il recupero, mentre la valutazione della copertura deve poter risalire al significato completo della richiesta. Con il planner opzionale attivo, la valutazione delle evidenze riceve la domanda originale e, se differisce, quella autonoma. Il percorso LangGraph può riformulare la domanda nel nodo iniziale anche con il planner disattivato.

L'*entity linking* associa una menzione a un'entità già identificata nel grafo. Nel prototipo, la componente opzionale di pianificazione può esaminare etichette e descrizioni di candidati del grafo nelle modalità a grafo e ibrida. Propone una query principale, un'eventuale variante di recupero e, se il referente resta ambiguo, una domanda di chiarimento. Per il collegamento può selezionare soltanto identificatori presenti fra i candidati forniti. Il controllo degli identificatori garantisce che il punto di partenza esista fra i candidati disponibili. La corrispondenza semantica resta una decisione fallibile, anche quando l'identificatore ha superato il controllo.

Il grafo può quindi guidare la ricerca a partire dall'entità scelta, secondo il meccanismo del capitolo 2. Se la componente di pianificazione fallisce o restituisce un identificatore non ammesso, il prototipo ripiega sulla formulazione iniziale della ricerca. L'ambiguità riconosciuta è un esito diverso dal ripiego tecnico, perché può richiedere un nuovo intervento dell'utente.

## 3.4 Strategie di ricerca successive e recupero correttivo delle evidenze

Il recupero correttivo usa l'esito della ricerca per decidere come proseguire. Un primo tentativo privo di risultati può suggerire una formulazione più ampia. Se i passaggi rispondono solo a una parte della domanda, la ricerca successiva può concentrarsi sull'aspetto scoperto. Nel caso di Aurora, trovare la regola di revisione periodica permette di restringere la seconda ricerca alle deroghe previste per la categoria pertinente.

Prima della verifica, LangGraph può passare da un recupero normale a uno ampliato. La configurazione ampliata aumenta il numero massimo di risultati e abbassa la soglia di similarità per il canale vettoriale. Con il planner attivo, il nuovo tentativo può usare una query alternativa e gli aspetti che il valutatore ha indicato come scoperti. Una ricerca più ampia espone il sistema anche a passaggi marginali, che devono essere valutati prima di essere utilizzati. Per evitare di ripetere un recupero, il percorso ordinario confronta query e profondità della ricerca. Con il planner attivo, il controllo tiene conto anche delle entità di partenza e dell'intento nelle modalità a grafo e ibrida.

CRAG, proposto da Yan et al., usa un valutatore del recupero per decidere fra azioni che includono il raffinamento del materiale e, in determinati casi, la ricerca sul Web [3]. Self-RAG integra la decisione di recuperare e la critica dell'output in un modello addestrato a produrre token di riflessione [4]. Nel prototipo, il sistema usa il giudizio sul recupero per decidere se invocare di nuovo lo strumento di ricerca entro la raccolta della conversazione.

## 3.5 Valutazione della pertinenza e della copertura della domanda

La pertinenza riguarda il contributo di un passaggio alla domanda. La copertura riguarda ciò che l'insieme dei passaggi permette di risolvere. Si consideri la richiesta «Quale revisione è prevista per Aurora e quali eccezioni si applicano?». Un passaggio che stabilisce la revisione periodica è pertinente alla prima parte. Se i passaggi trovati tacciono sulle eccezioni, la copertura della domanda resta incompleta. Più copie della stessa regola non aggiungono l'informazione mancante.

Il prototipo usa una valutazione strutturata per individuare i passaggi pertinenti, registrare se coprono la domanda e indicare gli aspetti scoperti. Il controllo considera anche i nuovi risultati in attesa di valutazione. Questi ultimi restano esclusi dalle evidenze utilizzabili fino al giudizio, e una valutazione che fallisce lascia i risultati in sospeso. Il ranking del retriever ordina i candidati. Il giudizio di pertinenza stabilisce quali elementi mantenere, mentre quello di copertura può motivare un nuovo tentativo o delimitare la bozza.

La lettura della pagina può aggiungere il contesto che manca a un estratto, per esempio quando una nota specifica le condizioni della regola. Nel percorso LangGraph la lettura automatica riguarda i passaggi accettati che appaiono troncati e privi di intervalli di provenienza. La stesura e il verificatore possono usare il testo della pagina effettivamente mostrato al modello, che può a sua volta essere troncato. Il giudizio di copertura resta quello registrato durante la valutazione dei passaggi.

## 3.6 Grounding delle risposte e attribuzione delle affermazioni alle fonti

Per *grounding documentale* si intende qui il supporto che le evidenze forniscono alle affermazioni di una risposta. La verifica confronta la bozza con i passaggi effettivamente disponibili. Se una fonte indica una revisione «periodica» senza fissare un intervallo, essa sostiene l'esistenza di un obbligo di revisione periodica. La formulazione «ogni dodici mesi» richiede un'ulteriore evidenza. Anche l'omissione di un'eccezione può compromettere il supporto, quando estende la regola oltre le condizioni specificate dalla fonte.

L'attribuzione rende esplicito il legame fra l'affermazione e i passaggi che la giustificano. Un'inferenza può richiedere più fonti. Nell'esempio fittizio, un documento associa Aurora alle procedure critiche, mentre un altro prescrive la revisione periodica per la stessa categoria. Per attribuire la conclusione occorre conservare entrambi i passaggi e verificare che categoria e condizioni coincidano. Il quadro *Attributable to Identified Sources* (AIS) formalizza la verifica di un output rispetto a una fonte identificata [5]. ALCE distingue la copertura delle affermazioni mediante citazioni dal contributo dei singoli riferimenti [6].

Nel prototipo il verificatore riceve la bozza e i passaggi numerati. Il prompt gli chiede, se giudica la bozza supportata, di associare ciascuna affermazione fattuale ai passaggi che la sostengono. Il backend scarta gli indici fuori intervallo e conserva le associazioni ammissibili. Un verdetto positivo può accompagnarsi a riferimenti incompleti o assenti. Nel contesto del turno, l'attribuzione può identificare un chunk o una pagina letta. Quando salva la risposta, il servizio associa al messaggio i chunk del database con un'attribuzione valida e conserva il testo della bozza verificata.

## 3.7 Revisione, risposta parziale, astensione e indisponibilità della verifica

Una bozza può contenere un'affermazione contestata anche quando il recupero ha trovato le fonti necessarie. In questo caso si può correggere la frase o eliminarla, poi verificare la versione modificata. Nel prototipo il giudice può proporre un testo ridotto sulla base delle stesse evidenze. Per consegnarlo come verificato occorre un nuovo esito positivo. Dopo il primo controllo di grounding, la ricerca di nuovi passaggi è bloccata e la correzione opera sulle evidenze già raccolte.

Una risposta parziale è appropriata quando consente di documentare una parte della richiesta e indica con precisione ciò che resta scoperto. Nell'esempio, il sistema può riportare la regola di revisione periodica e precisare che i passaggi consultati non consentono di stabilire quali eccezioni si applichino. La seconda frase descrive il risultato della ricerca. Per affermare «non sono previste eccezioni» servirebbe una fonte che escluda le deroghe nel perimetro pertinente. Il backend assegna lo stato di risposta parzialmente verificata quando il grounding è positivo e il valutatore del recupero ha registrato una copertura incompleta. La verifica di una bozza ridotta controlla il supporto del nuovo testo. Lo stato continua a usare il giudizio di copertura già registrato. Gli esiti del flusso sono riassunti nella tabella 3.1.

| Esito | Conseguenza per la risposta |
| --- | --- |
| Verifica positiva, copertura giudicata incompleta | Consegna la bozza verificata e registra lo stato di risposta parzialmente verificata sulla base della copertura giudicata durante il recupero. |
| Bozza giudicata priva di supporto in tutto o in parte | Riduce o corregge le affermazioni contestate e ripete il controllo entro il budget. |
| Nessun passaggio utilizzabile | Comunica l'insufficienza delle evidenze. |
| Verifica indisponibile per errore o scadenza del tempo, con evidenze utilizzabili | Può conservare un testo di ripiego senza le attribuzioni riservate a una bozza verificata. |

**Tabella 3.1.** Esiti della verifica e conseguenze per la risposta documentale.

La finalizzazione del prototipo distingue lo stato della verifica dal contenuto visualizzato. Il testo di ripiego può riprendere la bozza. Lo stato della verifica indica se il giudice ha approvato il testo, ha espresso un esito negativo oppure non ha potuto valutare la risposta. La domanda di chiarimento ha una funzione ancora diversa. Sospende la scelta del referente prima che il sistema possa stabilire quali evidenze cercare.

## 3.8 Budget di esecuzione, timeout e condizioni di arresto

I limiti di esecuzione vincolano il numero di volte in cui il sistema può tentare un'azione e il tempo a disposizione per completarla. Un contatore di tentativi arresta la ripetizione anche quando ogni chiamata è rapida. Un timeout limita l'attesa di un'operazione lenta anche se è la prima del turno. Il contesto comune prevede al massimo due recuperi, due invii di bozza ammessi alla verifica e tre chiamate al verificatore. Il percorso LangChain applica anche un limite separato alle invocazioni dello strumento di ricerca, che possono fermarsi prima del recupero. Gli invii di bozza e le chiamate al verificatore hanno contatori distinti perché un singolo invio può attivare anche il controllo automatico di una versione ridotta.

Quando è configurato un budget temporale di grounding, il backend stabilisce la scadenza all'avvio del primo controllo e calcola il tempo residuo prima di ogni chiamata al verificatore. La verifica della versione ridotta usa quindi il margine lasciato dai controlli precedenti. Questa finestra riguarda il grounding. La latenza del turno comprende anche routing, ricerca, lettura e generazione e va misurata separatamente.

Una bozza verificata permette di concludere il turno. L'ambiguità irrisolta, la ripetizione di una ricerca equivalente e l'esaurimento di tentativi o tempo possono interrompere il ciclo prima di quel punto. Per valutare l'esito serve conoscere la causa dell'arresto. Due turni senza risposta documentale possono dipendere, rispettivamente, da una ricerca che non trova evidenze e da un verificatore che esaurisce il tempo pur avendo ricevuto passaggi pertinenti.

## 3.9 Orchestrazione a stati e orchestrazione mediante tool calling: LangGraph e LangChain

Nel percorso LangGraph, le operazioni principali sono nodi di un grafo di esecuzione. Lo stato conserva, tra gli altri elementi, i messaggi, la domanda, le evidenze e la bozza. Le transizioni specificano quando eseguire una ricerca, quando rientrare nel recupero e quando passare alla stesura o alla chiusura. Per esempio, il nodo che valuta i risultati può rinviare alla ricerca quando rileva una copertura incompleta e rimane un tentativo disponibile. Dopo il grounding, il percorso può tornare alla stesura per correggere la bozza.

Nel percorso LangChain il modello riceve gli strumenti per elencare i documenti, cercare nella base di conoscenza, valutare i passaggi, leggere una pagina e verificare la bozza. Il *tool calling* permette al modello di richiedere uno strumento con argomenti strutturati e di usare il risultato per la decisione successiva. L'applicazione conserva il controllo sui limiti delle chiamate e sulla finalizzazione. Un controllo di grounding può intervenire, ad esempio, quando il modello tenta di chiudere il turno senza aver verificato una bozza documentale.

Nel primo percorso la sequenza ammissibile delle operazioni è espressa soprattutto dalle transizioni scritte nel codice. Nel secondo la scelta fra gli strumenti è più direttamente affidata al modello, entro i vincoli dell'applicazione. Entrambi riusano servizi e controlli per recupero, valutazione e verifica. Il grafo di esecuzione di LangGraph rappresenta l'ordine delle operazioni. Il grafo di conoscenza del capitolo 2 rappresenta entità e relazioni delle fonti e può essere interrogato da entrambi i percorsi. In entrambi i percorsi, i servizi applicativi impongono condizioni di arresto e controlli sulle evidenze.

## 3.10 Limiti dei giudici LLM e distinzione fra tracciabilità, supporto e correttezza

Quando un LLM giudica il grounding produce una valutazione semantica fallibile. Può trascurare una negazione, scambiare due soggetti con nomi simili o attribuire alla fonte un livello di precisione che essa non contiene. Esistono anche errori nel senso opposto, per esempio quando il giudice respinge una conclusione che richiede di collegare due passaggi. Nella valutazione comparativa di assistenti, Zheng et al. discutono sensibilità all'ordine delle risposte, preferenze per la verbosità e limiti di ragionamento [7]. Quei risultati riguardano i giudici e i compiti studiati. Nel controllo documentale motivano la verifica empirica degli errori del giudice sul corpus e sulle domande effettivamente usati.

La tracciabilità indica se il lettore può risalire al documento e al passaggio. Il supporto indica se quel passaggio giustifica l'affermazione con le condizioni richieste. La correttezza riguarda anche la validità della risposta rispetto alla domanda e al criterio di riferimento adottato. Una citazione può portare alla pagina pertinente senza che questa sostenga l'intera affermazione. Una frase fedele a un manuale superato può essere tracciabile e supportata, ma errata se la domanda riguarda la procedura vigente. Una risposta può infine contenere solo frasi supportate e lasciare scoperta un'eccezione esplicitamente richiesta. Questa lacuna va rilevata attraverso la copertura della domanda.

Una valutazione del sistema deve quindi esaminare almeno se sono arrivati i passaggi necessari, se le affermazioni consegnate sono attribuibili a quei passaggi e se la risposta soddisfa la richiesta nel suo contesto. Su un campione annotato, si può confrontare il verdetto del giudice con una valutazione indipendente del supporto delle singole affermazioni. Il capitolo 5 dovrà specificare l'unità di annotazione, il trattamento delle fonti congiunte e i criteri per registrare le approvazioni indebite e i rifiuti di risposte supportate. Gli stati di verifica e le tracce di esecuzione rendono osservabile il comportamento del sistema. La stima della sua affidabilità richiede il confronto con evidenze e criteri di riferimento indipendenti dal verdetto automatico. Il capitolo 4 descrive come la piattaforma realizza i due percorsi e conserva gli esiti. Il capitolo 5 definisce come valutare sperimentalmente questi aspetti.

## Riferimenti bibliografici del capitolo

La numerazione è locale al capitolo.

[1] Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K., e Cao, Y. (2023). _ReAct: Synergizing Reasoning and Acting in Language Models_. ICLR 2023. [arXiv:2210.03629v3](https://arxiv.org/abs/2210.03629v3).

[2] Elgohary, A., Peskov, D., e Boyd-Graber, J. (2019). _Can You Unpack That? Learning to Rewrite Questions-in-Context_. EMNLP-IJCNLP 2019. [ACL Anthology](https://aclanthology.org/D19-1605/).

[3] Yan, S.-Q., Gu, J.-C., Zhu, Y., e Ling, Z.-H. (2024). _Corrective Retrieval Augmented Generation_. [arXiv:2401.15884v3](https://arxiv.org/abs/2401.15884v3).

[4] Asai, A., Wu, Z., Wang, Y., Sil, A., e Hajishirzi, H. (2023). _Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection_. [arXiv:2310.11511](https://arxiv.org/abs/2310.11511).

[5] Rashkin, H., et al. (2023). _Measuring Attribution in Natural Language Generation Models_. Computational Linguistics, 49(4), pp. 777–840. [ACL Anthology](https://aclanthology.org/2023.cl-4.2/).

[6] Gao, T., Yen, H., Yu, J., e Chen, D. (2023). _Enabling Large Language Models to Generate Text with Citations_. EMNLP 2023, pp. 6465–6488. [ACL Anthology](https://aclanthology.org/2023.emnlp-main.398/).

[7] Zheng, L., et al. (2023). _Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena_. NeurIPS 2023, Datasets and Benchmarks Track. [arXiv:2306.05685v4](https://arxiv.org/abs/2306.05685v4).
