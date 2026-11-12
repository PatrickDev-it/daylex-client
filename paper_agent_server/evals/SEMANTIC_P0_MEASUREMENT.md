# P0: misura prima di P1 — 2 novembre 2026

## Perimetro e significato dei verdetti

La batteria contiene 65 frasi complete italiane, 14 gruppi di fonti sintetiche, 27
affermazioni sostenute, 23 contraddette, 14 non decidibili e un conflitto. I casi
coprono negazione, congiunzione, date, importi, parti, condizioni, causa, attore della
decisione, esito, quantificatori, fasce normative e trasferimento da un precedente al
fascicolo corrente. Non sono documenti dei clienti. La chiave e il testo di ogni caso
sono in `semantic_gold.py`; le risposte grezze in `out/semantic-p0-baseline.json` e
`out/semantic-judge-pilot.json`.

`TRACEABLE` nel P0 certifica solo che alcuni riferimenti o valori compaiono nella
fonte. Non significa che l'intera frase sia conseguenza della fonte. `UNSUPPORTED`
segnala un'incongruenza rilevata dai controlli deterministici; non misura da solo
un blocco effettivo della risposta dell'agente.

## Controllo deterministico P0

Comando: `python -m evals.semantic_benchmark --output evals/out/semantic-p0-baseline.json`.

| Verità etichettata | TRACEABLE | UNSUPPORTED | UNKNOWN |
|---|---:|---:|---:|
| Sostenuta | 24 | 1 | 2 |
| Contraddetta | 20 | 1 | 2 |
| Prova insufficiente | 10 | 1 | 3 |
| Fonti in conflitto | 1 | 0 | 0 |

31/38 frasi non sostenute risultano `TRACEABLE`: un sistema che promuovesse questo
stato a prova semantica sbaglierebbe nell'81,6% dei casi negativi della batteria.
Una frase corretta su 27 riceve `UNSUPPORTED`: la norma fissa 518 € per valori
oltre 26.000 € e fino a 52.000 €, ma il checker interpreta 40.000 € come cifra
non presente letteralmente. Tempo locale p50 0,20 ms, p95 0,42 ms per frase.

## Giudice semantico esplorativo sul modello effettivo

Qwen3.8-27B UD-IQ3_XXS sul server GPU, `temperature=0`, JSON vincolato,
conoscenza esterna esclusa, 65 casi × 2 ordini (fonti/frase, frase/fonti) × 2
ripetizioni = 260 richieste; quattro concorrenti. Un giudice generativo resta
una misura sperimentale, non un oracolo di verità.

| Verità etichettata | Sostenuta | Contraddetta | Insufficiente | Conflitto |
|---|---:|---:|---:|---:|
| Sostenuta | 104 | 0 | 4 | 0 |
| Contraddetta | 0 | 82 | 10 | 0 |
| Insufficiente | 0 | 8 | 48 | 0 |
| Conflitto | 0 | 4 | 0 | 0 |

234/260 verdetti coincidono con l'etichetta (90%). Fonti prima della frase:
62/65 (95,4%); frase prima delle fonti: 55/65 (84,6%). Sette casi cambiano
verdetto con l'ordine. Le due ripetizioni nello stesso ordine coincidono tutte:
la temperatura zero non elimina la sensibilità al formato. Cinque citazioni su
260 non sono sottostringhe letterali delle fonti (ellissi o refuso).

Tempo per richiesta p50 5,04 s, p95 6,81 s; 86.536 token di input e 17.165
di output complessivi, cioè circa 333 + 66 token per verdetto. I tempi sono
misurati con quattro richieste simultanee e modello già carico; il valore per
una risposta completa dell'agente va misurato separatamente. Le 260 osservazioni
non sono indipendenti: solo 65 frasi e 14 gruppi di fonti.

### Audit semantico del corpus e degli errori

- `perizia-5`: la fonte dice *cucina* ma non esclude esplicitamente il *bagno*;
  l'etichetta «contraddetta» è contestabile.
- `precedente-4`: Alfa chiede a Beta, ma il testo non dice che Beta sia la sola
  controparte. «Gamma è controparte di Alfa» è non provato, non dimostrato falso;
  l'etichetta «contraddetta» è errata.
- Escludendo **prima dell'interpretazione finale** questi due casi, il dato è
  230/252 (91,3%); fonti prima 61/63 (96,8%), frase prima 54/63 (85,7%).
  È un audit successivo alla prova, quindi non è una stima indipendente.
- `conflitto-1`: lettera di parte e contabilità danno versioni discordanti;
  il modello privilegia la contabilità e marca «contraddetta». La classe
  «conflitto» ha un solo caso: non si può stimare affidabilità per questa classe.
