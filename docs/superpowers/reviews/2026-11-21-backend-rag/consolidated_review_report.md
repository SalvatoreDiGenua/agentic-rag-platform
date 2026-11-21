# Validazione Elephant-Goldfish del piano backend

[Specifica](../../specs/2026-11-21-backend-rag-design.md) · [Piano](../../plans/2026-11-21-backend-rag.md)

Cinque letture Goldfish indipendenti hanno verificato comprensibilità, architettura e possibilità di esecuzione. La revisione riguarda il piano. I risultati di qualità e latenza delle varianti si misureranno durante i task.

## Tracciabilità dei rilievi

| Rilievi | Correzione | Punto del piano |
|---|---|---|
| 5.1, 5.2, 6.2, 7.4, 9.2 | Fixture con turni preliminari, selezione per collezione, istanza e database dedicati, formato output e attesa del job. | T0 |
| 5.3, 6.1, 7.3, 8.4, 9.3 | Matrice di canali, ingresso in-process, controllo con pari condizioni, casi di fallback e pool separato dal limite pubblico. | T1 |
| 9.1 | Confronto con schema storico congelato prima dello stamp, test per migrazione, downgrade e dati preesistenti. | T1 |
| 5.4, 6.3, 7.1, 8.1, 9.4 | Asserti ordinati e fonti scoped fino al contesto di grading. Se manca una premessa, rimangono utilizzabili solo gli asserti supportati. | T2a |
| 6.4, 7.5, 8.2, 9.5 | Regola deterministica per i campioni, applicazione al solo job ontologico, conteggi sotto fence e validazione delle citazioni dopo le modifiche. | T2b |
| 5.5, 6.5, 7.2, 8.3, 9.6 | Fallback originale, recupero condizionato dal grading e misure delle chiamate per fase. | T3 |
| 7.6, 7.7, 9.7 | Soglie per gruppo, esiti di astensione e latenza ripetibile, scelta condizionata del punto d'esposizione. | Specifica e T4 |

## Verifica di convergenza

Un sesto revisore ha verificato la migrazione, il percorso dal grafo al grader e la nuova proposta di riusare estrazioni identiche.

- T1 specifica da quale DDL creare il riferimento e richiede una baseline fresca per ogni test di difformità.
- T2a passa i cammini al grader comune e prova l'esclusione di un cammino quando il top-k elimina una premessa.
- T2c mantiene il riuso nei chunk in attesa di una singola esecuzione. Il piano conserva i checkpoint per chunk, esplicita l'ingresso del benchmark e misura il lavoro su tutte le slice.

## Rapporti per fase

- [Revisione d'insieme](zoom_out_report.md)
- [Prova di comprensione](comprehension_report.md)
- [Critica della specifica](critic_report.md)
- [Revisione d'insieme intermedia](intermediate_zoom_out_report.md)
- [Verifica della preparazione all'implementazione](implementation_readiness_report.md)
