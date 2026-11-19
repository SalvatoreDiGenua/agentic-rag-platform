# Note redazionali del capitolo 2

## Piano registrato prima della stesura

Data: 17 novembre 2026. Workflow 1.1.0. Ambito: capitolo teorico di una tesi sperimentale di AI Engineering. Lettore: conosce RAG e vettori dal capitolo 1; non si assume conoscenza del Semantic Web. Stato: bozza da redigere e sottoporre all'autore, non testo approvato dal relatore.

Obiettivo: spiegare come si passa dal testo a entità e relazioni, quale semantica aggiungono RDF/RDFS/OWL, e come il grafo può guidare il recupero di evidenze. Confine: nessuna superiorità empirica dichiarata e nessun giudizio di conformità normativa. Esempio ricorrente inventato su procedure, categorie e requisiti; non è una traduzione dell'AI Act.

| Sezione | Funzione e tesi centrale | Evidenze previste | Raccordo |
| --- | --- | --- | --- |
| 2.1 | Separare menzione, entità e identità prima di costruire relazioni. | Esempio dichiarato; RDF Concepts per identificatori. | Dal testo al modello. |
| 2.2 | Definire triple, termini RDF e Turtle attraverso un esempio completo. | W3C RDF Concepts e Turtle. | Dalla sintassi alla semantica. |
| 2.3 | Distinguere istanze, classi e proprietà; chiarire domain/range, mondo aperto e identità. | W3C RDFS e OWL Primer. | Dal modello all'interrogazione. |
| 2.4 | Mostrare una query e il ritorno alla fonte; la provenienza non basta a garantire supporto. | SPARQL e PROV-O. | Necessità di uno schema stabile. |
| 2.5 | Motivare ontologia generica/di dominio e versionamento riproducibile. | OWL Primer; sintesi progettuale esplicita. | Coerenza prima delle inferenze. |
| 2.6 | Distinguere regole OWL-RL, verità documentale e validazione SHACL. | OWL Profiles e SHACL. | Inferenza distinta dall'attraversamento. |
| 2.7 | Formalizzare seed, espansione limitata e risoluzione delle evidenze. | Modello procedurale illustrativo; codice graph_retrieval. | Altra scala: sintesi di comunità. |
| 2.8 | Descrivere la famiglia di Edge et al. senza equipararla al prototipo. | Articolo v2, metodo e limiti; nessun numero sperimentale trasferito. | Combinare percorsi senza confonderli. |
| 2.9 | Spiegare fusione RRF su unità comuni e punteggi non probabilistici. | Articolo RRF; implementazione _fuse. | Condizioni di valutazione. |
| 2.10 | Delimitare benefici, rischi e confronti da svolgere. | Sintesi motivata di definizioni e vincoli precedenti. | Capitolo 3: decisioni e affidabilità. |

Visuali pianificate: figura 2.1 con entità, categoria, requisito e fonte; tabella 2.1 di distinzione dei livelli; tabella 2.2 di confronto degli approcci; tabella 2.3 con esempio numerico RRF. Formule: tripla/grafo RDF, conseguenza di sottoclasse, chiusura per regole, insieme raggiungibile e RRF. Codice: Turtle e SPARQL, solo dimostrativi.

Metodo di revisione: quattro passaggi (argomento, evidenze, prosa, integrità dei file), con moduli paper-review su AI/LLM e notazione. Fonti controllate dall'assistente da distinguere dalla conferma umana richiesta per la versione di consegna. Niente revisione sistematica della letteratura né generazione di immagini tramite servizi esterni.

## Fonti e ambito della ricerca

Sono stati consultati standard W3C nelle edizioni citate e i due lavori centrali su GraphRAG e RRF. Il registro `capitolo-02-evidenze.json` collega 59 paragrafi a fonti, codice o ragionamenti illustrativi. Le letture sono mirate alle proposizioni usate: non è una revisione sistematica né un audit integrale degli standard. Nessuna fonte ha stato `author_confirmed`.

La ricerca ha usato gli strumenti web nativi. Le indicazioni di `research-lookup` sono state adattate al reperimento mirato delle fonti: il backend Parallel CLI non è disponibile nel PATH e non è stato eseguito. Non sono state attivate API a pagamento, importazioni Zotero/Obsidian/NotebookLM o ricerche profonde. Il tentativo di reperire un ulteriore articolo da un identificatore arXiv ricordato ha restituito un lavoro estraneo al tema: escluso, senza usarlo come evidenza. DOI ACM e API Crossref non erano accessibili tramite lo strumento web; la formula RRF è stata letta nel PDF dell'autore. I metadati editoriali della bibliografia restano da confermare nella revisione umana.

### Schede dei lavori centrali

**Edge et al., arXiv:2404.16130v2.** Lettura mirata: abstract, introduzione, metodo §§3.1.3–3.1.6, condizioni §4.1 e limiti §6.1; non audit completo di risultati e supplementi.

