# Capitolo 3 - Agentic RAG e affidabilità delle risposte

Nell'esempio della procedura fittizia Aurora, una ricerca può trovare la regola di revisione periodica e lasciare aperta la questione delle eccezioni. Il problema si pone sia con il recupero vettoriale del capitolo 1 sia quando si seguono le relazioni del grafo per consultare più fonti, come nel capitolo 2. A quel punto il sistema può cercare il passaggio mancante, chiedere un chiarimento se la richiesta è ambigua o rispondere nei limiti di ciò che le fonti documentano.

Un sistema è qui detto *agentico* quando sceglie e usa strumenti in base allo stato del turno. Ogni operazione aggiorna lo stato e orienta la decisione successiva. L'affidabilità della risposta dipende anche dalla valutazione delle evidenze, dalla conservazione dei riferimenti alle fonti e dal modo in cui viene comunicato l'esito della verifica.

## 3.1 Dalla pipeline RAG statica al ciclo agentico: stato, decisioni e strumenti

In una pipeline a sequenza fissa, il recupero parte dalla domanda e fornisce al generatore i passaggi con cui costruire la risposta. Al cambiare della domanda può variare l'ordine dei passaggi recuperati, mentre la sequenza delle operazioni resta la stessa. Nel ciclo agentico è l'esito di un'operazione a poter determinare il passo successivo: il sistema può passare alla stesura se ha recuperato evidenze sufficienti, oppure proseguire la ricerca per documentare un'eccezione rimasta scoperta.

Lo stato di un turno comprende la domanda, le informazioni conversazionali necessarie a interpretarla, il perimetro documentale, i risultati degli strumenti e i tentativi già effettuati. La ricerca vi aggiunge i passaggi candidati; il sistema registra poi il giudizio di pertinenza e gli aspetti ancora scoperti, sui quali basa la decisione di cercare di nuovo o procedere alla stesura. La verifica della bozza può segnalare affermazioni prive di supporto e richiedere una correzione.

In ReAct il modello alterna passi di ragionamento e azioni. L'esito di un'azione fornisce un'osservazione che orienta il passo successivo [1]. Nel prototipo, una traccia di questo ciclo è il passaggio dalla valutazione dei chunk a una seconda ricerca. La scelta può dipendere dal modello, dalle regole applicative o da entrambi. Nel percorso selezionato dalla configurazione, un singolo assistente documentale gestisce il turno. Un sistema multi-agente distribuirebbe il controllo fra più agenti che coordinano le proprie decisioni.

## 3.2 Selezione del contesto documentale e gestione delle ambiguità

La raccolta delimita i documenti consultabili nella conversazione. Al suo interno, il retrieval seleziona per ogni domanda i passaggi che possono contribuire alla risposta.

All'apertura della conversazione, l'utente può scegliere manualmente il perimetro documentale o affidarne la scelta al servizio di classificazione. Il catalogo può includere anche i documenti indipendenti. Se questi sono l'unico perimetro disponibile, il servizio lo seleziona direttamente. Quando interviene, il classificatore usa la prima domanda e i metadati del catalogo disponibili, come nomi, descrizioni e parole chiave. Il servizio controlla che la decisione usi identificatori presenti nel catalogo. Quando emergono più raccolte plausibili, restituisce le alternative per la scelta dell'utente. Una mancata corrispondenza e un errore del classificatore danno esiti distinti. La selezione, una volta risolta, determina il perimetro delle ricerche della conversazione.

Anche nella raccolta pertinente possono esserci riferimenti ambigui. Nell'esempio fittizio del capitolo 2, il nome «Aurora» può indicare due procedure distinte. La scelta della raccolta riduce le alternative, ma per distinguere le procedure può ancora servire la categoria, l'ufficio responsabile o un riferimento emerso nel dialogo. Quando i possibili referenti portano a risposte diverse e il contesto non permette di scegliere, una domanda mirata di chiarimento evita di impostare la ricerca su un'identità arbitraria.

## 3.3 Comprensione della domanda, riformulazione conversazionale ed entity linking

