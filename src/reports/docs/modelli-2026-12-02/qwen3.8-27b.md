---
modello: Qwen3.8-27B
sviluppatore: Qwen (Alibaba)
rilascio: 2026-08-14
licenza: Apache-2.0
repo: Qwen/Qwen3.8-27B (FP8 ufficiale Qwen/Qwen3.8-27B-FP8; nessuna base pubblicata)
gguf_in_uso: unsloth/Qwen3.8-27B-GGUF UD-IQ3_XXS (10,93 GB, scaricato il 15-10, prima della riquantizzazione Unsloth dell'11-11)
architettura: denso ibrido, 64 strati = 16 × (3 Gated DeltaNet + 1 attenzione con gate), più 1 strato MTP; multimodale
parametri: 27B, tutti attivi
attenzione: 24 teste Q, 4 KV, dim 256, solo sui 16 strati di attenzione; stato DeltaNet fisso
contesto_nativo: 262144 (fino a 1M con YaRN statico, sconsigliato sui testi corti)
precisione_nativa: BF16 (55,6 GB); unica quantizzazione ufficiale FP8 a blocchi di 128
ragionamento: acceso di default; reasoning_effort xhigh (default) / medium / low; preserve_thinking acceso di default
campionamento: con ragionamento 1.0/0.95/20, min_p 0, presence 0; senza ragionamento 0.7/0.8/20, min_p 0, presence 1.5
cache_kv: nessuna indicazione ufficiale; -ctk/-ctv toccano solo i 16 strati di attenzione
ruolo_daylex: insegnante (476/512 su src32)
letto_il: 2026-12-02
---
# Qwen3.8-27B

Note complete: [ricerca/qwen3.8-27b.md](ricerca/qwen3.8-27b.md).

## Come è costruito
- Stessa architettura del 9B, più grande: 64 strati, 48 Gated DeltaNet e 16 di attenzione piena (uno ogni 4). Hidden 5120,
  FFN 17408, vocabolario 248320. Non è un MoE: **ogni token legge tutti i 27B di pesi**.
- Cache KV solo sui 16 strati di attenzione: 64 KiB per token in f16, cioè 2 GiB a 32768 token, 4 GiB a 65536 e 8 GiB a 128K.
  Lo stato DeltaNet è fisso, circa 144 MiB per sequenza in f32.
- Testa MTP addestrata con più passi, presente nel GGUF Unsloth.
- Verificato sul nostro GGUF: 65 blocchi (64 + MTP), teste 24/4, dim 256, attenzione ogni 4 strati, contesto 262144,
  campionamento incorporato 1.0 / 0.95 / 20 come il `generation_config.json` ufficiale.

## Come va usato secondo Qwen
- **Ragionamento acceso di default**, spento per richiesta con `enable_thinking: false`.
- **Sforzo** (`reasoning_effort`): xhigh di default "for complex tasks demanding thorough analysis", medium "balancing accuracy
  and speed", low "efficient reasoning". Nel template ufficiale è testo nel system: xhigh e low aggiungono una frase, medium non
  aggiunge niente. Avvertenza dello sviluppatore: nei compiti agentici a più turni uno sforzo basso "can also lead to
  insufficient analysis, more failures, and repeated retries".
- **preserve_thinking acceso di default**: il ragionamento di tutti i turni resta nella cronologia (al contrario del 3.5, che
  va ripulito, e del 3.6, dove è opzionale). Il client deve rimandare `reasoning_content` in ogni turno, altrimenti il template
  scrive blocchi di pensiero vuoti.
- **Campionamento** (testuale): "Thinking Mode: temperature=1.0, top_p=0.95, top_k=20, min_p=0.0, presence_penalty=0.0" e
  "Instruct (or non-thinking) mode: temperature=0.7, top_p=0.80, top_k=20, min_p=0.0, presence_penalty=1.5".
- **Lunghezze**: con i framework che li separano, 262144 token di ragionamento e 131072 di risposta. Nessun limite di
  ragionamento raccomandato.
- **Strumenti**: XML `<tool_call><function=..><parameter=..>`, come il 3.6; il ragionamento va prima della chiamata, mai dopo.
- **Esecuzione**: Qwen raccomanda SGLang, vLLM o TokenSpeed; llama.cpp non è nominato nella scheda.
- **Fine-tuning**: Unsloth, Swift o LlamaFactory; nessuna base pubblicata, si parte dal modello post-addestrato. Il template
  ufficiale dal 07-11 ha i marcatori `{% generation %}` per la maschera di addestramento; quello Unsloth non li ha.

## Punti di forza e limiti dichiarati
- Con ragionamento: IFBench 79,5, GPQA Diamond 89,2, CoWorkBench 70,7 (lavoro professionale, diritto incluso ma non
  separato), HLE 30,8.
- Nessun benchmark di contesto lungo, multilingue o di scrittura nella scheda. Nessuna dichiarazione sulle lingue.
- Contro Inkling, nella tabella di Thinking Machines: pari sull'indice generale, migliore sul lavoro di conoscenza (GDPVal 1427
  contro 1319) e sulle allucinazioni (71,4% contro 63,4%), peggiore sul contesto lungo.