1. Perché: affrontare domande globali sul corpus (§1; supported).
2. Obiettivo: sintesi guidata dalla domanda (§1; supported).
3. Metodo: grafo e sintesi di comunità (§3.1; supported).
4. Risultati: nessuna stima numerica trasferita nel capitolo (limite deliberato).
5. Conclusioni: utilità nel compito studiato (§7; supported).
6. Da conservare: distinguere questa famiglia dal recupero locale (analyst_inference).
7. Limiti: generalizzazione ad altri domini da valutare (§6.1; supported).

**Cormack et al., SIGIR 2009.** Lettura del PDF dell'autore, due pagine: formula §1 e discussione §2; nessuna replica degli esperimenti.

1. Perché: combinare ordinamenti (§1; supported).
2. Obiettivo: valutare RRF (§1; supported).
3. Metodo: somma di contributi reciproci (§1; supported).
4. Risultati: confronti sulle raccolte studiate; nessuna prestazione trasferita (pp. 1–2; supported).
5. Conclusioni: fusione indipendente dalle scale originali (§2; supported).
6. Da conservare: distinguere punteggio e correttezza (analyst_inference).
7. Limiti: applicabilità al prototipo non sperimentata qui (unknown).

### Matrice di confronto per la scrittura

Adattamento locale di `literature-triage-matrix`: la matrice è conservata con le note del capitolo, senza creare un secondo registro `.research`.

| Fonte | Domanda e metodo | Evidenza letta | Limite per la tesi | Uso |
| --- | --- | --- | --- | --- |
| Edge et al. v2 | Domande globali; comunità e sintesi | Sezioni sopra localizzate | Nessun trasferimento automatico al corpus AI Act | Confronto architetturale §2.8 |
| Cormack et al. | Combinazione di ranking; RRF | Formula e discussione nel PDF | Non dimostra vantaggi sul prototipo | Metodo di fusione §2.9 |

## Revisione sostanziale e chiusura

Profilo `paper-review`: scientifico generale; modalità stesura e revisione autorizzate; fase developmental. Moduli selezionati: `ai-llm-computational` per separare architettura e prestazione; `display-notation-provenance` per formule ed esempio RRF. Non applicati moduli clinici, inferenza statistica sui risultati del prototipo o revisione sistematica.

| Passaggio | Riscontro localizzato | Esito e limite |
| --- | --- | --- |
| Argomento | §§2.1–2.4 introducono identificazione, sintassi, semantica e query prima del recupero | Percorso riletto; esempio mantenuto coerente. |
| Evidenze | §§2.3 e 2.6 distinguono domain/range, inferenza e validazione | Evitata l'equivalenza fra OWL e controllo dei campi; SHACL non attribuito al prototipo. |
| Ambito delle conclusioni | §§2.7–2.10 distinguono visita del grafo, conseguenza logica, fusione e qualità della risposta | Nessuna superiorità di GraphRAG o dell'ontologia di dominio dichiarata. |
| Prosa | Raccordi fra §§2.2–2.3, 2.6–2.7 e 2.10–capitolo 3 | Lettura simulata da lettore con basi RAG: termini introdotti prima dell'uso; nessuna nuova approvazione umana dichiarata. |
| Notazione | Cinque formule, definizioni nei paragrafi adiacenti | Soggetto/predicato/oggetto; classi/individuo; indice di materializzazione; hop; costante RRF distinti. |
| Esempi | Listati 2.1–2.2 e tabella 2.3 | Parsing Turtle, query SPARQL e calcolo RRF eseguiti: 7 triple e un risultato atteso. Report `audit/examples-validation.json`. |
| Integrità del DOCX | 12 pagine, 5 equazioni OMML, 3 tabelle, 1 figura, 11 hyperlink | Testo e celle confrontati con l'importazione; nessun token tecnico residuo o LaTeX non convertito. |

Controllo dei punti ciechi alla chiusura: il cammino di due archi non costituisce una regola di applicabilità; una categoria modellata come individuo non diventa una sottoclasse; una fonte rintracciabile può non sostenere la relazione; più classi o hop non garantiscono migliore recupero; la modalità richiesta può differire da quella effettiva. Questi confini sono espliciti nel testo. Coperti i controlli pertinenti al capitolo; fuori ambito esiti della raccolta in elaborazione, conformità legale e benchmark reali.

## Controlli remove-ai-marks

Il servizio locale HTTP, versione 0.7.0, ha risposto a `/health`, `/capabilities` e `/openapi.json`. Eseguiti `/inspect`, `/detect` sulla sola prosa con nome logico `.txt`, `/clean` sul Markdown e controlli successivi. Le due copie pulite sono identiche byte per byte al candidato; nessun carattere o metadato è stato rimosso. Ispezione Unicode: zero elementi sospetti segnalati. Opzioni conservative: NFKC e sostituzioni aggressive disabilitate.

MarkLLM KGW è stato effettivamente eseguito, insieme alla stilometria; Gumbel e `claude-text` risultano indisponibili. Il report originale conserva punteggio, soglia, modello e configurazione: un esito negativo riguarda solo la configurazione KGW locale e non dimostra paternità umana o assenza di altre marcature. La parafrasi statistica Layer B è stata valutata e non eseguita: si mantiene la revisione editoriale mirata senza una riscrittura automatica estesa. Questa scelta non equivale all'esecuzione del backend Layer B.

