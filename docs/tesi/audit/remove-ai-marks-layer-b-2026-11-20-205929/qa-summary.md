# Verifica Layer B sui capitoli 1–4

## Esito

Il Layer B è stato eseguito sulle copie Markdown dei quattro capitoli con il
servizio `watermarks-remover` 0.7.0, backend `openai-compatible` e strategia
`paraphrase@0.8`. I file sorgente non sono stati modificati.

Le copie `*.cleaned.md` costituiscono **candidati tecnici non adottati**. La
verifica editoriale ha respinto l'adozione automatica perché il backend, pur
conservando la struttura e i segmenti protetti, introduce con frequenza
formulazioni meno naturali o meno precise nell'italiano accademico. Esempi
osservati: «assistente corporativo», «la chunking», sostituzioni improprie di
termini tecnici e variazioni non necessarie della modalità verbale.

La dicitura `accepted_units` nei report JSON indica soltanto il superamento dei
controlli tecnici per unità (segnaposto e rapporto di lunghezza); non equivale
ad approvazione editoriale o scientifica.

## Perimetro

- Prosa naturale dei quattro file Markdown principali.
- Esclusi: note redazionali, DOCX, titoli, tabelle, blocchi di codice, elenchi e
  voci bibliografiche.
- Protetti durante la riscrittura: numeri, citazioni, URL, formule, codice
  inline, acronimi e identificatori tecnici riconoscibili.

## Risultati tecnici

| Capitolo | Unità inviate | Proposte tecnicamente valide | Proposte scartate |
| --- | ---: | ---: | ---: |
| 1 | 69 | 68 | 1 |
| 2 | 67 | 66 | 1 |
| 3 | 33 | 33 | 0 |
| 4 | 46 | 45 | 1 |

Le tre proposte scartate avevano alterato o duplicato almeno un segnaposto; il
paragrafo originale è rimasto invariato nella copia candidata.

## Invarianti verificate

- Titoli Markdown identici nei quattro capitoli.
- Righe delle tabelle identiche.
- Voci bibliografiche identiche.
- Numero dei delimitatori dei blocchi di codice invariato.
- Nessun segnaposto residuo nei candidati.
- Ispezione del contenitore dopo la riscrittura senza segnalazioni sospette.

## Rilevamento prima e dopo

| Capitolo | MarkLLM KGW prima | MarkLLM KGW dopo | Soglia | Esito dopo |
| --- | ---: | ---: | ---: | --- |
| 1 | 1,7782 | 0,6370 | 4,0 | negativo |
| 2 | -0,2701 | -1,1741 | 4,0 | negativo |
| 3 | 0,7238 | -0,0983 | 4,0 | negativo |
| 4 | -0,8670 | 2,1922 | 4,0 | negativo |

Il risultato KGW vale esclusivamente per la configurazione, la chiave e il
tokenizer del rilevatore locale; non è un rilevatore ufficiale del fornitore e
non dimostra paternità umana o assenza di altre marcature. Gumbel non è stato
eseguito perché manca la chiave corrispondente; il rilevatore `claude-text` non
è disponibile. La stilometria è soltanto euristica. Nel capitolo 4 il controllo
post-passaggio ha segnalato, con confidenza informativa, una cadenza delle frasi
più uniforme: è un ulteriore motivo per non adottare automaticamente il
candidato.

## Limiti e decisione

Il Layer B è una riscrittura statistica best effort e non può garantire un testo
«indetectable». Il controllo non comprende Layer A, sincronizzazione DOCX,
watermark audio/video, C2PA soft binding, rilevatori a chiave segreta o backdoor
di addestramento.

Decisione di questa esecuzione: conservare originali, candidati e report; non
sostituire i capitoli sorgente. Un'eventuale adozione richiede revisione
editoriale e scientifica paragrafo per paragrafo.

## Adozione selettiva del 20 novembre 2026

Su successiva richiesta dell'autore sono state applicate ai quattro Markdown
sorgente tredici revisioni conservative: due nel capitolo 1, sei nel capitolo
2, una nel capitolo 3 e quattro nel capitolo 4. Le altre proposte sono rimaste
escluse perché alteravano modalità, negazioni, terminologia tecnica o qualità
dell'italiano accademico. Alcuni passaggi adottati sono stati ulteriormente
corretti a mano per preservare il nome ufficiale RDF Schema, la distinzione fra
pertinenza e copertura e la terminologia «recupero a grafo».

Gli hash dei Markdown adottati sono registrati in `application-md.json`.

## Sincronizzazione DOCX

I quattro DOCX sono stati allineati ai tredici paragrafi adottati nei Markdown,
preservando formule native, tabelle, figure e stili esistenti. L'esportazione
con Microsoft Word ha prodotto rispettivamente 13, 14, 8 e 12 pagine. Tutte le
47 pagine sono state ispezionate: non sono emersi testo troncato,
sovrapposizioni, tabelle spezzate, formule danneggiate o spostamenti delle
figure. Il renderer LibreOffice della skill non era disponibile perché il
runtime non contiene `soffice.exe`; il controllo è stato quindi eseguito con
Word e PDFium, come nei precedenti audit del progetto.

Su richiesta dell'autore, dopo la sincronizzazione e la verifica sono state
eliminate le quattro copie intermedie `*.cleaned.md`. I Markdown sorgente e i
DOCX sincronizzati costituiscono ora le versioni correnti.
