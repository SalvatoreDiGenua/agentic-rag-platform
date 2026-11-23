# Controllo indipendente della revisione stilistica

Data: 23 novembre 2026. Skill di riferimento: `umanizza-italiano`, con lettura di `references/segni.md`. Il controllo riguarda i testi principali Markdown dei capitoli 2–6; le copie `originale.md` nei rispettivi audit sono la base del confronto.

Ogni capitolo è stato affidato a un agente dedicato. Un sesto agente ha svolto il controllo indipendente dei diff e del significato; l'agente principale ha coordinato gli incarichi ed eseguito i confronti automatici.

| Capitolo | Resoconto | Differenze |
| --- | --- | --- |
| 2 | [Rapporto](capitolo-02/audit/umanizza-italiano-2026-11-23/rapporto.md) | [Diff](capitolo-02/audit/umanizza-italiano-2026-11-23/diff.md) |
| 3 | [Rapporto](capitolo-03/audit/umanizza-italiano-2026-11-23/rapporto.md) | [Diff](capitolo-03/audit/umanizza-italiano-2026-11-23/diff.md) |
| 4 | [Rapporto](capitolo-04/audit/umanizza-italiano-2026-11-23/rapporto.md) | [Diff](capitolo-04/audit/umanizza-italiano-2026-11-23/diff.md) |
| 5 | [Rapporto](capitolo-05/audit/umanizza-italiano-2026-11-23/rapporto.md) | [Diff](capitolo-05/audit/umanizza-italiano-2026-11-23/diff.md) |
| 6 | [Rapporto](capitolo-06/audit/umanizza-italiano-2026-11-23/rapporto.md) | [Diff](capitolo-06/audit/umanizza-italiano-2026-11-23/diff.md) |

## Capitoli 2, 3 e 4

Il revisore di coordinamento ha letto tutti i diff dei tre capitoli e i passaggi circostanti necessari a interpretare le modifiche. Non ha rilevato cambiamenti sostanziali da correggere. La revisione riduce ripetizioni e sequenze di frasi uniformi senza spostare il registro verso la prosa colloquiale.

Nel capitolo 2 restano distinti recupero locale, sintesi di comunità e inferenza logica. La revisione conserva le condizioni di applicabilità, la necessità di risalire alle fonti e il carattere atteso dei benefici del grafo. Nel capitolo 3 rimangono separate pertinenza, copertura, grounding e correttezza; sono conservate anche le condizioni della risposta parziale e i limiti del verificatore. Il §3.1 mantiene esplicita l'alternativa fra stesura con evidenze sufficienti e nuova ricerca. Nel capitolo 4 le riscritture conservano le condizioni operative descritte: checkpoint, lease, perimetro della conversazione, fallback, stati di verifica e ordine degli eventi di streaming.

I controlli automatici eseguiti dall'agente principale hanno confrontato titoli, richiami bibliografici, formule complete, codice, tabelle, figure, destinazioni dei link, numeri, bibliografie e citazioni fra caporali o virgolette curve: tutti risultano invariati. Questa verifica meccanica è distinta dalla lettura semantica del coordinatore.

Paragrafi modificati: capitolo 2, 15; capitolo 3, 13; capitolo 4, 10. I conteggi sono riferiti ai diff prodotti per questa revisione.

## Capitoli 5 e 6

Il coordinatore ha letto i diff integrali, il capitolo 6 completo e il contesto dei passaggi metodologici del capitolo 5. Non ha individuato modifiche sostanziali da correggere. Nel capitolo 5 le riscritture mantengono distinti ipotesi, annotazioni disponibili e campagna sperimentale ancora da eseguire. Restano le cautele sulle ancore alternative, sui fallback, sull'interpretazione dei confronti fra ontologie e sulla validità interna. Nel capitolo 6 il risultato sul grafo costruito a mano conserva il proprio perimetro; gli effetti sul corpus e i confronti appaiati restano da misurare.

L'agente principale ha confermato per il capitolo 5 l'identità di 18 titoli, 5 richiami bibliografici, 3 blocchi JSON completi, 17 righe di tabelle, 4 destinazioni di link, 296 occorrenze numeriche e 3 voci bibliografiche. Il confronto dei blocchi JSON protegge anche formulazione dei quesiti, risposte e annotazioni riportate nel capitolo. Per il capitolo 6 sono invariati i 5 titoli e le 25 occorrenze numeriche. Gli altri elementi protetti controllati sono assenti negli ultimi due capitoli. Il controllo delle spaziature con `git diff HEAD --check` è superato.

Sono stati modificati 11 paragrafi nel capitolo 5 e 6 nel capitolo 6. Quest'ultimo conserva l'introduzione originale e contiene interventi nelle quattro sezioni numerate.

## Esito e ambito del controllo

La revisione dei cinque capitoli comprende 55 paragrafi modificati. La lettura indipendente dei diff non ha rilevato perdite di fatti o cautele scientifiche, né cambiamenti sostanziali da correggere. I controlli meccanici dell'agente principale confermano l'integrità degli elementi protetti.

Si tratta di un confronto editoriale fra originale e candidato. Non è una nuova verifica integrale della letteratura, del codice o dei risultati sperimentali. Le cautele scientifiche già presenti restano parte del testo; la lettura dell'autore resta necessaria per l'approvazione redazionale.
