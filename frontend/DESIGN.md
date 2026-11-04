# DESIGN.md — Agentic RAG

## Intento

Una workstation per chi consulta documenti PDF e verifica le risposte. L'interfaccia deve sembrare un prodotto tecnico affidabile: contenuti leggibili, azioni subito riconoscibili, pochi colori e nessun dato inventato.

## Gerarchia

- Barra superiore: area di lavoro e profilo.
- Navigazione laterale: nuova chat, documenti, cronologia.
- Area principale: conversazione o archivio; altezza piena, scroll interno.
- Messaggi: l'utente usa il colore di brand; l'assistente rimane su superficie neutra.
- Le citazioni e i riferimenti alle fonti restano sempre identificabili.

## Colori

I token canonici vivono in `src/material-theme.scss` e sono consumati da Tailwind tramite `tailwind.config.js`.

- `--sys-primary: #146a66`: azioni e selezioni.
- `--sys-background: #f3f6f7`: canvas.
- `--sys-surface: #ffffff`: pannelli e messaggi.
- `--sys-on-background: #152932`: titoli.
- `--sys-on-surface-muted: #5b7078`: metadati.
- `--sys-outline: #dce5e7`: separatori.

## Tipografia e comportamento

Manrope, scala compatta per i dati e più ampia solo negli stati vuoti. Angoli arrotondati con moderazione; niente gradienti di default. Le aree interattive hanno nomi accessibili, stati di focus visibili e target touch adeguati.

## Linee guida

Preferire utility Tailwind nei template; usare SCSS soltanto per host Angular, styling del viewer e override necessari ai componenti Material. Non modificare flussi API, queue, grounding o citazioni per esigenze estetiche. Evitare transizioni su `all`; rispettare `prefers-reduced-motion`.
