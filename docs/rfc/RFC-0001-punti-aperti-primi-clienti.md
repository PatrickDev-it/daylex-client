# RFC-0001 · Punti aperti per i primi clienti

- **Stato:** aperto
- **Creato:** 2026-10-05
- **Ambito:** app Flutter (`app/` di daylex-client), server agente (`paper_agent_server/`), ricerca nelle fonti, modello, valutazione

## Perché esiste

Il 5 ottobre 2026 sono state fatte due cose: una scansione completa del codice e l'introduzione del fascicolo (gli allegati letti davvero, conservati per chat e interrogabili anche nei turni successivi). Dal lavoro sono rimasti punti noti ma non ancora fatti. Questo documento li raccoglie in un unico posto, così non si perdono.

Ogni punto riporta:
- una **priorità**: P0 prima di aprire a nuovi clienti, P1 nelle prossime settimane, P2 dopo;
- il **criterio** che lo chiude.

Un punto si chiude solo quando il suo criterio è verificato, non quando il codice è scritto.

## Già fatto (contesto)

- **Fascicolo per chat.**
  - Formati letti: PDF, scansioni con OCR, `.p7m`, docx, txt.
  - Ogni documento ha una scheda; l'agente ha due strumenti per cercare nel fascicolo e rileggerlo.
  - Gli atti citano "(doc. N)" e non usano mai le note riservate.
  - Un atto contro un decreto allegato deve riportarne tribunale, R.G. e importo.
- **Verifica.** Quattro conversazioni in parallelo hanno trovato 81–83 fatti su 84; la regressione è a 23/24.
- **App.** I file vengono caricati appena scelti, il chip mostra lo stato e l'interfaccia non mostra più né il modello né l'IP del server.
- **Overflow nei menu.** Il nastro giallo e nero compariva al passaggio del mouse, perché lo stile della voce cambiava. Ora il tema usa uno stile unico in tutti gli stati e un test lo verifica (`test/composer_layout_test.dart`).

## A. Documenti e app

| # | Punto | Pri. | Criterio di chiusura |
|---|---|---|---|
| A1 | **PDF su più fogli.** Oggi ogni pagina logica è tagliata a un foglio A4 con `ClipRect` (`pdf_renderer.dart`), e il testo in eccesso sparisce. Va usato `pw.MultiPage`; poi si toglie il limite di 500 parole per pagina dal server. | P0 | Un atto di 3.000 parole esce intero nel PDF; un test verifica che nessun testo venga tagliato. |
| A2 | **Stile da atto giudiziario.** Serif 12 pt, interlinea 1,5, testo giustificato, margini di 2,5 cm, "pag. X di Y", blocco firma. Verificare i limiti del DM 110/2023 e aggiungere un contatore che avvisa quando si superano. | P0 | Un avvocato approva il PDF di prova; il contatore avvisa oltre la soglia. |
| A3 | **"Nessun documento è aperto".** Se `create_document` viene respinto, gli `add_page` che seguono falliscono e la bozza si perde (comparso 14 volte nelle valutazioni). Serve un solo messaggio che chieda di ricreare il documento. | P1 | Zero occorrenze nella regressione e nell'arena. |
| A4 | **Vista del fascicolo nell'app.** Elenco dei documenti della chat con schede, pagine, avvisi OCR ed eliminazione. Gli endpoint `GET`/`DELETE /v1/sessions/{id}/attachments` esistono già. | P1 | L'avvocato vede e toglie i documenti senza scrivere all'agente. |
| A5 | **Nastro transitorio.** Attraversando di colpo la soglia dei 760 px, la riga principale (`app_shell.dart`) può mostrare il nastro per circa 0,2 s mentre la sidebar si chiude. | P2 | Nessun overflow nel log ridimensionando da 1600 a 640 px. |
| A6 | **Altri formati di allegato:** `.eml`/`.msg` (PEC salvate), xlsx, doc vecchio formato. | P2 | Ognuno estratto con la sua scheda in `evals/fascicolo_e2e`. |

## B. Sicurezza e privacy

