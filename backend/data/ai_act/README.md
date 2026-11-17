# Corpus AI Act per test RAG

Scaricati 8 PDF ufficiali, 430 pagine, 7.48 MiB. Data di acquisizione: 11 novembre 2026.

I file sono copie originali non modificate. Quattro documenti sono in italiano e quattro in inglese. Tutti contengono testo estraibile; non richiedono OCR. La verifica ha usato anche il PdfExtractorService del progetto.

## Documenti

| File                                                                                                     | Pagine | Data documento | Natura                              | Fonte                                                                                                                                                                               |
| -------------------------------------------------------------------------------------------------------- | -----: | -------------- | ----------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [01_ai_act_regolamento_ue_2024_1689_IT.pdf](01_ai_act_regolamento_ue_2024_1689_IT.pdf)                   |    144 | 2024-06-13     | atto legislativo originario         | [Fonte ufficiale](https://op.europa.eu/o/opportal-service/download-handler?identifier=dc8116a1-3fe6-11ef-865a-01aa75ed71a1&format=pdfa2a&language=it&productionSystem=cellar&part=) |
| [02_linee_guida_definizione_sistema_IA_IT.pdf](02_linee_guida_definizione_sistema_IA_IT.pdf)             |     15 | 2025-07-29     | orientamenti non vincolanti         | [Fonte ufficiale](https://ec.europa.eu/newsroom/dae/redirection/document/118632)                                                                                                    |
| [03_guidelines_prohibited_practices_EN.pdf](03_guidelines_prohibited_practices_EN.pdf)                   |    134 | 2025-07-29     | orientamenti non vincolanti         | [Fonte ufficiale](https://ai-act-service-desk.ec.europa.eu/sites/default/files/2026-01/guide-prohibited_en.pdf)                                                                     |
| [04_linee_guida_obblighi_fornitori_GPAI_IT.pdf](04_linee_guida_obblighi_fornitori_GPAI_IT.pdf)           |     41 | 2025-11-19     | orientamenti non vincolanti         | [Fonte ufficiale](https://ec.europa.eu/newsroom/dae/redirection/document/127086)                                                                                                    |
| [05_gpai_code_transparency_EN.pdf](05_gpai_code_transparency_EN.pdf)                                     |      6 | 2025-07-10     | codice di buone pratiche volontario | [Fonte ufficiale](https://ec.europa.eu/newsroom/dae/redirection/document/118120)                                                                                                    |
| [06_gpai_code_copyright_EN.pdf](06_gpai_code_copyright_EN.pdf)                                           |      6 | 2025-07-10     | codice di buone pratiche volontario | [Fonte ufficiale](https://ec.europa.eu/newsroom/dae/redirection/document/118115)                                                                                                    |
| [07_gpai_code_safety_security_EN.pdf](07_gpai_code_safety_security_EN.pdf)                               |     43 | 2025-07-10     | codice di buone pratiche volontario | [Fonte ufficiale](https://ec.europa.eu/newsroom/dae/redirection/document/118119)                                                                                                    |
| [08_digital_omnibus_regolamento_ue_2026_1744_IT.pdf](08_digital_omnibus_regolamento_ue_2026_1744_IT.pdf) |     41 | 2026-07-08     | atto legislativo modificativo       | [Fonte ufficiale](https://op.europa.eu/o/opportal-service/download-handler?identifier=b459c07f-86fb-11f1-bf5e-01aa75ed71a1&format=pdfa2a&language=it&productionSystem=cellar&part=) |

## Uso nel test

Carica gli otto PDF nella stessa raccolta: rientrano nel limite di dieci file e 50 MiB per batch e di 20 MiB per file. La cartella contiene anche questo indice e manifest.json; seleziona solo i PDF nel caricamento.

Il file 01 contiene il testo originario del 2024, mentre il file 08 contiene un atto modificativo del 2026. Non sono un testo consolidato. Per domande su scadenze o obblighi modificati, indica la versione o la data di riferimento e verifica che la risposta citi anche il documento modificativo. Gli orientamenti del 2025 e i codici volontari mantengono la propria data: il corpus permette di testare anche questi confronti temporali.

Gli orientamenti e i codici di buone pratiche vanno distinti dagli atti legislativi nel gold set e nella proposta ontologica. Evita di trattare i loro esempi come fatti su casi reali.

Il corpus copre definizioni, ruoli di fornitore e deployer, pratiche vietate, requisiti e categorie di rischio, modelli GPAI, obblighi documentali, copyright, sicurezza e rischio sistemico. Questi concetti ricorrono in documenti diversi e consentono domande multi-documento.

manifest.json registra fonti, versione, lingua, dimensione, pagine e SHA-256 per congelare il corpus degli esperimenti. Non contiene risultati di benchmark.
