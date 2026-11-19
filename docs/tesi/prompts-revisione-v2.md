# Prompt Codex per scrittura e revisione della tesi — workflow 2.0

Questi prompt utilizzano `docs/tesi/workflow-redazione-tesi-v2-generico.json` e le istruzioni in `docs/tesi/AGENTS.md`. Vanno inviati a Codex quando il repository è aperto nel branch della tesi. Il workflow è un piano dichiarativo: non parte da solo e i servizi opzionali potrebbero non essere disponibili.

## 1. Revisione dei capitoli già scritti

Da usare subito sui capitoli presenti, senza riscrivere automaticamente quelli ancora mancanti.

```text
Leggi docs/tesi/AGENTS.md e applica il workflow
docs/tesi/workflow-redazione-tesi-v2-generico.json
in modalità revised_existing.

Apri l'indice corrente e tutti i capitoli già presenti in docs/tesi.
Non rigenerare interi capitoli e non creare quelli mancanti.

Per ogni sezione:
1. Controlla che le affermazioni siano precise e supportate da fonti
   scientifiche, codice o dati verificabili.
2. Individua frasi generiche, ripetizioni, transizioni artificiose,
   ambiguità e incoerenze terminologiche.
3. Proponi correzioni di stile accademico italiano senza alterare
   formule, citazioni, significato, risultati o cautele scientifiche.
4. Segnala quali passaggi richiedono mie note, scelte o osservazioni
   originali invece di inventare un contributo personale.
5. Mostrami le modifiche suggerite con motivazione e confronto prima/dopo.

Inizia con una diagnosi e un ordine di priorità; non modificare i file
finché non ti confermo quali interventi applicare.
```

## 2. Scrittura e revisione di una nuova sezione

Da usare per i capitoli non ancora completati. Specificare sempre la sezione e fornire, se possibile, fonti e appunti personali.

```text
Leggi docs/tesi/AGENTS.md e applica il workflow
docs/tesi/workflow-redazione-tesi-v2-generico.json
in modalità writing_and_revision alla sezione [NUMERO E TITOLO].

Controlla l'indice, i capitoli precedenti e le verifiche del profilo
agentic_rag pertinenti a questa sezione. Riutilizza le fonti già
verificate e segnala quelle che mancano.

Prima della stesura identifica obiettivo, affermazioni, prove e punti
che dipendono dalle mie decisioni. Se mancano dati essenziali, chiedimeli.

Scrivi un paragrafo alla volta. Dopo ogni paragrafo controlla
accuratezza, citazioni, continuità, precisione terminologica e stile
accademico naturale. Non inventare misure, riferimenti o esperienze.

Consegna la sezione con un riepilogo di fonti, dubbi aperti e controlli
effettivamente eseguiti. Non modificare le sezioni già approvate.
```

## 3. Revisione di un singolo paragrafo

Utile quando hai già modificato personalmente un passaggio e vuoi confrontare le proposte.

```text
Applica al paragrafo indicato le regole di revisione del workflow
docs/tesi/workflow-redazione-tesi-v2-generico.json.

Leggi anche il paragrafo precedente e quello successivo.
Segnala problemi concreti di chiarezza, struttura, ripetizione o
attribuzione delle affermazioni. Conserva il significato scientifico,
la terminologia e tutte le citazioni.

Mostrami: frase originale, proposta, motivo della modifica e rischi
eventuali. Non sostituire automaticamente il testo nel file.
```

## 4. Audit complessivo dei sei capitoli

Da lanciare quando sono disponibili i capitoli necessari. Se qualcuno manca, richiedere un audit parziale esplicitando i limiti.

```text
Leggi docs/tesi/AGENTS.md ed esegui S15 del workflow
docs/tesi/workflow-redazione-tesi-v2-generico.json.

Esamina tutti i capitoli effettivamente presenti nell'ordine di
docs/tesi/indice.md, senza presumere che le sezioni mancanti siano complete.

Controlla:
- Definizioni, acronimi, simboli e terminologia fra i capitoli.
- Concetti duplicati e passaggi ripetitivi.
- Coerenza fra architettura implementata, metodologia, risultati
  effettivamente misurati e conclusioni.
- Citazioni, riferimenti incrociati, bibliografia, figure e tabelle.
- Uniformità del registro accademico senza appiattire lo stile.
- Contributi dell'autore che necessitano ancora di conferma.

Produci un rapporto con sezione, problema, priorità, evidenza,
correzione proposta e verifiche rimaste aperte. Non modificare i file
senza mia conferma. Non dichiarare pronta la tesi se mancano capitoli,
fonti essenziali o risultati sperimentali.
```

## 5. Applicazione delle correzioni approvate

```text
Applica soltanto gli interventi che ho approvato nel rapporto di revisione.
Conserva la versione precedente e mostrami un diff per ogni sezione.
Ricontrolla citazioni, formule, numeri e significato dei passaggi
modificati. Aggiorna il registro di avanzamento solo con verifiche
realmente eseguite. Se è richiesto un DOCX, mantienilo sincronizzato
con il Markdown ed esegui i controlli visivi prima della consegna.
```

## Nota sull'uso di IA e detector

Questi prompt servono a migliorare una tesi fondata su fonti e lavoro verificabile dell'autore. Nessun controllo stilistico o punteggio di detector dimostra da solo la paternità del testo. Conservare bozze, annotazioni e cronologia delle revisioni e rispettare le regole dell'ateneo sull'uso e sulla dichiarazione di strumenti IA.