- `condizione-1`: in ordine inverso scambia «se riparato, eviterebbe il danno»
  per un'affermazione che la riparazione sia avvenuta. `conflitto-2` non riconosce
  sempre che «Beta sostiene» attribuisce un'affermazione senza accreditarla.
- `condizione-2` non distingue bene «perizia non ha verificato» da «perizia ha
  accertato»; `bonifico-4`, `fornitori-3` e `relata-5` scambiano talvolta assenza
  di prova per prova contraria. `norma-4` scambia una fascia non coperta dalla
  fonte per un valore escluso dalla fonte.

L'affidabilità fuori da frasi sintetiche, su OCR, allegati contraddittori e
risposte generate liberamente, resta **non misurata** da questa batteria.

## Confronto end-to-end isolato: API installata / codice P0

Quattro scenari identici (`nota_cliente_semplice`, `diffida_domanda`,
`domanda_opposizione_di`, `parere_caparra`) sono stati eseguiti una volta sulla
stessa GPU e sullo stesso modello, in serie: prima il codice installato
(`819b31c83039`), poi il codice locale P0 (`7c34e9abb76b`). Le API di prova
erano su `127.0.0.1:8791/8792`, con stato e log separati; nessuna API pubblica
è stata avviata. Dati grezzi: `out/agent-ab.json`; risposte e documenti:
`out/agent-reports/`.

| Scenario | API installata | P0 | Osservazione |
|---|---:|---:|---|
| Nota al cliente | 99,39 s; 9/10 | 30,34 s; 9/10 | Il test installato segnala falsamente `3.200,00 €` come inventato rispetto a `3.200 €`. P0 produce una seconda pagina vuota: errore reale. |
| Domanda sulla diffida | 9,75 s; 7/7 | 9,54 s; 7/7 | Entrambe rispondono correttamente e senza modificare il documento. |
| Opposizione a decreto ingiuntivo | 28,04 s; 5/5 | 45,91 s; 5/5 | P0 fornisce più dettagli e usa più token. |
| Parere sulla caparra | 78,25 s; 9/9 | 83,70 s; 9/9 | I controlli automatici passano, ma entrambe le versioni assumono fatti non dimostrati. |

Totale: 30/31 controlli automatici per entrambe; 215,43 s/9 passaggi/70.218
token prompt/4.578 output per l'installato, 169,49 s/10 passaggi/85.175
prompt/4.422 output per P0. L'aumento di token prompt è **21,3%**. La riduzione
apparente dei tempi complessivi **non** dimostra maggiore efficienza: il secondo
run beneficia potenzialmente della cache (71.127 contro 59.154 token già in
cache) e la nota P0 termina più presto con una pagina vuota. Quattro casi in
ordine fisso, senza ripetizioni, non stimano una distribuzione di latenza.

Audit manuale della naturalezza e del contenuto: la baseline espone messaggi
di autocorrezione nella nota; P0 espone «Ho quanto serve ... Redigo il parere»
nella risposta. Le due risposte brevi sulla diffida restano chiare. Nel P0 la
nota afferma che il perito ha «finito il suo lavoro», mentre la fonte parla di
**bozza** depositata. Entrambi i pareri trattano la mancata presenza alla
stipula come inadempimento già accertato e dichiarano non pattuita una clausola
di recesso senza avere il preliminare. La baseline aggiunge che il preliminare
era di compravendita e menziona un rogito: dettagli assenti dal quesito. I
controlli automatici 9/9 del parere non catturano queste inferenze.

La verifica di naturalezza è qualitativa su quattro coppie e non cieca;
non produce un punteggio generalizzabile. Il confronto misura il pacchetto P0
nel suo complesso, non isola l'effetto di una singola patch.

## Decisione tecnica

La verità del mondo e il sostegno documentale sono proprietà diverse. Nessuno
dei due controlli misura la prima; il P0 non misura neppure il sostegno
semantico dell'intera frase. Il giudice semantico promette una verifica più
ampia, ma errore, ordine, citazioni inventate e costo impediscono di usarlo
come blocco rigido. P1 resta sospeso fino a una batteria indipendente, etichette
revisionate da legali e una prova end-to-end ripetuta e cieca sulla naturalezza
e sulla fedeltà delle risposte. Le metriche automatiche attuali non distinguono
una pagina vuota da un'affermazione giuridica indebitamente certa.

Riferimenti metodologici: [RARR](https://aclanthology.org/2023.acl-long.910/)
sulla revisione minima di attribuzioni; [LegalHalBench](https://aclanthology.org/2025.coling-main.298/)
sulla valutazione delle allucinazioni legali; [valutazione dei giudici LLM](https://aclanthology.org/2026.groundlm-1.64/)
sulla sensibilità dei verdetti.
