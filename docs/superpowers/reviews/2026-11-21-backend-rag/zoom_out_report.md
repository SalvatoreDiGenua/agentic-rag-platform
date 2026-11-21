# Revisione d'insieme iniziale

Il revisore Goldfish ha letto piano e specifica in un contesto indipendente. Ha verificato il benchmark HTTP, la fusione, il retrieval grafico e il router.

| Rilievo | Priorità | Riscontro |
|---|---|---|
| 5.1 | Maggiore | Il benchmark invia una sola domanda per conversazione. Serve inviare i turni preliminari prima del quesito valutato. |
| 5.2 | Maggiore | Il benchmark modifica impostazioni globali. Servono istanza dedicata e collezione esplicita, anche per il solo retrieval. |
| 5.3 | Maggiore | L'API corrente non espone le opzioni sperimentali. Serve un driver interno con repository scoped e diagnostica propria. |
| 5.4 | Maggiore | La deduplica per chunk perde il legame con la premessa. Verificare che ogni arco abbia ancora una fonte dopo il top-k. |
| 5.5 | Maggiore | Eliminare una riscrittura può lasciare due chiamate modello. Misurare separatamente routing e planner. |

Il riuso del catalogo di etichette dipende dal costo osservato. La verifica delle premesse ha valore anche quando il matching è già veloce.
