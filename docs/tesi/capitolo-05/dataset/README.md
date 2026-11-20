# Dataset di valutazione AI Act

Prima annotazione, versione 1.0, per il confronto descritto nel capitolo 5. Tutti i quesiti sono in italiano. Le risposte di riferimento sono parafrasi dei documenti o indicazioni di insufficienza documentale. Gli scenari nominati nei quesiti senza evidenza sono ipotetici.

| File | Quesiti | Uso |
| --- | ---: | --- |
| [Sviluppo](ai-act-dev.json) | 6 | Verifica del flusso e del caso dell’articolo 53 del capitolo 4 |
| [Taratura](ai-act-calibration.json) | 6 | Controllo di impostazioni, tracce, metriche e rubrica |
| [Test](ai-act-test.json) | 24 | Confronto appaiato sulle sei categorie, quattro quesiti per categoria |

Il [manifest](../../../../backend/data/ai_act/manifest.json) identifica la raccolta congelata, le fonti originali e gli hash. Caricare solo gli otto PDF. Il [controllo sintetico già presente](../../../../backend/benchmarks/synthetic.json) serve a verificare la pipeline su due documenti fittizi. Le domande, le risposte attese e le annotazioni restano esterne agli indici e ai prompt. Limitare l’uso delle annotazioni di test ai valutatori dopo il congelamento dei parametri. Gli obiettivi contrassegnati con la stessa famiglia restano nella stessa partizione. Passaggi e articoli possono ricorrere in domande diverse.

## Annotazioni

- `evidence` elenca i passaggi indispensabili. `document` è il nome del PDF, `page` è la pagina fisica a partire da 1 e `quote` è un’ancora compatibile con il testo estratto. Alcune ancore conservano spazi interni introdotti dall’estrattore. Per leggere e giudicare il passaggio, aprire la relativa pagina del PDF.
- `reference_answer` contiene le proposizioni di riferimento. Una seconda lettura dovrebbe confermare sufficienza, versione, modalità di attribuzione e possibili fonti alternative prima della prima valutazione. Registrare e versionare ogni modifica.
- `required_phrases` alimenta un indicatore lessicale. Espressioni parziali, come una radice o un solo termine, tollerano alcune variazioni. Correttezza, completezza e supporto richiedono la rubrica del § 5.7.
- `graph_path` alterna nodi e legami concettuali nei casi multi-hop. Il runner lo riporta negli output. La corrispondenza con gli archi dei grafi estratti va verificata in modo separato.
- `topic_family` identifica l’obiettivo di annotazione e permette di verificare la separazione fra partizioni. Per gli intervalli del § 5.11 possono servire gruppi più ampi, quando diversi obiettivi condividono sostanzialmente gli stessi passaggi. Definire tali gruppi prima di osservare gli esiti.

Nei quesiti senza evidenza, il riferimento è vuoto. Un passaggio relativo al tema può comunque accompagnare un’astensione motivata. L’indicatore lessicale del runner richiede l’assenza di citazioni in questi casi. Per la misura di astensione si applica quindi la rubrica e si rileva separatamente l’eventuale attribuzione erronea di un dato.

## Validazione offline

Da `backend/`, con l’ambiente virtuale del progetto attivo e gli assert Python abilitati:

~~~powershell
$env:PYTHONPATH = (Get-Location).Path
python -B ../docs/tesi/capitolo-05/dataset/validate.py
~~~

Il [report](../audit/dataset-qa.json) registra hash, partizioni, conteggi e corrispondenza delle ancore. La verifica controlla il testo delle pagine. La presenza dei passaggi negli intervalli dei chunk e la sufficienza semantica delle risposte vanno valutate rispettivamente sugli snapshot reali e con una lettura indipendente.

## Esecuzione del confronto

Preparare due raccolte dedicate secondo il § 5.5 e attendere che tutti gli snapshot previsti siano disponibili. Assegnare alle variabili PowerShell `$genericId`, `$domainId` e `$ontologyId` gli UUID reali delle due raccolte e dell’ontologia di dominio approvata. Il runner usa `GRAPH_BENCH_PASSWORD` per il login e facoltativamente `GRAPH_BENCH_USERNAME`. Passare le credenziali tramite l’ambiente locale.

Da `backend/`, dopo sviluppo e taratura, i due comandi coprono le cinque condizioni del retrieval diretto sul test. L’opzione `--answers` abilita anche la chat. Per le repliche usare etichette e percorsi d’uscita distinti.

~~~powershell
$dataset = '../docs/tesi/capitolo-05/dataset/ai-act-test.json'
python -m benchmarks.graph_rag --dataset $dataset --collection-id $genericId --ontology-regime generic --regime vector --regime graph-generic --regime hybrid-generic --top-k 10 --label ai-act-generic-r1 --output ai-act-generic-r1.json
python -m benchmarks.graph_rag --dataset $dataset --collection-id $domainId --ontology-regime domain --expected-ontology-id $ontologyId --regime graph-domain --regime hybrid-domain --top-k 10 --label ai-act-domain-r1 --output ai-act-domain-r1.json
~~~

Associare gli output per ID del quesito e replica. Conservare modalità richiesta ed effettiva, identificativo dell’ontologia attiva e stato del grafo. Il runner interrompe l’esecuzione in caso di errore HTTP o dello stream. Registrare il blocco interrotto e il motivo verificabile prima di un nuovo tentativo. La valutazione semantica, il recupero dei dettagli di costo per modello e l’analisi appaiata richiedono i passaggi del capitolo 5 oltre al runner.
