# Note redazionali del capitolo 3

## Piano prima della stesura

19 novembre 2026. Modalità `writing_and_revision` del workflow 2.0, con il workflow 1.6 come riferimento. Il lettore conosce già recupero vettoriale, provenienza e GraphRAG. Il capitolo spiega come il sistema decide se e dove cercare, come usa l'esito della ricerca e su quali basi consegna una risposta. I dettagli d'integrazione spettano al capitolo 4. Le misure spettano al capitolo 5.

| Sezione | Progressione prevista | Evidenza |
| --- | --- | --- |
| 3.1 | Sequenza fissa → stato del turno → azione condizionata dalle osservazioni. | ReAct e flussi del prototipo. |
| 3.2 | Perimetro documentale → selezione iniziale → ambiguità del dominio. | Servizio di routing e dipendenza del retrieval. |
| 3.3 | Riferimento conversazionale → domanda autonoma e query → identità nel grafo. | CANARD, servizio di interpretazione e schemi del planner. |
| 3.4 | Primo recupero → diagnosi → tentativo mirato. | CRAG, Self-RAG e politica di ricerca. |
| 3.5 | Pertinenza locale → copertura congiunta → passaggio alla stesura. | Servizio di valutazione delle evidenze, esempio Aurora. |
| 3.6 | Bozza → supporto → attribuzione e riferimenti alla fonte. | AIS, ALCE e verifica con attribuzione. |
| 3.7 | Correzione → risposta parziale → astensione o verifica indisponibile. | Uscite di verifica, finalizzazione e persistenza. |
| 3.8 | Limiti di azione → tempo residuo → condizioni di arresto. | Configurazione e controlli runtime. |
| 3.9 | Transizioni esplicite → scelta delle chiamate → vincoli comuni. | Implementazioni LangGraph e LangChain. |
| 3.10 | Limiti del giudice → distinzione fra tracciabilità, supporto e correttezza → verifica sperimentale. | AIS, ALCE e MT-Bench come riferimenti metodologici. |

L'esempio fittizio di Aurora riprende la procedura del capitolo 2 e introduce un'eventuale eccezione per illustrare copertura e supporto. Una tabella in §3.7 collega esiti e conseguenze per la risposta. Il capitolo usa la numerazione bibliografica locale dei capitoli precedenti. L'esempio e le implicazioni progettuali restano illustrativi. Per eventuali decisioni dell'autore su benchmark, risultati e contributi originali si rimanda alle fasi dedicate.

## Evidenze consultate

| Riferimento | Passaggio consultato | Affermazione sostenuta |
| --- | --- | --- |
| [1] ReAct | Fig. 1 e testo introduttivo nel PDF | Le azioni ricevono osservazioni che orientano le decisioni successive. |
| [2] CANARD | Introduzione e definizione del compito nel PDF | La riscrittura rende autonoma la domanda preservandone la risposta. |
| [3] CRAG | §4.3 e algoritmo 1, versione 3 | Il giudizio sul recupero può attivare raffinamento o ricerca esterna. |
| [4] Self-RAG | §3.1–3.2 e tabella 1 nel PDF | I token di riflessione permettono decisioni di recupero e critica nell'output del modello addestrato. |
| [5] AIS | Introduzione e definizione del quadro di attribuzione, §3 | Il supporto è valutato rispetto a una fonte identificata. |
| [6] ALCE | §3.3 e figura 3 nel PDF | Copertura delle affermazioni e contributo dei riferimenti sono dimensioni distinte. |
| [7] MT-Bench e Chatbot Arena | Sezione sui limiti dei giudici e appendice D.2–D.3 del PDF, versione 4 | I bias osservati motivano un controllo specifico del giudice. I valori misurati nello studio restano riferiti al suo compito. |

I riferimenti bibliografici completi sono nel [capitolo](capitolo-03-agentic-rag-affidabilita-risposte.md). Per il codice, la ricognizione ha usato i file della copia di lavoro con base Git `be078df`.

