# Prova di comprensione

## What this proposes

Misurare il comportamento di partenza e poi provare ricerca lessicale e reranking dopo la fusione, riuso delle etichette e verifica delle fonti del grafo, campionamento più ampio dell'ontologia e un unico punto responsabile della riscrittura. Verificare ogni variante prima di esporla nell'API. Preservare scope, citazioni e conversazioni persistite.

## How the existing system works, per this document

Il repository esegue ricerca vettoriale entro la collezione. Il retrieval ibrido combina vettoriale e RDF dopo il reranking vettoriale. Il grafo carica gli snapshot della versione attiva per richiesta. Uno snapshot mancante può rendere indisponibile la ricerca grafica. Le proposte usano al massimo 20 documenti e le citazioni vengono convalidate quando presenti. LangGraph può riscrivere la domanda prima del planner. La chat semplice usa il vettoriale diretto.

| Rilievo | Priorità | Riscontro |
|---|---|---|
| 6.1 | Maggiore | Le varianti non indicavano tutti i canali e la posizione del reranker. |
| 6.2 | Maggiore | La baseline non specificava corpus, fixture, prerequisiti e split. |
| 6.3 | Maggiore | Mancavano i risultati attesi per cammino completo, premessa mancante e sola menzione. |
| 6.4 | Maggiore | Campionamento e gestione degli acronimi lasciavano più strategie possibili. |
| 6.5 | Maggiore | Chiarimento prima della ricerca e insufficienza dopo il grading richiedevano regole distinte. |
