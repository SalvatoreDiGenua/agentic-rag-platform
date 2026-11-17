---
name: revisione-prosa-tecnica
description: Confronta una riscrittura con il testo di partenza e rivede prosa tecnica e accademica, soprattutto in italiano. Usala quando un testo contiene ripetizioni, formule editoriali generiche o traduzioni che alterano la terminologia, anche se la richiesta nasce dalla segnalazione di un detector AI.
---

# Revisione della prosa tecnica

## Confrontare due versioni

1. Identifica l'originale e la riscrittura. Se coincidono, segnala che il confronto non mostra modifiche. Se la riscrittura è parziale, allinea titoli e passaggi leggibili. Tratta i blocchi illeggibili, i segnaposto e le frasi troncate come lacune. Per una frase troncata confronta solo il prefisso comune.
2. Per ogni differenza utile indica il passaggio, l'operazione osservata e il suo effetto. Controlla in particolare sostituzioni lessicali, ordine delle proposizioni, divisione o unione delle frasi, ripetizioni, omissioni e nuove affermazioni. Distingui le osservazioni sulle coppie di testo dalle ipotesi sul funzionamento del servizio.
3. Se il confronto riguarda l'anteprima HumanizeAI.pro dell'introduzione al RAG, consulta [il caso annotato](references/anteprima-rag.md) per vedere quali differenze migliorano la prosa e quali cambiano il significato.

## Revisionare

- Parti dal contenuto verificato. Per ogni passaggio identifica il concetto tecnico, la relazione che lo collega agli altri e le eventuali condizioni o cautele. Conserva numeri, citazioni, riferimenti, formule, collegamenti e identificatori.
- Riduci le ripetizioni quando il lettore può risalire con chiarezza al referente. Usa verbi che descrivono l'operazione effettiva, per esempio segmentare il testo, ordinare i risultati o collegare un passaggio alla fonte. Evita sostituzioni automatiche dei termini di dominio o degli acronimi.
- Cambia l'ordine delle frasi quando chiarisce causa, procedura o conseguenza. Spezza una frase quando contiene compiti distinti. Conserva la terminologia anche quando ciò comporta ripetere una parola necessaria.
- Rileggi il testo revisionato accanto all'originale. Verifica che ogni affermazione conservata abbia la stessa portata e rimandi alla stessa fonte. Segnala le modifiche che richiedono evidenze ulteriori e lascia al lettore il modo di localizzarle.

Se l'input comprende un punteggio di detection, attribuiscilo allo strumento, alla versione del testo e alla data quando disponibili. Usa eventuali segnalazioni puntuali come ipotesi da verificare sul passaggio. Se viene richiesto un confronto prima/dopo, riporta i valori solo per campioni equivalenti e indica quali test sono stati effettivamente eseguiti. Un punteggio da solo non misura la qualità editoriale né dimostra la provenienza del testo.