Se l'utente chiede a quale categoria appartiene la procedura Aurora e poi domanda «E quando si riesamina?», nel secondo turno il riferimento alla procedura è implicito. La domanda autonoma «Quando si riesamina la procedura Aurora?» esplicita il referente ed è comprensibile anche fuori dalla conversazione. Nel compito di riscrittura conversazionale definito da Elgohary et al., la domanda riformulata deve essere autosufficiente e mantenere la stessa risposta [2].

La domanda autonoma e la query di ricerca hanno scopi diversi. La prima conserva l'intento dell'utente, inclusi vincoli, confronti ed eccezioni. La seconda privilegia termini utili a trovare il testo, per esempio «Aurora revisione periodicità eccezioni». Una query abbreviata può orientare il recupero, mentre la valutazione della copertura deve poter risalire al significato completo della richiesta. Con il planner opzionale attivo, la valutazione delle evidenze riceve la domanda originale e, se differisce, quella autonoma. Il percorso LangGraph può riformulare la domanda nel nodo iniziale anche con il planner disattivato.

L'*entity linking* associa una menzione a un'entità già identificata nel grafo. Nelle modalità a grafo e ibrida, il planner opzionale può esaminare le etichette e le descrizioni delle entità candidate. Propone una query principale e, se utile, una variante di recupero. Se il referente resta ambiguo, può formulare una domanda di chiarimento. Il backend controlla che gli identificatori scelti appartengano all'elenco dei candidati. Anche un identificatore ammesso può riferirsi all'entità sbagliata, per esempio a una procedura omonima.

L'entità scelta può diventare il punto di partenza della ricerca a grafo descritta nel capitolo 2. Se il planner fallisce o indica un identificatore fuori dall'elenco, il prototipo torna alla formulazione iniziale della ricerca. Se invece il planner segnala un referente ambiguo, il sistema può chiedere all'utente di precisarlo.

## 3.4 Strategie di ricerca successive e recupero correttivo delle evidenze

Il recupero correttivo parte dall'esito del primo tentativo. Quando la ricerca non restituisce risultati, il sistema può ampliare la formulazione della query; quando documenta soltanto una parte della domanda, può cercare l'informazione ancora mancante. Per Aurora, dopo aver trovato la regola di revisione periodica, il tentativo successivo può riguardare le deroghe previste per la categoria pertinente.

Prima della verifica, LangGraph può passare da un recupero normale a uno ampliato. La configurazione ampliata aumenta il numero massimo di risultati e abbassa la soglia di similarità per il canale vettoriale. Con il planner attivo, il nuovo tentativo può usare una query alternativa e gli aspetti che il valutatore ha indicato come scoperti. Una ricerca più ampia espone il sistema anche a passaggi marginali, che devono essere valutati prima di essere utilizzati. Per evitare di ripetere un recupero, il percorso ordinario confronta query e profondità della ricerca. Con il planner attivo, il controllo tiene conto anche delle entità di partenza e dell'intento nelle modalità a grafo e ibrida.

CRAG, proposto da Yan et al., usa un valutatore del recupero per decidere fra azioni che includono il raffinamento del materiale e, in determinati casi, la ricerca sul Web [3]. Self-RAG integra la decisione di recuperare e la critica dell'output in un modello addestrato a produrre token di riflessione [4]. Nel prototipo, il sistema usa il giudizio sul recupero per decidere se invocare di nuovo lo strumento di ricerca entro la raccolta della conversazione.

## 3.5 Valutazione della pertinenza e della copertura della domanda

La pertinenza di un passaggio dipende dal suo contributo alla domanda; la copertura indica quanto l'insieme dei passaggi permette di risolverla. Nella richiesta «Quale revisione è prevista per Aurora e quali eccezioni si applicano?», il testo che stabilisce la revisione periodica risponde alla prima parte. Se i risultati tacciono sulle eccezioni, la copertura resta incompleta anche quando contengono più copie della stessa regola.

