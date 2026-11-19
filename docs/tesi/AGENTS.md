# Istruzioni Codex per la tesi

Queste istruzioni si applicano ai file in `docs/tesi/`.

1. Prima di iniziare, leggere `docs/tesi/workflow-redazione-tesi-v2-generico.json`, `docs/tesi/indice.md`, i capitoli presenti e `docs/tesi/stato-redazione.json`. Verificare lo stato reale dei file: il registro può contenere dati storici. Il workflow 1.6.0 resta disponibile come riferimento precedente; per nuovi incarichi usare la versione 2.0.
2. Usare `revised_existing` per capitoli e paragrafi già scritti: proporre modifiche mirate e mostrare le differenze, senza rigenerare le bozze. Usare `writing_and_revision` soltanto per nuove sezioni richieste dall'autore; applicare controllo di contenuto e stile dopo ogni paragrafo e dopo ogni sezione.
3. Ricavare titoli, sezioni e numero dei capitoli dall'indice corrente; non presumere che tutti i sei capitoli siano già stati redatti. Eseguire l'audit trasversale S15 sull'intera tesi solo quando i testi necessari sono disponibili; prima di allora produrre un rapporto parziale con le lacune.
4. Conservare terminologia tecnica, formule, riferimenti, citazioni testuali, numeri, codice, figure e risultati documentati. Verificare le affermazioni su architettura e funzionalità nel codice corrente, quelle scientifiche nelle fonti realmente consultate e quelle sperimentali nei dati effettivi. Non inventare risultati, studi o contributi personali dell'autore.
5. Nella revisione stilistica ridurre ripetizioni, enfasi e raccordi generici solo quando migliora la qualità accademica. Non riscrivere per ottenere un punteggio nei detector AI: non provano l'origine di un testo. Le funzioni di `remove-ai-marks` sono facoltative, richiedono verifica del servizio e non sostituiscono il controllo scientifico.
6. Non eseguire tutte le skill editoriali in catena. Risolvere le skill effettivamente disponibili, selezionare le pertinenti e dichiarare quelle non eseguite. Non avviare servizi remoti o a pagamento senza autorizzazione.
7. Usare Markdown come sorgente della revisione; preservare gli originali e i diff. Modificare DOCX e registri soltanto quando il compito lo richiede, verificando la sincronizzazione con la sorgente. La revisione automatica non equivale all'approvazione dell'autore o del relatore.

Prompt pronti per i diversi incarichi: `docs/tesi/prompts-revisione-v2.md`.
