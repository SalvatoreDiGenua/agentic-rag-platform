# Rilevamento statistico tramite MarkLLM

Questo profilo integra il servizio HTTP `watermarks-remover` con il backend ufficiale MarkLLM per CPU. Usa lo schema di ricerca KGW e il modello `facebook/opt-125m`, più piccolo del modello predefinito del toolkit. Il container originale resta disponibile per il ripristino.

## Significato dei risultati

La rilevazione KGW è valida per testi generati con lo stesso schema, configurazione, chiave e tokenizer. Il profilo usa la configurazione di ricerca distribuita con MarkLLM: un risultato negativo sul capitolo non dimostra l'assenza di watermark di OpenAI, Anthropic o Google, né prova paternità umana. Il collaudo deve includere un campione marcato generato con la stessa configurazione.

Il rilevatore Gumbel richiede la chiave effettivamente usata alla generazione, il tokenizer e la disposizione PRF corrispondenti; impostare una chiave casuale non rende attendibile il controllo di un testo preesistente. Il connettore `claude-text` presente nel servizio installato è un segnaposto, con `available()` sempre falso.

## Avvio

Dalla root del repository:

```powershell
$env:OMNIROUTE_API_KEY = '<chiave API di OmniRoute>'
docker compose -f docs/tesi/strumenti/watermarks-statistical/compose.yaml build
$env:WATERMARKS_STATISTICAL_PORT = '8768'
docker compose -f docs/tesi/strumenti/watermarks-statistical/compose.yaml up -d --wait
```

Il Layer B usa l'endpoint OpenAI-compatible di OmniRoute pubblicato sulla porta
locale `20128`. Il modello predefinito e collaudato è `auto/glm`; può essere
sostituito senza modificare il file Compose impostando, per esempio,
`$env:OMNIROUTE_REWRITE_MODEL = 'provider/modello'`. La chiave viene interpolata
dall'ambiente e non deve essere salvata nel repository. `auto/best-reasoning`
non è usato come default perché il routing automatico può scegliere modelli che
non rispettano in modo affidabile il prompt di parafrasi.

La strategia Layer B predefinita è `paraphrase@0.8` ed è incorporata
nell'immagine tramite `clean_strategy.json`. Le richieste testuali a `/clean`
la applicano automaticamente quando `options.strategy` non è specificata.

La variabile impostata a 8768 permette il collaudo senza interrompere il servizio originale sulla 8765. La porta predefinita del profilo è 8765. La cache Hugging Face usa un volume Docker dedicato. Il container ha un limite di 2 CPU e 3 GiB di RAM.

Per sostituire il servizio originale dopo il collaudo:

```powershell
docker stop watermarks-remover
$env:WATERMARKS_STATISTICAL_PORT = '8765'
docker compose -f docs/tesi/strumenti/watermarks-statistical/compose.yaml up -d --wait
```

Per tornare al servizio originale:

```powershell
docker compose -f docs/tesi/strumenti/watermarks-statistical/compose.yaml stop
docker start watermarks-remover
```

Il container originale e il volume dei modelli non vengono cancellati. Nessuna modifica è necessaria ai servizi della piattaforma RAG.

## Richieste di rilevamento

Nel servizio installato, `/detect` instrada i file `.md` verso l'ispezione del contenitore. Per eseguire i rilevatori testuali occorre inviare i byte UTF-8 con un nome logico `.txt`. Il file originale non deve essere rinominato o riscritto. Anche la stilometria può essere restituita come indicatore euristico: non è un rilevatore crittografico di watermark e non determina l'autore del testo.

## Provenienza

Il Dockerfile usa le immagini ufficiali [watermarks-remover](https://github.com/guillaumemeyer/watermarks-remover). Il backend di ricerca è [THU-BPM/MarkLLM](https://github.com/THU-BPM/MarkLLM). Le capacità effettive vanno controllate con `/capabilities` e una richiesta `/detect` riuscita; la sola variabile `MARKLLM_DIR` rende il backend visibile nelle capacità anche se dipendenze o modello non sono utilizzabili.

## Collaudo di questa installazione

Collaudo del 17 novembre 2026 eseguito attraverso `/detect`, inviando i due controlli come testo:

- Controllo positivo KGW: `available=true`, `is_watermarked=true`, score `8.74989986591569`.
- Controllo negativo generato senza watermark: `available=true`, `is_watermarked=false`, score `-1.6406062248591917`.
- Soglia della configurazione KGW: `4.0`. Esito del collaudo: superato.

Il test riproducibile è `smoke_markllm.py`; genera localmente due campioni e interroga il servizio HTTP. Si può eseguire così dopo l'avvio del container:

```powershell
$smoke = Get-Content docs/tesi/strumenti/watermarks-statistical/smoke_markllm.py -Raw
$smoke | docker exec -i watermarks-remover-statistical python3 -
```

Dipendenze effettivamente caricate: PyTorch `2.13.0+cpu`, Transformers `5.15.0`; modello `facebook/opt-125m`. Immagini di origine usate nella costruzione:

- Core: `sha256:5850a577c15724b02e9b0e44d3e52a9064ca983270f228c893a26b73734d07fd`.
- MarkLLM: `sha256:0cc5725a902478b793163253f69182c3079dd5411ea3440aed23fdb67a7d3ea0`.

Il successo di questi controlli dimostra il funzionamento del profilo di ricerca nella configurazione descritta, non una capacità di rilevare watermark proprietari di configurazione sconosciuta.

Il servizio è stato poi attivato su `http://127.0.0.1:8765`. Il controllo del capitolo, inviato come testo, ha effettivamente eseguito MarkLLM: score `2.3440136247268097`, soglia `4.0`, `is_watermarked=false`. Il report è `capitolo-01-detect.json`. Il testo non è stato modificato. Questo esito riguarda soltanto la configurazione KGW descritta e non certifica l'assenza di altre marcature.