Sul DOCX è stata eseguita l'ispezione del contenitore: nessun marcatore segnalato e nessuna pulizia applicata. Il sottocontrollo `c2patool` segnala formato non supportato; non è registrato come controllo superato. Audio, video e rimozione di watermark sulle immagini non sono pertinenti a questo capitolo.

## Resa Word e stato della consegna

Conversione e rendering eseguiti attraverso il server MCP WordCraft locale. Il renderer della skill `documents` non ha potuto operare perché manca `soffice.exe` nel PATH; il workflow ammette il fallback documentato. Tutte le 12 pagine del rendering WordCraft sono state aperte e ispezionate. Le tre tabelle e i listati risultano interi; formula RRF, pedici, simboli di insieme e figura sono leggibili. Non è stata verificata la resa in Microsoft Word o LibreOffice.

Stato: bozza completa disponibile in Markdown e DOCX per la revisione dell'autore. Da armonizzare nella tesi completa: numerazione bibliografica e numeri di pagina; da confermare con il relatore: requisiti tipografici dell'università e formulazione finale. Nessuna modifica al capitolo 1, all'indice o al codice applicativo.


## Revisione li-human del 17 novembre 2026

Revisione editoriale applicata ai file Markdown e DOCX; report corrente in `audit/li-human-2026-11-17/revision-summary.json` e riepilogo comune in `../revisione-li-human-capitoli-01-02.md`. Hash, confronti prima/dopo, originali, controlli del contenitore e rendering sono registrati per la nuova versione. I report precedenti con hash diversi sono storici. Il pannello locale conserva il verdetto FLAGGED, senza qualificarlo come prova di paternità. Equazioni, dati, riferimenti e significato tecnico preservati; nessuna nuova verifica integrale della letteratura.

## Integrazione sull’architettura applicativa del 19 novembre 2026

**Perimetro.** Nuovo §2.10 con Figura 2.2 e Tabella 2.4. I percorsi locale, ibrido vettore–grafo e globale a comunità riprendono §§2.7–2.9 e il riferimento [10]. La tabella usa la documentazione Neo4j sul retriever VectorCypher [12], la guida Bedrock alla costruzione del grafo con Neptune Analytics [13] e la guida di GraphDB a SPARQL [14]. Il progetto Microsoft GraphRAG [15] documenta l’implementazione open source a comunità. I limiti passano dal precedente §2.10 al §2.11.

**Revisione.** Workflow 2.0 in modalità `revised_existing` per il capitolo e `writing_and_revision` per il nuovo §2.10. Lettura per paragrafi e per sezione con `academic-writing-skills` e `scientific-writing`, poi verifica scientifica con `paper-review` e confronto mirato con `revisione-prosa-tecnica`. Schemi originali composti localmente. Verificati i rimandi nell’indice e la continuità con i capitoli 3 e 4. I rimandi nelle note storiche si riferiscono alle versioni indicate nelle stesse note.

**Controlli.** Confronto dei passaggi aggiunti fra Markdown e Word e controllo strutturale degli elementi preesistenti. Rendering Microsoft Word e ispezione delle 14 pagine, con maggiore ingrandimento per le aree modificate. Hash del candidato in `../stato-redazione.json`. [Diff dei Markdown](C:/Users/Salvatore%20Di%20Genua/.codex/visualizations/2026/11/19/01a1f5ce-a142-7ea3-ad55-082125c0ddd0/qa-tesi-architetture/diff-architetture-tesi.patch). I controlli precedenti di `li-human`, `humanizer` e `remove-ai-marks` si riferiscono agli hash registrati all’epoca. I controlli di marcatura e l’audit globale S15 restano fuori dal perimetro di questa revisione.

## Allineamento della numerazione del 19 novembre 2026

Il rimando del §2.10 all’architettura RAG ora indica il §1.3 del capitolo 1. Controllati il diff, la struttura dei DOCX e l’impaginazione in Microsoft Word. I numeri nelle note storiche identificano le sezioni delle versioni cui si riferiscono.

## Applicazione delle correzioni approvate del 19 novembre 2026

Precisato l’uso dell’inversa hasPart/partOf nel §2.6. Delimitata la modalità effettiva Vector ai casi pertinenti del §2.9. Nel §2.10 e nella Figura 2.2 distinti i passaggi originali dalle sintesi usate nella ricerca globale. Snellito il rinvio alla Tabella 2.4. Verificati il diff, la corrispondenza con Word, gli elementi preesistenti e l’impaginazione del nuovo candidato. Gli hash sono nel registro di redazione. La verifica riguarda le correzioni approvate in questa tornata.

## Applicazione delle proposte stilistiche approvate

Applicate le quattro modifiche ai §§2.1, 2.4, 2.8 e 2.11. Verificati i passaggi in Markdown e Word e confrontata l’impaginazione del DOCX in Microsoft Word. Il controllo locale li-human sul campione finale riporta FLAGGED e un punteggio di 35,6 in entrambi i formati. Il registro riporta gli hash dei file consegnati. I punteggi sono euristiche locali sulla prosa campionata.