| Sezioni | Evidenze nel repository |
| --- | --- |
| 3.1–3.2 | Il [servizio di routing](../../../backend/app/services/collection_routing.py) espone scelta manuale, esiti di classificazione e persistenza della raccolta. La [dipendenza di retrieval](../../../backend/app/dependencies/retrieval.py) applica il perimetro documentale. |
| 3.3–3.4 | Il [planner](../../../backend/app/services/query_understanding.py) valida le identità e prevede il ripiego sulla query iniziale. La [politica di ricerca](../../../backend/app/agents/search_policy.py) gestisce le varianti, gli aspetti mancanti e l'arresto dei tentativi equivalenti. |
| 3.5–3.6 | Lo [strumento di valutazione](../../../backend/app/agents/tools/grade_retrieved_chunks.py) tratta pertinenza e copertura. Il [servizio di validazione](../../../backend/app/services/validation.py) chiede supporto per affermazione. Il [contesto del turno](../../../backend/app/agents/context.py) registra copertura e attribuzioni valide. |
| 3.7–3.8 | Lo [strumento di grounding](../../../backend/app/agents/tools/check_answer_grounding.py) applica i limiti e verifica l'eventuale versione ridotta. Il [servizio di conversazione](../../../backend/app/services/conversation.py) decide testo e riferimenti da salvare. |
| 3.9 | [LangGraph](../../../backend/app/agents/langgraph_rag.py) esplicita i nodi e le transizioni. [LangChain](../../../backend/app/agents/langchaing_rag.py) registra gli strumenti e applica i middleware, fra cui il [controllo della risposta finale](../../../backend/app/agents/middleware/grounding_guard.py). |

## Verifiche e chiusura della bozza

- S01–S06. Controllati indice, capitoli presenti e registro. Definiti funzione e sequenza delle sezioni prima della stesura. Verificati passaggi delle fonti primarie e rami del codice richiamati nel testo.
- S07–S08 e S12. Riesaminati il filo argomentativo dei paragrafi, la precisione terminologica e la continuità con §§1.9, 2.1 e 2.10. I controlli hanno precisato il rapporto fra copertura e grounding e la gestione delle attribuzioni quando il giudice è indisponibile. Confrontate le dieci intestazioni con l'indice corrente. Tutti i sette rimandi nel testo hanno una voce bibliografica corrispondente. La tabella in §3.7 descrive esiti del flusso senza quantificarne la frequenza.
- S09–S11. La consegna iniziale riguardava la bozza Markdown. I passaggi facoltativi di rilevazione o pulizia sono rimasti fuori dal perimetro.
- S15 parziale. Verificata la continuità del capitolo con il recupero vettoriale e il grafo di conoscenza dei capitoli già presenti. I capitoli 4–6 e i risultati sperimentali sono necessari per completare l'audit trasversale. La verifica delle funzionalità in questo capitolo deriva dall'ispezione del codice. L'efficacia dei controlli e i costi di esecuzione richiedono le misurazioni del capitolo 5.

Stato della bozza per la revisione dell'autore. Restano da confermare lo stile definitivo dei riferimenti nella bibliografia generale e la verifica umana delle fonti. SHA-256 del Markdown verificato `29b80eb95770f012c7de5f48b280ed88b8771e589ecc81347a8b708e56b86d79`.

### Skill applicate

- `academic-writing-skills` per piano e continuità. SHA-256 di `SKILL.md` `2d2aecea9862f85df91f4a802295fe4ce58170c8a5b0d9fce935040e83380d67`.
- `scientific-writing` 2.1 per la relazione fra affermazioni ed evidenze. SHA-256 `f6026e7d79cd3133e9343a7d6e6c5e06f4ad061888efb6a73fcb95e073eebf67`. Riferimento metodologico dello strumento nelle note redazionali. [Kassis et al., 2026](https://arxiv.org/abs/2609.00065).
- `citation-management` 2.1 per il controllo dei metadati presso le fonti primarie e l'allineamento fra citazioni e bibliografia. SHA-256 `24b73d1d84e34900c7c1556af4d7e6462cc846bcf6c5071112a77545ce258f73`.
- `paper-review` per la revisione sostanziale con il modulo AI/LLM. SHA-256 `4ae798c33bc20f19c52881e8a4a42f322d896dbb884d76411317985ee5c7500b`.

Le altre skill del workflow sono rimaste fuori da questa stesura circoscritta. La tabella delle fonti e i riferimenti al codice raccolgono le evidenze consultate per il capitolo.

## Esportazione e verifica DOCX

Il 19 novembre 2026 il server MCP WordCraft 0.14.0 ha importato il Markdown e salvato il [DOCX](capitolo-03-agentic-rag-affidabilita-risposte.docx). L'impaginazione riprende gli stili del capitolo 2, con formato A4, margini di circa 2,5 cm e numerazione automatica a piè di pagina. Il capitolo usa la lingua di correzione italiana. La bibliografia inizia su una pagina dedicata.

Il confronto fra Markdown e contenitore OOXML ha verificato 53 paragrafi di testo, i 12 titoli gerarchici, le 10 celle della tabella Word modificabile, i sette collegamenti bibliografici e il campo di numerazione delle pagine. L'hash del Markdown coincide con quello della bozza verificata.

Tutte le otto pagine sono state renderizzate e ispezionate con WordCraft. Il renderer della skill Documents richiede `soffice.exe`, assente dal PATH. SHA-256 del DOCX verificato `9310c9209f25395d436e87975922b69257b74b9aeebd581b32ef6e406e7f9028`.
