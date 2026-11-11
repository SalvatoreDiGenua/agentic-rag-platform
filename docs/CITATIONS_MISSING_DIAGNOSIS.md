# Citazioni e contesto della conversazione

## Caso osservato

Conversazione: `6c5d833a-8625-476a-acd7-4dacf8295fce`.
Domanda: «spiegami cosa vuole risolvere la normativa EU AI Act».

La lettura del record persistito mostra, per la risposta dell'assistente:

- `agent_type: langgraph`;
- `resources: []`;
- `tool_activity: []`;
- `verification_status: not_required`.

La raccolta collegata è «EU AI Act General-Purpose AI Model Transparency &
Copyright Code of Practice». Il catalogo corrente contiene quattro PDF:
`02_linee_guida_definizione_sistema_IA_IT.pdf`,
`04_linee_guida_obblighi_fornitori_GPAI_IT.pdf`,
`05_gpai_code_transparency_EN.pdf`, `06_gpai_code_copyright_EN.pdf`.

Non è una perdita di citazioni nel rendering: non esistono riferimenti
documentali salvati per questa risposta. Il percorso LangGraph `direct`
consentiva una risposta generale senza ricerca, grading o grounding. Lo stato
persistito è coerente con quel percorso. La selezione automatica della raccolta
classifica il contesto della domanda, ma non prova che il modello abbia letto
un suo documento. La risposta storica va quindi considerata non documentata.

## Intervento

Il router LangGraph richiede un motivo strutturato per una risposta diretta:
scambio sociale, chiarimento indispensabile o richiesta esplicita generale/senza
PDF. Una decisione `direct` priva di motivo valido ricade nella ricerca. Il
prompt distingue le spiegazioni generali sul dominio dalle richieste esplicite
di non consultare i documenti. I test riproducono la domanda osservata con un
modello che tenta il vecchio percorso diretto e verificano ricerca, grounding e
produzione di riferimenti verificati.

Il dialog espone separatamente le citazioni della risposta e il contesto della
raccolta con il catalogo corrente, caricato alla sua apertura. Documenti
disponibili e PDF consultabili non sono presentati come evidenze usate dal
modello. Non si ricostruiscono estratti, pagine o citazioni dalla sola scelta
della raccolta. Il catalogo corrente può differire da quello disponibile al
momento della risposta. Nessuna modifica a messaggi storici, schema o API.

## Verifica

- Il test di regressione falliva prima della correzione: nessuna ricerca era
  eseguita con la decisione diretta non qualificata.
- Dopo la correzione passano i 19 test LangGraph, comprese citazioni verificate,
  saluti/chiarimenti e richieste generali esplicite.
- Una chiamata al gateway configurato con la domanda originale ha restituito
  `intent: search`, `direct_reason: null`. È una verifica di instradamento,
  non una nuova risposta RAG né una validazione retroattiva del messaggio.
- La conversazione esaminata è stata letta senza modificarla o aggiungere turni.
- Passano 294 test backend nel container Python 3.13 e 81 test frontend;
  build di produzione, lint e controllo whitespace superati. Restano warning
  sui budget del bundle/CSS già presenti (il dialog aggiornato pesa 6,68 kB).
- Durante il lavoro l'utente ha confermato di aver eliminato/ricreato i dati:
  chat e raccolta iniziali non erano più presenti. Le prove Chrome successive
  hanno quindi usato una fixture temporanea basata sui metadati già letti,
  una risposta rappresentativa e i PDF originali locali. Nessun record è stato
  ricreato nel database.
- Verifica visiva desktop e mobile 390×844: raccolta identificata, quattro
  documenti consultabili, PDF visualizzato, nessun estratto inventato,
  nessuno scroll orizzontale e selezione documento da tastiera funzionante.
  Il tab delle citazioni vuote resta distinto dal catalogo disponibile.
- Audit Lighthouse sul dialog desktop: accessibilità 91/100. Gli errori ARIA
  segnalati riguardano i controlli di annotazione del viewer PDF di terze parti
  già usato dall'app (radio senza `aria-checked` e `aria-expanded` non valido
  per quel ruolo); nessun nodo del nuovo contesto/catalogo è stato segnalato.