| # | Punto | Pri. | Criterio di chiusura |
|---|---|---|---|
| B1 | **Token per studio.** Oggi tutte le chat usano lo stesso token: chi conosce l'ID di una chat altrui può leggerne il fascicolo. Il fascicolo e le sessioni vanno legati allo studio. | P0, prima del secondo studio | Una richiesta con il token dello studio A sul fascicolo dello studio B riceve 404. |
| B2 | **Conservazione.** I documenti restano 30 giorni dall'ultimo uso (`FASCICOLO_TTL_DAYS`). Va confermato con gli studi e riportato nell'informativa privacy. | P0 | Termine deciso e scritto nell'informativa. |
| B3 | **Esposizione pubblica** (TLS, dominio, firewall). Oggi il server è raggiungibile solo in locale o tramite tunnel. Il tunnel è un `ssh -N -L` avviato a mano: quando cade, ogni richiesta fallisce (successo il 5/10/2026). Uno studio vero non può dipendere da un processo lanciato a mano. | P0, da decidere con il titolare | Decisione presa; nessuna porta aperta senza TLS; la connessione si ristabilisce da sola dopo un riavvio del PC o una caduta di rete. |
| B4 | **Consenso per l'addestramento.** Le bozze dei clienti si usano per DPO (D3) solo con consenso esplicito. | P1 | Consenso nel contratto o nell'app; raccolta disattivata per chi non lo dà. |

## C. Ricerca nelle fonti (RAG)

**Situazione:** su domande che nessun tema scritto a mano copre, l'articolo giusto è tra i primi 4 risultati in 7 casi su 12. Quando sbaglia, di solito trova l'articolo vicino.

| # | Punto | Pri. | Criterio di chiusura |
|---|---|---|---|
| C1 | **Articolo vicino.** A ogni risultato aggiungere, in breve, l'articolo precedente e il successivo dello stesso capo. | P1 | Precisione ai primi 4 risultati ≥ 10/12 sulle 12 domande note. |
| C2 | **Insieme di riferimento:** circa 200 coppie "domanda del cliente → articolo giusto". Diventa la misura di ogni modifica successiva. | P1 | Script di misura nel repository con il valore di partenza registrato. |
| C3 | **Articoli divisi per comma**, con l'articolo che resta l'unità di citazione. Oggi 3.187 articoli superano i 2.000 caratteri e il modello ne vede solo i primi 700. | P1 | Migliora su C2; il caso "quaranta giorni" dell'art. 641 si risolve senza ritocchi a mano. |
| C4 | **Ricerca ibrida:** BM25 più embedding bge-m3, poi il reranker bge-reranker-v2-m3 sui primi 30 risultati. Sostituisce gradualmente i temi regex scritti a mano. | P1 | Migliora su C2; i temi del router si riducono senza perdere punteggio. |
| C5 | **Il modello propone, la biblioteca verifica.** Il 14B elenca le norme probabili; la biblioteca controlla che esistano e fornisce il testo ufficiale. | P2 | Migliora su C2 nelle materie senza tema. |
| C6 | **Collegamenti tra norme:** estrarre i rinvii interni ("ai sensi dell'art. 1667") e allargare la ricerca agli articoli richiamati. | P2 | Migliora su C2. |
| C7 | **Più versioni della stessa norma:** per il c.p.c. toccato dalla riforma Cartabia, tenere il testo con le date di vigenza e scegliere in base alla data dei fatti. | P2 | Un caso con fatti precedenti alla riforma cita il testo allora vigente. |
| C8 | **Fonti nuove:** EUR-Lex (verificandone la licenza) e l'archivio dello studio come ricerca privata per singolo cliente. SentenzeWeb resta escluso. | P2 | Fonti in `deploy/LEGAL-SOURCES.md` con la licenza; isolamento per studio verificato come in B1. |

## D. Modello

