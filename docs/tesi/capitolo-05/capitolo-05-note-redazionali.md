# Note redazionali del capitolo 5

Il capitolo segue le sezioni 5.1–5.13 dell’indice e il workflow 2.0 in modalità `writing_and_revision`. Il [registro delle evidenze](capitolo-05-evidenze.json) indica quali affermazioni derivano dai PDF e dal codice, quali configurazioni sono proposte e quali riscontri sperimentali mancano.

| Sezioni | Funzione | Controllo |
| --- | --- | --- |
| 5.1–5.2 | Collegare le domande di ricerca a misure e condizioni replicabili. | Il confronto principale ha un esito primario e mantiene costante il percorso agentico. Le versioni runtime sono da rilevare durante l’esecuzione. |
| 5.3–5.4 | Descrivere i due corpus, le unità annotate e le categorie. | Validazione offline della struttura dei tre split, dei PDF, degli hash e delle 53 ancore. |
| 5.5–5.7 | Definire confronto appaiato, metrica di retrieval e rubrica di risposta. | Controllo del comportamento del runner sui riferimenti vuoti, del reranking richiesto e della differenza fra corrispondenza lessicale, grounding e supporto. |
| 5.8–5.10 | Valutare ontologia, costi, fallback e contributo dei componenti. | Controllo sul codice di limiti del confronto strutturale, conteggi, denominatori e opzioni di esecuzione. |
| 5.11–5.13 | Definire la presentazione dei risultati, i casi da esaminare e le minacce alla validità. | Le sezioni riportano il piano di analisi. Servono output appaiati per presentare risultati e rispondere alle domande di ricerca. |

## Revisione scientifica ed editoriale

- Il corpus comprende otto PDF con hash distinti, 430 pagine e 7 843 615 byte. Il controllo offline ha usato il modello `Dataset` e la funzione di matching del runner sui testi prodotti dall’estrattore applicativo. Tutte le 53 ancore corrispondono alla pagina dichiarata. Il [rapporto](audit/dataset-qa.json) contiene gli hash delle partizioni finali. Le differenze di segmentazione delle parole nei PDF sono state assorbite nelle ancore. La coesistenza della stessa ancora in un chunk idoneo dipende dall’indicizzazione concreta.
- L’annotazione iniziale, assistita da IA, richiede una verifica documentale indipendente della sufficienza semantica. Il controllo di stringhe non certifica supporto, completezza, validità legale o reperibilità dei documenti. Le 24 domande di test sono adatte a un confronto descrittivo iniziale. Le stime per categoria avranno quattro osservazioni e gli intervalli del contrasto principale saranno esplorativi.
- Il punto più esposto a confondimento è il confronto fra raccolte. Si richiede la parità del ramo vettoriale e la verifica degli snapshot in ciascun regime. Gli stati del grounding appartengono agli output dell’agente. La rubrica valuta separatamente l’attribuzione e la correttezza.
- La revisione editoriale ha controllato la funzione dei paragrafi, i raccordi con i quattro capitoli precedenti, i termini tecnici, la numerazione e la corrispondenza tra le sezioni e l’indice. `li-human` ha restituito una proposta limitata a tipografia e apostrofi, conservati secondo l’uso nei capitoli italiani. Il [rapporto](audit/li-human.txt) registra i due esiti euristici. Nessun punteggio è stato usato come soglia di revisione scientifica.
- Le fasi facoltative S09–S11 per marcatori e riscrittura statistica sono state attivate il 20 novembre 2026 su richiesta dell’autore. Non sono state eseguite revisione sistematica, schede di nuovi articoli, confronto con l’autore sul disegno o generazione di schemi. Il capitolo deriva la metodologia dal codice e dalle fonti del corpus. La normale ricerca sulle fonti primarie ha verificato l’identità degli atti e le note di riuso.
- WordCraft MCP non è disponibile nella sessione. L’esportazione usa il runtime documentale locale, con il capitolo 2 come base e gli stili del capitolo 4 per applicare il profilo tipografico del workflow. In assenza di LibreOffice, Microsoft Word ha esportato la copia di verifica in PDF e PDFium ha rasterizzato le dieci pagine, tutte ispezionate. Il [report DOCX](audit/docx-qa.json) registra la corrispondenza con il Markdown, i collegamenti e la verifica visiva.
- I test esistenti del runner sono passati con `python -B -m pytest -q -p no:cacheprovider tests/test_graph_benchmark.py` da `backend/`. Risultato: 22 test passati e 13 avvisi di deprecazione da LangSmith.

## Audit trasversale parziale

La pipeline di retrieval diretto riprende chunk, top-k e reranking dei §§ 1.6–1.9. I tre modi di retrieval e i due vocabolari applicano le distinzioni dei §§ 2.5–2.9. Stati di verifica, astensione e giudizio esterno sono coerenti con il capitolo 3. La dimostrazione di attraversamento del § 4.7 è usata come caso di sviluppo e rimane distinta dalle misure sul grafo estratto. La raccolta operativa osservata nel capitolo 4 non è assunta come ambiente congelato dell’esperimento.