Il retriever ordina i passaggi candidati. Il valutatore indica quali conservare, se nel loro insieme coprono la domanda e quali aspetti restano senza evidenze. Se il controllo fallisce, i nuovi risultati rimangono in sospeso. Se dai passaggi conservati emerge soltanto la regola di revisione, il giudizio di copertura può motivare una ricerca sulle eccezioni o circoscrivere la bozza alla regola documentata.

La lettura della pagina può aggiungere il contesto che manca a un estratto, per esempio quando una nota specifica le condizioni della regola. Nel percorso LangGraph la lettura automatica riguarda i passaggi accettati che appaiono troncati e privi di intervalli di provenienza. La stesura e il verificatore possono usare il testo della pagina effettivamente mostrato al modello, che può a sua volta essere troncato. Il giudizio di copertura resta quello registrato durante la valutazione dei passaggi.

## 3.6 Grounding delle risposte e attribuzione delle affermazioni alle fonti

Il *grounding documentale* è qui il supporto fornito dalle evidenze alle affermazioni di una risposta. La verifica confronta la bozza con i passaggi effettivamente disponibili. Una fonte che prescrive una revisione «periodica» senza fissarne l'intervallo documenta quell'obbligo, ma la formulazione «ogni dodici mesi» richiede un'ulteriore evidenza. Anche omettere un'eccezione può compromettere il supporto, se estende la regola oltre le condizioni specificate dalla fonte.

L'attribuzione rende esplicito il legame fra l'affermazione e i passaggi che la giustificano. Un'inferenza può richiedere più fonti. Nell'esempio fittizio, un documento associa Aurora alle procedure critiche, mentre un altro prescrive la revisione periodica per la stessa categoria. Per attribuire la conclusione occorre conservare entrambi i passaggi e verificare che categoria e condizioni coincidano. Il quadro *Attributable to Identified Sources* (AIS) formalizza la verifica di un output rispetto a una fonte identificata [5]. ALCE distingue la copertura delle affermazioni mediante citazioni dal contributo dei singoli riferimenti [6].

Nel prototipo il verificatore riceve la bozza e un elenco numerato dei passaggi. Se giudica la bozza supportata, il prompt gli chiede di indicare quali numeri corrispondono alle fonti di ciascuna affermazione fattuale. Il backend conserva le associazioni che rinviano a numeri presenti nell'elenco. Anche con un esito positivo, i riferimenti restituiti dal verificatore possono essere incompleti o assenti. Durante il turno, un'attribuzione può rimandare a un chunk o a una pagina letta. Al salvataggio, il servizio conserva il testo verificato e collega al messaggio i chunk del database con un'attribuzione valida.

## 3.7 Revisione, risposta parziale, astensione e indisponibilità della verifica

Anche quando il recupero trova le fonti necessarie, il verificatore può contestare un'affermazione della bozza. La frase può essere corretta o eliminata, sottoponendo poi il testo a una nuova verifica. Nel prototipo il giudice può proporre una versione ridotta basata sulle stesse evidenze, che può essere consegnata come verificata solo dopo un nuovo esito positivo. Dopo il primo controllo di grounding, la ricerca di nuovi passaggi è bloccata: la correzione usa le evidenze già raccolte.

Una risposta parziale è appropriata quando consente di documentare una parte della richiesta e indica con precisione ciò che resta scoperto. Nell'esempio, il sistema può riportare la regola di revisione periodica e precisare che i passaggi consultati non consentono di stabilire quali eccezioni si applichino. La seconda frase descrive il risultato della ricerca. Per affermare «non sono previste eccezioni» servirebbe una fonte che escluda le deroghe nel perimetro pertinente. Il backend assegna lo stato di risposta parzialmente verificata quando il grounding è positivo e il valutatore del recupero ha registrato una copertura incompleta. La verifica di una bozza ridotta controlla il supporto del nuovo testo. Lo stato continua a usare il giudizio di copertura già registrato. Gli esiti del flusso sono riassunti nella tabella 3.1.

