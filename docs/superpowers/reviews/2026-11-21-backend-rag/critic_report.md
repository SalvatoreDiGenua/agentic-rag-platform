# Critica della specifica

| Rilievo | Priorità | Riscontro |
|---|---|---|
| 7.1 | Bloccante | `GraphEvidence.supports` verifica un passaggio. Per verificare un cammino servono identità, ordine e fonte di ogni premessa fino al grounding. |
| 7.2 | Maggiore | L'uscita anticipata per chiarimento può saltare il planner. Anche il matching delle entità deve poter usare lo storico circoscritto. |
| 7.3 | Maggiore | L'esperimento richiede un ingresso interno e deve precisare il caso in cui risponde il solo lessicale. |
| 7.4 | Maggiore | Isolare l'impostazione globale del benchmark. Le prove con risposte e generazione richiedono un profilo modello concordato. |
| 7.5 | Maggiore | Il job di metadati condivide `samples()`. Una variante generale avrebbe effetti su nome, descrizione e keyword e sul tempo sotto lock. |
| 7.6 | Maggiore | Fissare denominatori per categoria, criteri di astensione e precisione ontologica, e un protocollo p95 ripetibile. |
| 7.7 | Minore | Descrivere effetti per chi usa il prodotto e costi di ranking, full-text e ricerca esatta. |