La fase S15 rimane parziale perché mancano il capitolo 6 e gli esiti appaiati. I riferimenti [1]–[3] hanno numerazione locale. La bibliografia unificata sarà verificata sull’elaborato assemblato.

## Decisioni proposte per il protocollo

Le scelte introdotte in questa bozza sono le partizioni 6/6/24, k pari a 10, profondità iniziale pari a due, LangGraph con comprensione opzionale disattivata nel confronto principale, tre repliche di chat e campione semantico fino a 40 archi per regime. Il dataset e il capitolo sono disponibili per revisione dell’autore. Restano da congelare configurazione runtime, annotazioni indipendenti e dettagli di campionamento prima della campagna.

## Integrazione dei quesiti nel capitolo

I §§ 5.1 e 5.13 esprimono obiettivi e ipotesi in prosa. Il § 5.3 contiene tre blocchi JSON con i 36 quesiti e le 53 ancore, estratti dai file di sviluppo, taratura e test. Ogni blocco riporta identificativo, categoria, domanda ed evidenze. I codici dei PDF corrispondono alla tabella 5.1. La proiezione conserva alla lettera le domande, le ancore e le pagine. L’area relativa al codice è stata esclusa dal controllo editoriale con [li-human](audit/li-human.txt).

Il DOCX aggiornato è stato confrontato con il Markdown e renderizzato in Word. Sono state ispezionate tutte le 16 pagine, comprese le pagine 4–9 dei blocchi JSON. Il [confronto testuale](audit/integrazione-dataset.diff) e il [rapporto DOCX](audit/docx-qa.json) registrano la revisione.

Nel Word, i blocchi JSON delle pagine 4–9 hanno sfondo antracite, testo chiaro e chiavi in azzurro. Il confronto con la versione precedente conferma la corrispondenza del contenuto. La verifica di impaginazione è registrata nel rapporto DOCX.

## Revisione editoriale con quattro skill

Stop Slop ha guidato la revisione delle introduzioni, dei raccordi ripetuti e delle frasi con azioni poco concrete. La rilettura qualitativa del candidato ha assegnato 9/10 alla chiarezza diretta, 8/10 al ritmo, 9/10 al rispetto del lettore, 8/10 alla naturalezza e 9/10 alla densità. La scheda `eval.md` di No AI Slop è stata usata per ricontrollare portata, struttura, coerenza, forme ridondanti e registro. Humanizer ha guidato il controllo dei richiami al capitolo stesso e degli incipit ripetitivi. La revisione riguarda 14 paragrafi e conserva le cautele metodologiche e il registro accademico.

Gli script locali `humanize.py` e `detect.py` sono stati eseguiti sulla sola prosa. Il punteggio euristico passa da 37,4 a 37,8, con esito `FLAGGED` in entrambe le versioni. La proposta automatica riguarda un trattino e 70 apostrofi tipografici. Si conserva la tipografia italiana già adottata nella tesi. Il punteggio non è usato per inferire la paternità del testo.

Il [confronto testuale](audit/revisione-editoriale.diff) mostra gli interventi. Il [rapporto li-human](audit/li-human.txt) registra i confronti effettivi. Nel Word sono state ispezionate le otto pagine cambiate. Le altre otto corrispondono al rendering precedente, comprese tutte le pagine con i blocchi JSON.

## Controllo Layer A e Layer B

La skill `remove-ai-marks` è stata eseguita sul Markdown del capitolo con il servizio 0.7.0. Il Layer A, applicato prima e dopo la riscrittura, non ha trovato metadati AI, C2PA, frontmatter sospetto o carrier Unicode e non ha modificato il file. Il Layer B `openai-compatible`, con strategia `paraphrase@0.8`, ha prodotto varianti per 42 blocchi di prosa. Titoli, tabelle, riferimenti e i tre blocchi JSON sono stati esclusi dalla riscrittura.

Le 42 varianti sono state respinte al confronto editoriale: alcune aumentavano la forza delle affermazioni, altre riducevano la precisione terminologica o introducevano errori grammaticali. Il candidato finale coincide quindi byte per byte con il sorgente revisionato. Il [rapporto completo](audit/remove-ai-marks-layer-a-b-2026-11-20/wm-summary.json) conserva preflight, rilevamenti, hash, controlli strutturali e limiti; la [proposta grezza](audit/remove-ai-marks-layer-a-b-2026-11-20/wm-layer-b-raw-candidate.md) è conservata soltanto per audit. Gli esiti MarkLLM sono specifici della configurazione KGW locale e la stilometria è euristica; nessuno dei due prova la paternità del testo o l’assenza di marcature proprietarie.
