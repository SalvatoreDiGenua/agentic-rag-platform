# Verifica della preparazione all'implementazione

| Rilievo | Priorità | Riscontro |
|---|---|---|
| 9.1 | Bloccante | `--stamp-existing` confronta il metadata corrente e timbra la baseline congelata. Confrontare lo schema storico con la baseline e aggiornare test e procedura di migrazione. |
| 9.2 | Maggiore | Il benchmark produce una directory, salta lo stato `queued` e non accetta turni precedenti. Servono codifica e test espliciti. |
| 9.3 | Maggiore | Fissare funzioni SQL, predicato del GIN, casi di canali assenti e pool interno. Il massimo pubblico è 50, mentre il pool di prova può essere 100. |
| 9.4 | Maggiore | Per i chunk legacy serve verificare anche gli offset sulla pagina scoped. Coprire un testo uguale nella posizione sbagliata. |
| 9.5 | Maggiore | La strategia di campionamento e i conteggi devono attraversare `run_once`, `finish` e `store_proposal` sotto fence. |
| 9.6 | Maggiore | I test attuali ammettono retry con sola variazione di profondità e un fallback sulla query del router. Conservare quei casi nel controllo, e specificare i test della variante condivisa. |
| 9.7 | Minore | Dichiarare i file nuovi e indicare il punto di visualizzazione se si sceglie di esporre i canali nel frontend. |