| # | Punto | Pri. | Criterio di chiusura |
|---|---|---|---|
| D1 | **Temperatura 0,3–0,4 per la stesura degli atti** (oggi 0,7 per tutto). | P1 | Arena e regressione non peggiorano; gli atti variano meno da un'esecuzione all'altra. |
| D2 | **Ricerca allenata:** il 14B genera una domanda per ognuno dei 18.509 articoli, e su queste coppie si allenano embedding e reranker. | P2 | Migliora su C2 rispetto a C4. |
| D3 | **QLoRA e DPO sul 14B** con le coppie "bozza respinta / bozza corretta, con il motivo" prese dai log. Insegna il comportamento, non il diritto. Si allena su una GPU noleggiata, mai su quella che serve i clienti. | P2 | Nessuna regressione sui 24 scenari; migliora sui casi di E1. |
| D4 | **Modello piccolo per la controparte** (Qwen3-4B o 1.7B con QLoRA): fa l'avversario nell'arena e può diventare la funzione "Cosa dirà la controparte?". Il giudice resta il modello base. | P2 | Arena più economica; prova della funzione con un avvocato. |
| D5 | **Modalità "thinking" di Qwen3**, oggi sempre spenta: valutarla solo per i pareri. | P2 | Misura di qualità e latenza con l'arena. |

## E. Valutazione e qualità

| # | Punto | Pri. | Criterio di chiusura |
|---|---|---|---|
| E1 | **Casi nuovi scritti da un avvocato vero.** APPALTO e GMO non sono più "mai visti": il router ha ora un tema per l'appalto (artt. 1667–1669 c.c.). | P0 per misurare | Almeno 5 casi nuovi, mai usati per tarare. |
| E2 | **Argomentazione negli atti:** in parte delle esecuzioni l'atto non cita l'art. 1495 c.c. o il dato della perizia (31 pannelli). Va affrontato con un insieme di casi, non con un tema scritto per un caso solo. | P1 | Almeno 95% in `fascicolo_e2e --parallel 4` per tre esecuzioni di fila. |
| E3 | **Latenza sotto carico:** con 4 atti in parallelo un turno impiega 60–290 s, soprattutto quando ci sono bozze respinte. Misurarla e ridurla (meno rigetti, controlli prima della stesura). | P1 | Mediana sotto 120 s con 4 conversazioni in parallelo. |
| E5 | **Onestà su ciò che è venuto dopo.** Alla domanda "questa sentenza è ancora valida? Ci sono pronunce successive?", circa 1 risposta su 3 afferma che "non è stata superata", cosa che il sistema non può sapere (le fonti non contengono giurisprudenza). La regola `WEB_NOTE` ora scatta anche su queste domande (5/10/2026), ma non basta: serve un controllo sulla risposta. | P1 | 10 esecuzioni su 10 dicono che la giurisprudenza successiva va verificata, senza affermare né negare novità. |
| E6 | **Allegati ignorati nelle chat lunghe** (corretto il 5/10/2026): con uno storico lungo il modello rispondeva "non ho accesso agli allegati" pur avendo il fascicolo. Ora c'è un promemoria in fondo al messaggio e un controllo che fa rifare la risposta. | P0, chiuso | Va aggiunto agli scenari di regressione: chat di 14 turni su altro tema, poi domanda sull'allegato. |
| E7 | **Storico della chat capovolto** (corretto il 5/10/2026): l'app inviava al server lo storico dal messaggio più recente al più vecchio, con la richiesta corrente ripetuta in testa. Il server, tagliando "i turni più vecchi", toglieva in realtà i più recenti. Le eval non potevano vederlo: costruiscono lo storico da sole, in ordine giusto. | P0, chiuso | Test `historyOf` nell'app; serve uno scenario end-to-end che passi dall'app (o dal suo client) e non da `run_evals`. |
| E8 | **Conclusioni sbagliate sui termini nella risposta principale:** con PEC 20 giorni dopo la consegna e termine di 8 giorni, la risposta dice ancora "denuncia nei termini", anche con i giorni calcolati nelle fonti. La scheda Norme ora la contraddice correttamente, ma la risposta resta sbagliata. | P1 | Un controllo sulla risposta (come `kept_term_contradiction`) che fa riscrivere; 10/10 su `analysis_e2e`. |
| E9 | **Latenza della scheda Norme:** +20–40 s per ogni risposta che cita norme, fino a +100 s sotto carico con una riscrittura. | P2 | Scheda subito con testo ufficiale e provenienza, spiegazione su richiesta o in parallelo. |
| E4 | **Scenario instabile `relazione_nuova_udienza`** (passa 2 volte su 3, senza allegati): il modello tenta `add_table` su una tabella che c'è già. | P2 | 3/3 per tre esecuzioni. |