| Esito | Conseguenza per la risposta |
| --- | --- |
| Verifica positiva, copertura giudicata incompleta | Consegna la bozza verificata e registra lo stato di risposta parzialmente verificata sulla base della copertura giudicata durante il recupero. |
| Bozza giudicata priva di supporto in tutto o in parte | Riduce o corregge le affermazioni contestate e ripete il controllo entro il budget. |
| Nessun passaggio utilizzabile | Comunica l'insufficienza delle evidenze. |
| Verifica indisponibile per errore o scadenza del tempo, con evidenze utilizzabili | Può conservare un testo di ripiego senza le attribuzioni riservate a una bozza verificata. |

**Tabella 3.1.** Esiti della verifica e conseguenze per la risposta documentale.

Nel prototipo, il testo di ripiego può riprendere la bozza. Per sapere come si è concluso il controllo occorre leggere lo stato di verifica, che registra se il giudice ha approvato il testo, lo ha respinto o non ha potuto valutarlo. La domanda di chiarimento interviene prima della ricerca delle evidenze, quando resta da identificare il referente.

## 3.8 Budget di esecuzione, timeout e condizioni di arresto

I limiti di esecuzione vincolano il numero di volte in cui il sistema può tentare un'azione e il tempo a disposizione per completarla. Un contatore di tentativi arresta la ripetizione anche quando ogni chiamata è rapida. Un timeout limita l'attesa di un'operazione lenta anche se è la prima del turno. Il contesto comune prevede al massimo due recuperi, due invii di bozza ammessi alla verifica e tre chiamate al verificatore. Il percorso LangChain applica anche un limite separato alle invocazioni dello strumento di ricerca, che possono fermarsi prima del recupero. Gli invii di bozza e le chiamate al verificatore hanno contatori distinti perché un singolo invio può attivare anche il controllo automatico di una versione ridotta.

Se è configurato un budget temporale per il grounding, il backend fissa la scadenza all'inizio del primo controllo e ricalcola il tempo residuo prima di ogni chiamata al verificatore. Anche l'eventuale verifica della versione ridotta dispone soltanto di quel tempo residuo. La latenza dell'intero turno va misurata separatamente, perché comprende anche routing, ricerca, lettura e generazione.

Una bozza verificata permette di concludere il turno. L'ambiguità irrisolta, la ripetizione di una ricerca equivalente e l'esaurimento di tentativi o tempo possono interrompere il ciclo prima di quel punto. Per valutare l'esito serve conoscere la causa dell'arresto. Due turni senza risposta documentale possono dipendere, rispettivamente, da una ricerca che non trova evidenze e da un verificatore che esaurisce il tempo pur avendo ricevuto passaggi pertinenti.

## 3.9 Orchestrazione a stati e orchestrazione mediante tool calling: LangGraph e LangChain

Nel percorso LangGraph, le operazioni principali sono nodi di un grafo di esecuzione. Lo stato conserva, tra gli altri elementi, i messaggi, la domanda, le evidenze e la bozza. Le transizioni specificano quando eseguire una ricerca, quando rientrare nel recupero e quando passare alla stesura o alla chiusura. Per esempio, il nodo che valuta i risultati può rinviare alla ricerca quando rileva una copertura incompleta e rimane un tentativo disponibile. Dopo il grounding, il percorso può tornare alla stesura per correggere la bozza.

Nel percorso LangChain il modello riceve gli strumenti per elencare i documenti, cercare nella base di conoscenza, valutare i passaggi, leggere una pagina e verificare la bozza. Il *tool calling* permette al modello di richiedere uno strumento con argomenti strutturati e di usare il risultato per la decisione successiva. L'applicazione conserva il controllo sui limiti delle chiamate e sulla finalizzazione. Un controllo di grounding può intervenire, ad esempio, quando il modello tenta di chiudere il turno senza aver verificato una bozza documentale.

In LangGraph le transizioni definite nel codice stabiliscono i passaggi possibili fra le operazioni; in LangChain il modello sceglie più direttamente lo strumento da chiamare, entro i limiti fissati dall'applicazione. I due percorsi condividono i servizi di recupero, valutazione dei passaggi e verifica della bozza, oltre ai controlli sulle evidenze e alle condizioni di arresto. Il grafo che governa l'esecuzione del turno in LangGraph ha una funzione diversa dal grafo di conoscenza del capitolo 2, che rappresenta entità e relazioni tratte dalle fonti ed è interrogabile da entrambi i percorsi.

