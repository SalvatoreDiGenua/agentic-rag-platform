# Capitolo 6 - Conclusioni

La tesi ha affrontato la consultazione di raccolte documentali attraverso un sistema RAG conversazionale che può cercare per similarità semantica, seguire relazioni in un grafo e risalire ai passaggi di fonte. Il corpus AI Act ha fornito un banco di prova per domande che richiedono di distinguere versioni di una disposizione, seguire rimandi tra documenti o riconoscere che le fonti non contengono il dato richiesto.

## 6.1 Sintesi dei contributi e dei risultati effettivamente misurati

Il contributo implementativo è il progetto Agentic RAG Platform. Esso conserva il legame tra chunk e pagine del PDF offrendo le modalità Vector, Graph e Hybrid e ad ogni raccolta si può associare un’ontologia di dominio approvata. Il ciclo agentico può ripetere una ricerca quando le evidenze sono insufficienti. La chat mostra le citazioni con i riferimenti alle pagine e riporta lo stato della verifica, così il lettore può controllare da quali passaggi provengono le informazioni (§§ 4.4, 4.7 e 4.9-4.12).

La prova mirata del § 4.7 ha verificato l’attraversamento su un grafo costruito a mano. A partire dall’entità dell’articolo 53, fornita al retriever, la ricerca a un passaggio ha restituito le due evidenze dei rimandi dai capitoli sulla trasparenza e sul diritto d’autore. A due passaggi ha raggiunto anche le due evidenze associate ai temi. Il risultato riguarda i percorsi predisposti per il caso di studio. In una conversazione il recupero degli stessi passaggi dipende anche dall’estrazione degli archi, dall’identificazione dell’entità a partire dalla domanda e dall’ordinamento dei risultati.

Il contributo metodologico comprende un protocollo appaiato e un dataset di 36 quesiti ripartiti fra sviluppo, taratura e test. I controlli offline hanno verificato l’integrità degli otto PDF, per un totale di 430 pagine, la corrispondenza delle 53 ancore testuali con le pagine dichiarate (§ 5.3). La verifica delle ancore riguarda il testo estratto a livello di pagina. La loro reperibilità nei chunk e il supporto delle risposte richiedono le prove di retrieval e di chat.

## 6.2 Risposte alle domande di ricerca

La prova sull’articolo 53 mostra che un passaggio aggiuntivo può recuperare altre evidenze quando il grafo contiene i legami e il retriever dispone dell’entità iniziale. Il confronto con Vector resta aperto. Il protocollo misura, sugli stessi quesiti rispondibili, in quanti casi Hybrid di dominio e Vector recuperano tutte le evidenze attese. Precision@10 e Recall@10 permettono di verificare se gli eventuali guadagni di copertura si accompagnino a una variazione della pertinenza dei primi risultati.

Il confronto fra ontologie parte da una scelta di rappresentazione. Lo schema illustrato nel § 4.7 distingue la sezione che cita, l’articolo citato e il tema trattato. Questo rende interrogabili legami che un vocabolario più generale può rappresentare con minore granularità. L’effetto sulla copertura rimane da misurare con la stessa modalità di retrieval e con indici documentali comparabili. Il controllo semantico delle asserzioni servirà a stabilire se gli archi estratti rispettino il significato e la direzione previsti dal vocabolario.

Le citazioni e lo stato del controllo di grounding rendono osservabile parte del lavoro dell’agente. La valutazione delle risposte deve stabilire se l’agente usa le evidenze trovate, se le associa alla proposizione pertinente e se segnala una lacuna quando le fonti sono insufficienti. Il giudizio esterno previsto nel § 5.7 permette di valutare questi aspetti anche quando la verifica interna si conclude con esito positivo. Le misure appaiate sulle risposte e sui casi di astensione sono ancora da produrre.

## 6.3 Compromessi fra qualità, costo, affidabilità e complessità del sistema

Vector richiede l’indice degli embedding mentre Graph usa snapshot compatibili, costruiti a partire da entità e relazioni estratte, identificando un punto di partenza per l’attraversamento. Nel regime di dominio, l’approvazione dello schema e la reindicizzazione aggiungono lavoro quando il vocabolario cambia. Il costo di costruzione e aggiornamento si sostiene prima delle interrogazioni. Il beneficio atteso è il recupero di passaggi pertinenti che restano fuori dal ranking vettoriale. La sua frequenza sul corpus resta da misurare.

Hybrid può fondere i due ranking quando entrambi forniscono risultati. Quando un canale manca il servizio può restituire evidenze dall’altro. Il fallback mantiene disponibile la ricerca su un solo canale. Nel confronto si conta quante richieste hanno usato entrambi i canali e quante hanno prodotto risultati da uno solo (§ 5.9).

Le ricerche successive e il controllo della risposta richiedono chiamate che possono aumentare latenza e consumo di token. Il prototipo vincola l’esecuzione con budget e timeout (§§ 3.8 e 4.11). Un budget più ampio consente ulteriori tentativi che possono prolungare l’attesa anche quando la raccolta non contiene altre evidenze pertinenti. Il compromesso si valuta affiancando qualità delle risposte, frequenza di astensione, latenza e costi per la configurazione effettivamente usata.

## 6.4 Limiti e sviluppi futuri

Il test comprende 24 quesiti, in particolare con quattro casi per categoria si possono descrivere gli esiti mentre le differenze fra categorie restano incerte. Le annotazioni attendono una revisione indipendente, in particolare per la sufficienza degli estratti e per i passaggi alternativi che un controllo testuale può escludere. Il corpus copre documenti istituzionali sull’AI Act con quesiti in italiano e fonti in italiano e in inglese. La trasferibilità a raccolte meno strutturate richiederebbe una verifica su documenti e domande diversi.

La priorità è completare la valutazione del capitolo 5. Dopo la revisione delle annotazioni, occorre congelare corpus, snapshot, versioni dei modelli e parametri di esecuzione. Il confronto appaiato sulle cinque configurazioni deve conservare errori e fallback, così da distinguere il contributo del grafo da quello dei percorsi alternativi. L’esame dei casi discordanti può localizzare la perdita di una prova nella catena che va dalla pagina del PDF alla citazione in risposta.

Le ablazioni previste modificano singolarmente il planner, il reranking e la profondità di attraversamento. Il confronto tra LangGraph e LangChain richiede una prova separata poiché cambia il modo in cui l’agente decide quando cercare e quando concludere. Un’estensione successiva riguarda le conversazioni a più turni. Una domanda di seguito può riferirsi al documento, all’obbligo o alla versione citati in precedenza. Per valutare la riformulazione in questi casi occorre annotare anche i riferimenti tra i turni e verificare se le citazioni della risposta rimandano alla fonte intesa dall’utente.