## Daylex oggi e uso ufficiale
| Punto | Daylex (queue23, insegnante) | Ufficiale | Scarto |
|---|---|---|---|
| File | UD-IQ3_XXS, ~3 bit | BF16, o FP8 | molto sotto la precisione addestrata; il 3 bit non è stato rifatto da Unsloth l'11-11 |
| Ragionamento | sempre spento | acceso, xhigh | modello misurato nel modo non predefinito |
| Campionamento | quello del server: 0,7 / 0,8 / 20 / min_p 0 | instruct: lo stesso **più presence 1,5** | manca presence 1,5 |
| Chiamate strutturate e revisione | 0,3 e temperatura 0 | nessuna indicazione | scelta nostra |
| Cache KV | q4_0, 65536 su 2 slot (1,1 GiB) | nessuna indicazione | f16 costerebbe 4 GiB e non entra accanto ai pesi IQ3; q8_0 (2,1 GiB) entra |
| Template | Unsloth: high→xhigh, ruolo developer, system uniti, niente marcatori di generazione | ufficiale del 07-11 | 66 righe diverse |

## Configurazione per il nostro hardware (da misurare)
- È la forma sbagliata per una GPU da 16 GB: denso, quindi ogni token legge tutti i pesi. Anche il Q4 (UD-Q4_K_XL 17,7 GB)
  non entra, e la parte in RAM si legge per intero a ogni token. La DDR4 a due canali di questa macchina arriva a circa 50
  GB/s teorici, quindi ogni GB spostato in RAM costa circa 20 ms per token.
  - UD-Q4_K_XL con circa 6 GB in RAM: stimati 5-8 token/s, da misurare.
  - Q8_0 (29 GB) con circa 17 GB in RAM: stimati 2-3 token/s.
  Con il ragionamento xhigh, che produce migliaia di token, nessuna delle due è praticabile per servire richieste in diretta.
- Come **insegnante** (generazione dei dati offline) la velocità conta meno: UD-Q4_K_XL o UD-Q5_K_XL, cache KV q8_0 o f16
  con un solo slot da 32768 (2 GiB in f16), ragionamento acceso con medium o xhigh e `--reasoning-budget` come tetto.
- **Template ufficiale** con `--chat-template-file`, e lo sforzo passato in `chat_template_kwargs`: il campo
  `reasoning_effort` in cima alla richiesta non ha effetto su questo modello (issue llama.cpp #27023, aperta).
- Rischio segnalato da un solo utente (discussione Unsloth #135): con quantizzazioni GGUF uniformi e xhigh, su compiti lunghi
  il ragionamento non si chiude. Va verificato con un tetto di token prima di usarlo.
- MTP: `--spec-type draft-mtp --spec-draft-n-max 2`, 1-2 GB in più; utile solo se i pesi stanno sulla GPU.

## Misure (queue24, src32, 512 casi di addestramento)
- Cache q8_0 contro q4_0, stesso file UD-IQ3_XXS: 478 contro 476 (+27 −25, p=0,89), 68 secondi al p50 in entrambe. La cache
  non è ciò che separa il Qwen da Inkling con cache f16 (490).

## Da verificare
- Velocità reale con i pesi divisi tra GPU e RAM, e chiusura del ragionamento a Q4/Q5.
- Effetto dei tre livelli di sforzo sull'italiano giuridico: Qwen non dà numeri per livello.