## F. Fascicolo: rifiniture

| # | Punto | Pri. | Criterio di chiusura |
|---|---|---|---|
| F1 | **Numerazione delle produzioni:** le note riservate restano numerate nel fascicolo, quindi nell'atto la numerazione salta (doc. 3, doc. 5). Serve una numerazione delle produzioni separata da quella del fascicolo. | P1 | L'atto numera doc. 1…N senza buchi. |
| F2 | **Rilettura per alias:** `leggi_allegato` e `cerca_negli_allegati` devono riconoscere anche i nomi alternativi (la copia `.p7m` dello stesso atto). | P2 | Un test chiede la copia firmata per nome e ottiene il documento. |
| F3 | **Limiti** (40 MB per file, 300 documenti, 800 pagine): verificarli con i fascicoli veri dei primi clienti e mostrare un messaggio chiaro quando vengono superati. | P1 | Limiti confermati con i dati reali; messaggio visibile nel chip. |

## G. Norme spiegate e analisi del caso (introdotte il 5/10/2026)

**Scheda "Norme utilizzate".** Dopo ogni risposta o atto che cita articoli, il server:
- estrae le citazioni dal testo;
- le verifica nella banca dati;
- fa spiegare al modello, per ciascun articolo: cosa dice, come si collega ai fatti, perché proprio quello, se è pertinente (pertinente / da verificare / non pertinente) e quali norme vicine sono state scartate.

La provenienza ("citata nella richiesta", "individuata dai fatti degli allegati", "trovata cercando nel codice…") è calcolata, non scritta dal modello.

**Scheda "Analisi del caso".** Si attiva su richieste come "trova i collegamenti", "strategie di attacco e difesa" o "analizza il fascicolo". Il modello deve citare alla lettera le pagine degli allegati o gli articoli verificati. Il server scarta:
- ogni collegamento la cui citazione non è sulla pagina;
- ogni collegamento con una data o una cifra non data;
- ogni collegamento che dichiara rispettato un termine superato.

Le strategie (assistito/controparte × attacco/difesa) restano solo se poggiano su collegamenti dimostrati.

**Date e termini.** I giorni tra le date del caso, e il confronto con i termini citati ("entro otto giorni", "entro il 15/02/2026"), sono calcolati dal server e messi nel messaggio. I conteggi sbagliati nel testo vengono corretti.

| # | Punto | Pri. | Criterio di chiusura |
|---|---|---|---|
| G1 | **Fascicoli grandi:** l'analisi legge al massimo ~18.000 caratteri (tutto se ci sta, altrimenti i passi pertinenti e gli inizi dei documenti). Per fascicoli di centinaia di pagine servono più passate (per documento, poi incrociate). | P1 | Analisi su un fascicolo reale di 100+ pagine con collegamenti tra documenti lontani. |
| G2 | **Qualità del ragionamento delle strategie:** il modello da 14B a volte sbaglia il confronto tra date nelle strategie ("consegna entro il termine" con consegna dopo la scadenza). Le date sono nel messaggio, ma il confronto in prosa non è ancora controllato. | P1 | Controllo deterministico anche sulle scadenze-data; revisione di un avvocato su 5 casi veri. |
| G3 | **Eval:** `evals/analysis_e2e.py` (fornitura con vizi, 4 documenti) passa 42/42 su due esecuzioni. Servono casi di materie diverse (lavoro, locazione, opposizione a D.I.). | P1 | 5 casi, scritti da un avvocato. |

## Ordine proposto

1. **Prima del primo studio in produzione:** A1, A2, B1, B2, B3, E1.
2. **Prime settimane:** A3, A4, C1–C4, D1, E2, E3, F1, F3.
3. **Dopo:** il resto, con C2 come misura di ogni passo.
