# Pulizia del disco del trainer, 07-12-2026

Il disco principale aveva 76 GB liberi, con una soglia di sicurezza di circa 69. Su richiesta dell'utente, con il suo
consenso esplicito, è stato tolto tutto ciò che si riscarica o si rigenera. È rimasto ciò che è costato addestramento
o calcolo, e ciò che un servizio usa adesso. Dopo la pulizia i GB liberi sono **231**.

## Tolto, e come riaverlo

Le impronte SHA-256 di ogni file tolto sono in `sha256.txt`. Un file riscaricato si verifica con
`sha256sum -c` dopo averlo rimesso nello stesso percorso.

| Percorso (prima) | GB | Fonte |
|---|---|---|
| `models/Qwen3.8-27B-UD-IQ3_XXS.gguf` | 10,9 | `unsloth/Qwen3.8-27B-GGUF`, file del 15-10, cioè una revisione precedente alla riquantizzazione dell'11-11: va presa dalla storia del repo e verificata con l'impronta |
| `models/gemma-4-E2B-it-Q4_K_M.gguf` | 3,1 | `deploy/voice.env`: `VOICE_MODEL_URL` (revisione 0314792d) e `VOICE_MODEL_SHA256` |
| `models/gemma-3-270m-it-Q8_0.gguf` | 0,3 | `unsloth/gemma-3-270m-it-GGUF` (dossier `modelli-2026-12-02`) |
| `models/candidates/Inkling-2-Mini-UD-Q8_K_XL.gguf`, `UD-IQ3_XXS.gguf` | 22 + 11 | `unsloth/Inkling-2-Mini-GGUF@8078d149` |
| `models/candidates/gemma-4-26B-A4B-it-qat-q4_0.gguf` | 14 | QAT Q4_0 ufficiale di `google/gemma-4-26B-A4B-it` |
| `models/candidates/gemma-4-12b-it-Q4_K_M.gguf` | 6,7 | `unsloth/gemma-4-12b-it-GGUF` Q4_K_M |
| `models/vert2/Spark-X2.5-4B-Q8_0.gguf` | 4,1 | `XHToken/Spark-X2.5-4B-GGUF` Q8_0 |
| `train/hf/Qwen3.5-9B` | 19 | `Qwen/Qwen3.5-9B`, revisione `c202236235762e1c871ad0ccb60c8ee5ba337b9a` |
| `train/hf/Spark-X2.5-4B` | 7,7 | `XHToken/Spark-X2.5-4B` (revisione non registrata: fanno fede le impronte) |
| `train/hf/gemma-4-12B-it-nf4` | 7,2 | `google/gemma-4-12B-it` quantizzato in bnb-nf4 (copia locale, rigenerabile) |
| `tts/models/Qwen3-TTS-12Hz-1.7B-Base`, `-VoiceDesign` | 8,6 | `Qwen/Qwen3-TTS-12Hz-1.7B-Base` `fd4b2543`, `-VoiceDesign` `5ecdb673` |
| `vms/iso/win11-ent-eval-it.iso`, `noble-cloudimg-amd64.img` | 8,3 | ISO di valutazione Microsoft e immagine cloud Ubuntu 24.04; il disco della VM Linux non ha un'immagine base, e la ISO Windows serve solo se esiste il file `install` |
| `train/venv` (Python 3.12) | 7,3 | pacchetti in `train-venv.freeze.txt` (torch 2.11.0+cu128, transformers 5.17.0) |
| `experiments/vert-20261127/trainenv` (Python 3.14) | 7,1 | pacchetti in `trainenv.freeze.txt` (transformers 5.24.1). `recipe/lora.sh` lo cerca in `$V/trainenv` |
| Cache: uv, pip, torch, Hugging Face (voce), `.nv`, `.triton`, `train/triton-cache`, `train/cache`, pip e pub di daylex | ~21 | si riempiono da sole |
| `/var/tmp/daylex-*` (avanzi del 24-25-11), build dell'app prima di b3201, cache apt | ~5 | non servono più |

## Tenuto

- Addestrato o calcolato:
  - `models/vertical` (adattatori, dataset, ricetta), incluso il 27B "mixed" scartato;
  - `tts/runs`, `tts/scratch`, `tts/datasets`, i dischi delle VM;
  - i risultati in `experiments`, compresi i backup di paperagent e di retrieval;
  - la build `llama-new`.
- In uso: il 9B di produzione `Qwen3.5-9B-Q4_K_M.gguf`, i pesi dell'OCR (MiniCPM, PP-DocLayoutV3, paddle_upright),
  l'ambiente `ocr/prodenv` del banco di fedeltà, le cache Hugging Face e i dati dell'app dell'utente daylex.
- `deploy/q8_lab.py` e `q8_artifacts.py` nominano ancora percorsi tolti: sono attrezzi del vaglio Q8 di novembre, non
  della produzione.
