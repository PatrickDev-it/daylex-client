# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (07-12 notte)
- Un solo ramo: `master`. HEAD c59bc9d (doc_extract 0.5.0) sopra 4a6fc59 (banco di fedeltà, doc_extract 0.4.0,
  page_ocr 0.2.0, server). Nessun push: l'unico remote è `daylex-client`.
  - Tag di archivio: `archive/vert-20261127`, `archive/main-checkout-20261207`, `archive/main-worktree-20261127`,
    `archive/browser-20261121`, `archive/daylex-20261121`, `archive/security-client-20261120`.
  - I file di memoria .sinapsi si committano a parte (come 4e10fa6).
- `python check.py --host trainer` su c59bc9d: exit 0 (moduli 202, server 1781 passati e 1 saltato, ruff, tripwire 0).
- **Produzione = server di novembre** (source 5d72f152bf6e; ultimo backup api `workflow-20261112`).
  - Non ha doc_extract, agent_providers, page_ocr né il servizio MiniCPM (/opt/daylex/ocr assente, daylex-ocr-model
    inactive); daylex-ocr usa il vecchio ocr_worker.
  - Quindi il deploy "dei soli moduli" non esiste: rilasciarli vuol dire rilasciare il server di master
    (install.sh: venv con modules.txt, OCR con uv, poi rollout-api.sh), cioè rfc/064.
  - **Decide l'utente**: rfc/064 completo, oppure il server di master col 9B di produzione senza LoRA (da misurare
    prima: oggi il confronto è sul 9B + v1).
- Una sola RFC viva: **rfc/064**, il piano di rilascio. La regola di rfc/063 resta: nessuna nuova regola del server che
  legga la richiesta senza un RFC.
- Daylex in manutenzione con 2 esenzioni; `deploy/maintenance.sh message "..."` cambia il testo.
  - Finché è in manutenzione le prove possono fermare daylex-llm.
  - daylex-llm e daylex-api sono attivi.

## Fedeltà dei documenti (banco src/server/evals/fidelity.py)
- `make`: 14 documenti × 10 varianti. `read`: passa per fascicolo.extract con l'OCR in-process. `score`: misura
  esatti, alterati, silenziosi, righe di tabella, fantasmi e CER.
- Host: F=/srv/daylex/experiments/vert-20261127/fidelity.
  - Lettura: `[SRC=dir] $F/fidelity_read.sh SET_DIR [--only ...]`, ~70 min per 140 file, unità daylex-* a nice 19.
  - Restano: set/ (verità e baseline), set4/ (letture finali), src5/, reports/, logprobs/ (probe 07-12, 2 MB).
- Risultato (set4 con doc_extract 0.5.0):
  - per variante: 100% tranne copy 99,75% e fax 99,01%; righe 90/90; 0 mancanti; 0 fantasmi; CER ≤ 0,014.
  - Alterati 5, tutti segnalati tranne 1: "DLgs.", che Library.norms_in legge comunque come D.Lgs.
- doc_extract 0.5.0, `LEGAL_REFERENCE` in identifiers.py: sigle d'atto `_ACTS`/`_OTHER_ACTS`, codici
  `_CODES`/`_OTHER_CODES`, suffissi latini. Un nuovo falso positivo si corregge aggiungendo la forma a `_OTHER_*`.
- Logprob dell'OCR: llama-server li dà anche per le immagini e con draft-dspark (pre-campionamento, default).
  - Il modello però sbaglia con sicurezza (0,99-1,0), quindi non servono come segnale.
  - Probe riusabile: scratch logprob_probe.py (proxy che aggiunge `logprobs` e registra), copia in $F/logprobs.
- Refusi di parola ("PROSPETO"): lasciati, per scelta.

## Prossimi passi
1. L'utente decide il rilascio: rfc/064, oppure il server di master separato, con misura prima.
2. Passo 4 del piano: un banco più difficile (fax veri, pagine storte, timbri sul testo, foto con prospettiva). Solo su
   quello si confronta MiniCPM con TeleOCR (Apache, 1,2B, nessun GGUF: servirebbero vLLM o transformers su GPU) e con
   PaddleOCR-VL 1.6 (GGUF della comunità). Il disco ha 76 GB liberi contro una soglia di ~69, quindi c'è poco margine
   per i pesi.
3. Correzioni della revisione critica: A2 (c.p.c senza punto cade su c.p.), A1, M1, A5 per pagina, A3, A6, licenza e
   py.typed; poi le strutturali.
4. Riavvio dell'host (kernel 7.0.0-44 in attesa).

## Revisione critica del 07-12 (aperta; l'utente sceglie)
- A1 browser: `window.__embeddedBrowser` globale, id prevedibili, `onMessage` si fida di tutto.
- A2 citazioni: "c.p.c"/"c.p.p"/"c.p.a" senza punto finale cadono sull'alias c.p. (catalog.py:47,53).
- A3 timeout tool senza rilettura (dispatch.py:345).
- A4 `lean` assente in vari percorsi (rfc/063).
- A5 PDF senza `except` per pagina; PDFium sotto lock nel processo API.
- A6 ProviderError mai letto, troncamento max_tokens trattato come successo.
- M1-M6: untrusted scartato, cifre fuori dalla FTS, gold di retrieval assente, guard zip in docx, browser Windows,
  durabilità delle run.
- Trasversali: nessuna licenza, nessuna CI per server e moduli, nessun py.typed, extras con `==`, page_ocr fuori da ruff.

## Il confronto che decide (McNemar esatto; queue26 dev, queue27 test)
| Configurazione | dev | test | run_evals dev + test | p50 |
|---|---|---|---|---|
| p-9b-prod: produzione, 9B base | 52 | 60 | 12 + 12 | 30 s |
| v-9b-lean32: 9B + v1, server snello | 244 | 251 | 24 + 24 | 24 s |
| wi-f16-32: Inkling scrittore | 247 | 219 | 29 + 28 | 52 s |
| wt-q8-32: Qwen 27B scrittore | 252 | 236 | 25 + 27 | 61 s |
- Manca prima del rilascio (rfc/064 §1): confronto per famiglia, scenari realistici, `relazione_sei_temi`, prova a 20 utenti.
- Modelli in `/srv/daylex/models/vertical` (0444, SHA256SUMS); catalogo in `src/reports/docs/modelli-verticalizzati/`.

## Non toccare
- tts, vms, la cache HF vocale, Qwen3.8-27B-UD-IQ3_XXS, train/hf, gemma-4-E2B, il 9B di produzione, i file Inkling e
  Gemma 26B, /srv/daylex/models/vertical (sola lettura), srcprod, src32, i pesi OCR in /srv/daylex/models.

## Vincoli
- Mai leggere /etc/daylex/*.env: anche common.env, quindi la porta va presa da src/server/deploy/common.env (API 8787).
- Solo dati sintetici. GPU solo con unità daylex-*. Mai modificare uno script in esecuzione (solo .new + mv).
- Nessuna notifica push non richiesta. Mai scrivere su /mnt/daylex-model-audit.
- Scrivere solo nel workspace; file temporanei nello scratchpad; worktree in .claude/worktrees.
- Test solo con `python check.py --host trainer` o in una cartella /tmp propria sull'host.
- Un ramo condiviso si sposta solo con `git update-ref`. Un cambio di modulo alza la versione e ha una nota nel README.
- Il bash di questo PC collassa `\\` anche negli heredoc quotati: per scrivere regex usare Edit o Write.
