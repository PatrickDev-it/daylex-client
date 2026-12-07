---
modello: Gemma 4 12B instruct ("12B Unified")
sviluppatore: Google DeepMind
rilascio: 2026-06-03 (famiglia Gemma 4 dal 2026-04-02)
licenza: Apache-2.0
repo: google/gemma-4-12B-it
gguf_in_uso: unsloth/gemma-4-12b-it-GGUF Q4_K_M (7,11 GB, non QAT); addestramento da una copia bnb-nf4
architettura: denso, 48 strati (40 a finestra 1024 + 8 globali, uno ogni 6), testo+immagine+audio senza encoder
parametri: 11,95B
attenzione: finestra 8 teste KV dim 256; globali 1 testa KV dim 512 con K=V; p-RoPE sulle globali
contesto_nativo: 262144
precisione_nativa: BF16; QAT ufficiale Q4_0 (GGUF 6,98 GB) e w4a16
ragionamento: token <|think|> nel system; template enable_thinking (default false); nessun livello di sforzo
campionamento: temperature 1.0, top_p 0.95, top_k 64, per ogni uso
cache_kv: nessuna indicazione ufficiale; misure di terzi sulla famiglia sconsigliano q4_0
ruolo_daylex: candidato scrittore
letto_il: 2026-12-02
---
# Gemma 4 12B

Note complete e fonti: [ricerca/gemma-4-12b-it.md](ricerca/gemma-4-12b-it.md), dove ci sono anche i fatti comuni alla famiglia
Gemma 4.

## Come è costruito
- Denso, 11,95B, 48 strati: 40 a finestra scorrevole di 1024 e 8 globali (strati 6, 12, …, 48). Nessun MoE, nessun embedding per
  strato, nessuna condivisione di KV.
- Le globali hanno 1 sola testa KV da 512, con chiavi e valori unificati: la cache che cresce col contesto è piccola,
  16 KiB per token in f16 (2,1 GB a 128K). La parte a finestra è fissa, circa 0,34 GB.
- Contesto nativo 256K senza estensioni. Vocabolario 262.144. Aggiunto alla famiglia a giugno 2026 come modello per 16 GB di VRAM.
- Verificato sul nostro GGUF: 48 strati, schema 5:1, finestra 1024, teste KV 8 e 1, softcap 30, campionamento incorporato
  1.0 / 0.95 / 64.

## Come va usato secondo Google
- **Campionamento**, testuale: "Use the following standardized sampling configuration across all use cases: temperature=1.0,
  top_p=0.95, top_k=64". Nessun min_p e nessuna penalità.
- **Ragionamento**: si accende mettendo `<|think|>` all'inizio del system; nel template è `enable_thinking`. Spento, il 12B
  emette comunque un canale di pensiero vuoto, e il template lo aggiunge da sé. **Tutti i benchmark del rapporto tecnico sono
  in modalità ragionamento.** Non esistono livelli di sforzo né budget ufficiali.
- **Multi-turno**: nella cronologia va solo la risposta finale. Il ragionamento dei turni precedenti non va reinserito, tranne
  nei turni con chiamate a strumenti. Il template lo applica da sé.
- **System**: ruolo nativo; ragionamento e strumenti stanno in un unico turno di system.
- **Strumenti**: formato proprio `<|tool_call>call:nome{...}<tool_call|>`. Le stringhe sono delimitate da `<|"|>`.
- **Quantizzazione**: "prefer a QAT build over a generic Q4". Secondo Unsloth il 12B è il più fragile della famiglia a 4 bit:
  il token più probabile coincide con BF16 nell'88,8% dei casi con QAT e nel 74,1% con un Q4_0 ingenuo.
- **Speculazione**: drafter MTP ufficiale da 400M, "exact same quality", fino a 3 volte più veloce.
- **Fine-tuning**:
  - LoRA sul modello -it, lr da 1e-4 a 2e-4, prompt mascherato, stop su `<turn|>` e `<eos>`.
  - Per conservare il ragionamento, almeno il 50% degli esempi deve contenerlo.
  - Negli esempi senza ragionamento va messo il canale vuoto `<|channel>thought\n<channel|>`.
  - L'adattatore va unito a una base a 16 bit, non a una a 4 bit.
  - Per il solo testo, escludere le torri di visione e audio.

## Punti di forza e limiti dichiarati
- In ragionamento: IFEval 97,2, IFBench 74,0 (sopra il 26B-A4B, 72,0), Tau2 69,0, MMLU Pro 77,2, GPQA 78,8, MMMLU 83,4,
  RULER 128K 91,2.
- Limiti dichiarati: accuratezza fattuale, sfumature, compiti aperti molto complessi.
- L'italiano non è nominato tra le lingue ufficiali: la lista dei "35+" non è pubblicata, e non c'è nessun benchmark di testo
  in italiano.

## Daylex oggi e uso ufficiale
| Punto | Daylex | Ufficiale | Scarto |
|---|---|---|---|
| File | Q4_K_M generico | QAT Q4_0 di Google | quantizzazione non QAT sul modello più fragile della famiglia |
| Campionamento del modello | 1.0 / 0.95 / 64 | uguale | conforme |
| Chiamate strutturate | 0,3 / 0,8 / 20 | 1.0 / 0.95 / 64 | fuori specifica |
| Revisione nella coppia | temperatura 0 | 1.0 / 0.95 / 64 | fuori specifica |
| Ragionamento | sempre spento | i benchmark sono con ragionamento | modello sotto le sue prestazioni dichiarate |
| Cache KV | q4_0 | nessuna indicazione; f16 costa poco | sul 26B-A4B (unico della famiglia misurato) q4_0 è l'impostazione peggiore |
| Template | luglio 2026 di Google + tolleranza di Unsloth per gli argomenti in stringa | luglio 2026 | conforme |
| LoRA | addestrata su copia nf4, applicata a Q4_K_M | base a 16 bit | basi diverse tra addestramento e uso |

## Configurazione per il nostro hardware (da misurare)
- **File**: QAT Q4_0 di Google (`google/gemma-4-12B-it-qat-q4_0-gguf`, 6,98 GB), tutto sulla GPU.
- **Cache KV f16**: 32768 token per slot costano circa 0,5 GB per slot sulle globali, più la finestra. Si possono tenere 3-4
  slot accanto al revisore, oppure 8 slot da solo.
- **Sampling** ufficiale su tutte le chiamate. Ragionamento: misurare spento e acceso, con `--reasoning on|off` (nella nostra
  build `--reasoning auto` lo accende per Gemma 4 se il client non lo spegne).
- **Drafter MTP** per la velocità di scrittura: `--spec-type draft-mtp --spec-draft-n-max 2`, circa 2 GB in più. Va verificata
  la divergenza segnalata su basi quantizzate (#25618).
- **Verticalizzazione**: addestrare dalla base QAT non quantizzata a 16 bit (`-qat-q4_0-unquantized`) e convertire dopo. Il
  50% di esempi con ragionamento serve se il ragionamento resta acceso nell'uso.

## Da verificare
- Effetto della cache q8_0 o q4_0 sul 12B: l'unica misura pubblica riguarda il 26B-A4B e il 31B.
- Qualità in italiano giuridico con e senza ragionamento.
- Se la LoRA mantiene la qualità QAT dopo la conversione in Q4_0: nessun dato pubblico.
