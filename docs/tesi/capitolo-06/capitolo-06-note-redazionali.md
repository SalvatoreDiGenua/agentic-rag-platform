# Note redazionali del capitolo 6

Il capitolo segue le quattro sezioni dell’indice e il workflow 2.0 in modalità `writing_and_revision`. La stesura parte dai contributi documentati nei capitoli 4 e 5. Le risposte empiriche attendono gli output del confronto principale.

| Sezione | Funzione | Evidenze e limiti |
| --- | --- | --- |
| 6.1 | Ricondurre i contributi all’obiettivo della tesi e riportare i riscontri disponibili. | Prototipo e prova mirata del § 4.7. Dataset e controlli documentali del § 5.3. |
| 6.2 | Riprendere le tre domande del § 5.1 in prosa. | Chiarire per ciascuna che cosa è osservabile e quale confronto manca. |
| 6.3 | Spiegare i costi e i compromessi che discendono dall’architettura. | Meccanismi e oneri operativi documentati. L’entità dei benefici e dei costi rimane da misurare. |
| 6.4 | Ordinare i limiti e il lavoro sperimentale successivo. | Validità delle annotazioni, ampiezza del campione, stabilità dell’ambiente e copertura dei turni conversazionali. |

## Evidenze e revisione scientifica

- Il [registro delle evidenze](capitolo-06-evidenze.json) localizza i riscontri nel sorgente, nel caso di studio del capitolo 4 e nella valutazione del capitolo 5. La prova sull’articolo 53 usa archi costruiti a mano e un seme esplicito. È un riscontro sull’attraversamento e appartiene al set di sviluppo. Le conclusioni sul recupero automatico e sulla qualità della chat attendono il confronto delle cinque configurazioni.
- È stata ripetuta la validazione offline del dataset AI Act. Il controllo ha confermato otto PDF, 430 pagine, 36 quesiti e 53 ancore localizzate. I 22 test esistenti del runner sono passati. L’esecuzione ha riportato 13 avvisi di deprecazione da LangSmith. Questi controlli riguardano il materiale sperimentale e il software di valutazione.
- La revisione ha controllato i denominatori delle metriche, il confine tra risultato osservato e ipotesi e le implicazioni dei fallback. La priorità assegnata alla revisione indipendente del dataset e al confronto principale segue il capitolo 5.

## Revisione editoriale

Stop Slop ha guidato la revisione delle introduzioni e delle frasi con azioni poco concrete. La valutazione qualitativa del candidato è 44/50, con punteggi di 9/10 per chiarezza diretta, 8/10 per ritmo, 9/10 per rispetto del lettore, 9/10 per naturalezza e 9/10 per densità. La scheda `eval.md` di No AI Slop è stata usata per ricontrollare portata, struttura e registro. Humanizer ha guidato il controllo delle ripetizioni e dei rinvii al capitolo stesso. Il [confronto testuale](audit/revisione-editoriale.diff) mostra gli interventi sulla prima stesura.

Gli script locali `humanize.py` e `detect.py` sono stati applicati alla prosa. Il punteggio euristico passa da 46,8 a 46,5. Entrambe le versioni riportano `FLAGGED`. La proposta automatica cambia 28 apostrofi tipografici e un trattino. Si conserva la tipografia italiana della tesi. Il [rapporto li-human](audit/li-human.txt) registra il controllo della versione effettivamente consegnata.

## Esportazione e audit trasversale

Il Word riprende la tipografia del capitolo 5. WordCraft MCP non è disponibile nella sessione. L’esportazione è stata verificata con Microsoft Word e PDFium. Il testo coincide con il Markdown e tutte le tre pagine sono state ispezionate. I riscontri sono nel [rapporto DOCX](audit/docx-qa.json).

L’audit di continuità ha confrontato il capitolo con l’obiettivo dell’introduzione e i cinque capitoli precedenti. Il lessico del retrieval riprende i capitoli 1 e 2. La distinzione tra citazioni, grounding e correttezza segue il capitolo 3. La prova del capitolo 4 conserva lo stesso perimetro nel capitolo 6. Ipotesi, confronto principale e sviluppi seguono i §§ 5.1 e 5.5–5.13. La verifica S15 resta parziale per le conclusioni empiriche e per la bibliografia dell’elaborato assemblato.

Le fasi facoltative S09–S11 sono state attivate il 20 novembre 2026 su richiesta dell’autore. La stesura delle conclusioni usa le fonti già documentate e la validazione locale. Il capitolo è disponibile per la revisione dell’autore.

## Controllo Layer A e Layer B

La skill `remove-ai-marks` è stata eseguita sul Markdown del capitolo con il servizio 0.7.0. Il Layer A, applicato prima e dopo la riscrittura, non ha trovato metadati AI, C2PA, frontmatter sospetto o carrier Unicode e non ha modificato il file. Il Layer B `openai-compatible`, con strategia `paraphrase@0.8`, ha prodotto varianti per 13 blocchi di prosa; le cinque intestazioni sono rimaste escluse dalla riscrittura.

Le 13 varianti sono state respinte al confronto editoriale. Fra i problemi rilevati figurano la sostituzione di “articolo 53” con “documento 53”, l’alterazione di una cautela statistica e forme grammaticalmente errate. Il candidato finale coincide quindi byte per byte con il sorgente revisionato. Il [rapporto completo](audit/remove-ai-marks-layer-a-b-2026-11-20/wm-summary.json) conserva preflight, rilevamenti, hash, controlli strutturali e limiti; la [proposta grezza](audit/remove-ai-marks-layer-a-b-2026-11-20/wm-layer-b-raw-candidate.md) è conservata soltanto per audit. MarkLLM è specifico della configurazione KGW locale e la stilometria è euristica: nessuno dei due controlli prova la paternità del testo o l’assenza di marcature proprietarie.