## 3.10 Limiti dei giudici LLM e distinzione fra tracciabilità, supporto e correttezza

Quando un LLM giudica il grounding produce una valutazione semantica fallibile. Può trascurare una negazione, scambiare due soggetti con nomi simili o attribuire alla fonte un livello di precisione che essa non contiene. Esistono anche errori nel senso opposto, per esempio quando il giudice respinge una conclusione che richiede di collegare due passaggi. Nella valutazione comparativa di assistenti, Zheng et al. discutono sensibilità all'ordine delle risposte, preferenze per la verbosità e limiti di ragionamento [7]. Quei risultati riguardano i giudici e i compiti studiati. Nel controllo documentale motivano la verifica empirica degli errori del giudice sul corpus e sulle domande effettivamente usati.

La tracciabilità permette al lettore di risalire al documento e al passaggio; il supporto richiede che quel passaggio giustifichi l'affermazione con le condizioni previste. La correttezza dipende anche dalla domanda e dal criterio di riferimento adottato. Una citazione può portare a una pagina pertinente che sostiene solo una parte dell'affermazione. Una frase fedele a un manuale superato può essere tracciabile e supportata, ma errata se la domanda riguarda la procedura vigente. Anche una risposta composta da sole frasi supportate può omettere un'eccezione esplicitamente richiesta: questa lacuna emerge dalla valutazione della copertura.

La valutazione del sistema segue i passaggi dal recupero alla risposta. Controlla se il generatore ha ricevuto le evidenze necessarie, se le affermazioni possono essere attribuite a quelle fonti e se la risposta soddisfa la richiesta nel suo contesto. Gli stati di verifica e le tracce di esecuzione documentano che cosa è accaduto durante il turno. Per stimare l'affidabilità del giudice serve invece un campione annotato con criteri indipendenti dal verdetto automatico. Il confronto deve specificare l'unità di annotazione, il trattamento delle fonti congiunte e come contare le approvazioni indebite e i rifiuti di risposte supportate. Il capitolo 4 descriverà l'implementazione e la registrazione degli esiti. Il capitolo 5 presenterà il protocollo sperimentale.

## Riferimenti bibliografici del capitolo

La numerazione è locale al capitolo.

[1] Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K., e Cao, Y. (2023). _ReAct: Synergizing Reasoning and Acting in Language Models_. ICLR 2023. [arXiv:2210.03629v3](https://arxiv.org/abs/2210.03629v3).

[2] Elgohary, A., Peskov, D., e Boyd-Graber, J. (2019). _Can You Unpack That? Learning to Rewrite Questions-in-Context_. EMNLP-IJCNLP 2019. [ACL Anthology](https://aclanthology.org/D19-1605/).

[3] Yan, S.-Q., Gu, J.-C., Zhu, Y., e Ling, Z.-H. (2024). _Corrective Retrieval Augmented Generation_. [arXiv:2401.15884v3](https://arxiv.org/abs/2401.15884v3).

[4] Asai, A., Wu, Z., Wang, Y., Sil, A., e Hajishirzi, H. (2023). _Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection_. [arXiv:2310.11511](https://arxiv.org/abs/2310.11511).

[5] Rashkin, H., et al. (2023). _Measuring Attribution in Natural Language Generation Models_. Computational Linguistics, 49(4), pp. 777–840. [ACL Anthology](https://aclanthology.org/2023.cl-4.2/).

[6] Gao, T., Yen, H., Yu, J., e Chen, D. (2023). _Enabling Large Language Models to Generate Text with Citations_. EMNLP 2023, pp. 6465–6488. [ACL Anthology](https://aclanthology.org/2023.emnlp-main.398/).

[7] Zheng, L., et al. (2023). _Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena_. NeurIPS 2023, Datasets and Benchmarks Track. [arXiv:2306.05685v4](https://arxiv.org/abs/2306.05685v4).
