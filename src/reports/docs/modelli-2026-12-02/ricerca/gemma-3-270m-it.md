# Gemma 3 270M instruct — research notes

Retrieved: 2026-12-02. Every fact carries [S#] (Google/developer) or [T#] (THIRD-PARTY); `NOT FOUND` = no source states it; `DERIVED` = my
arithmetic from an official/mirrored file. This is a GEMMA 3 model (2025), not Gemma 4: no thinking mode, no system role, no native
tool tokens. Own S#/T# numbering (list at the end). Caveat: `google/gemma-3-270m-it` is a GATED repo, so config.json /
generation_config.json / chat_template could not be read from Google; I read the Unsloth mirror `unsloth/gemma-3-270m-it` raw (its
README is a verbatim copy of Google's card; its config carries `"unsloth_fixed": true`, its template is "Unsloth Chat template fixes").

## 1. Identity
- Real official release: `google/gemma-3-270m-it` (pre-trained: `google/gemma-3-270m`), Google DeepMind, announced 2025-08-14 [S2]. Gated: accept Google's Gemma license on the Hub [S1].
  A QAT variant `google/gemma-3-270m-it-qat-q4_0-unquantized` exists (gated; BF16 safetensors; "The checkpoint in this repository is unquantized, please make sure to quantize with Q4_0 with your favorite tool") [S4].
- GGUF used here: `gemma-3-270m-it-Q8_0` = in all likelihood `unsloth/gemma-3-270m-it-GGUF` Q8_0, 292 MB (F16 543 MB, Q4_K_M 253 MB) THIRD-PARTY [T2]; a ggml-org twin may exist (NOT checked).
- Official doc: Gemma 1-3 prompt format on gemma.ai (301 from ai.google.dev) [S3].

## 2. Architecture (as built)
- Type: dense, text-only Gemma 3 decoder (`Gemma3ForCausalLM`, `gemma3_text`) [T1]. Google: "270 million parameters: 170 million embedding parameters due to a large vocabulary size and 100 million for our transformer blocks" [S2].
- Config (exact, from the Unsloth mirror [T1]): 18 layers, hidden 640, intermediate 2048, 4 attention heads, `num_key_value_heads` 1, `head_dim` 256, `query_pre_attn_scalar` 256, `vocab_size` 262144,
  `max_position_embeddings` 32768, `sliding_window` 512, `_sliding_window_pattern` 6 -> `layer_types` = 15 `sliding_attention` + 3 `full_attention` (global at 1-based layers 6, 12, 18; final layer global), `rope_theta` 1,000,000 (global),
  `rope_local_base_freq` 10,000, `rope_scaling` null, attn/final logit softcapping null, `hidden_activation gelu_pytorch_tanh`, bf16. Google's blog says "256k" vocabulary [S2] (config: 262,144).
  Whether Google's own config differs from the mirror: NOT FOUND (gated).
- Context: "Total input context of ... 32K tokens for the 1B and 270M sizes" and output "32K tokens ... per request, subtracting the request input tokens" [S1]. No extension method (NOT FOUND).
- DERIVED f16 KV: 1 KV head x 256 dim x K+V x 2 B = 1 KB/token/layer; 3 global layers -> ~3 KB/token (about 0.1 GB at 32K) + sliding layers 15 KB x 512 window = 8 MB. KV is negligible: no reason to quantize it.
- Training: 6 trillion tokens, knowledge cutoff August 2024; data in "over 140 languages" [S1]. Per-language or Italian evaluation for 270M: NOT FOUND (the card gives none; Italian not named).
- Quantization: Google says QAT checkpoints enable INT4 "with minimal performance loss"; INT4 on Pixel 9 Pro used 0.75% battery for 25 conversations [S2]. An official QAT GGUF for 270M: NOT FOUND (only the `-unquantized` QAT repo seen).

## 3. Official usage
- Template (Gemma 1-3 format) [S3]: control tokens `<start_of_turn>` / `<end_of_turn>`, roles `user` and `model`; generation prompt `<start_of_turn>model`. "There is no system role. Put system-level instructions in the first user prompt."
  Unsloth-fixed template [T1, exact]: `<bos>` then, if a system message exists, its text + two newlines is prepended INSIDE the first user turn; roles must strictly alternate user/assistant (it raises
  "Conversation roles must alternate"); each turn `<start_of_turn>{role}\n{content|trim}<end_of_turn>\n`. Google's original template text: NOT FOUND (gated).
  BOS: "llama.cpp an other inference engines auto add a <bos> - DO NOT add TWO <bos> tokens!" [T3].
- Thinking/reasoning: none (Gemma 3 has no thinking mode; Gemma 4 table: Gemma 1-3 "Thinking mode: Not available") [S3]. Tool calling: "Not available" for Gemma 1-3 [S3] (no tool tokens; structured output only by prompt or llama.cpp grammar).
- SAMPLING: the Google card text has NO sampling section (NOT FOUND; I grepped the verbatim README copy). Google's generation_config.json (mirror copy) [T1]: `do_sample true`, `top_k 64`, `top_p 0.95`, `cache_implementation hybrid`, no temperature field.
  THIRD-PARTY statements: Unsloth GGUF card, verbatim: "Please use the correct settings: `temperature = 1.0, top_k = 64, top_p = 0.95, min_p = 0.0`" [T2]; Unsloth guide: "Temperature of 1.0, Top_K of 64, Top_P of 0.95, Min_P of 0.00 (optional, but 0.01 works well,
  llama.cpp default is 0.1), Repetition Penalty of 1.0" and calls them "official, from the Gemma team" [T3] - that attribution is NOT verifiable from a Google page.
  Note: current llama.cpp master defaults are temp 0.8, top_k 40, top_p 0.95, min_p 0.05 [T4]; set `--temp 1.0 --top-k 64 --top-p 0.95 --min-p 0` to match. Lower temperature for a deterministic extraction/classification task is my judgement; Google gives no per-task guidance.
- Output length: bounded by 32K minus input [S1]. Multi-turn: only the alternation rule above; "isn't designed for complex conversation" [S2].
- Long context: 32K native; no data on quality vs length (NOT FOUND).
- Structured output: Google lists "unstructured-to-structured text processing" among best-fit tasks [S2]; no format guidance (NOT FOUND).
- Serving: Google lists Vertex AI, llama.cpp, Gemma.cpp, LiteRT, Keras, MLX; Hugging Face, Ollama, Kaggle, LM Studio, Docker for download [S2]. Official llama.cpp flags: NOT FOUND.
- Fine-tuning: Google: "foundation for specialized tasks, where its value comes from fine-tuning"; "find a working configuration in hours rather than days"; tools Hugging Face, Unsloth, JAX [S2].
  Previous version of Google's full-FT guide (search snippet only): `google/gemma-3-270m-it`, TRL SFTTrainer, lr 5e-5, 5 epochs, per-device batch 4, max length 512, packing off, "as few as 10 to 20 examples" for a style change [S5]; the live page now shows a Gemma 4 E2B recipe.
  THIRD-PARTY [T3]: on float16-only GPUs (T4, RTX 20, V100) Gemma 3 activations/gradients overflow to infinity; use bf16 hardware (the RTX 5060 Ti qualifies). Train with the SAME template at inference (system folded into the first user turn).

## 4. Officially claimed strengths/weaknesses [S1][S2]
- IT scores (0-shot unless noted): IFEval 51.2, HellaSwag 37.7, PIQA 66.2, ARC-c 28.2, WinoGrande 52.3, BIG-Bench Hard few-shot 26.7. PT: HellaSwag 40.9, BoolQ 61.4, PIQA 67.7, TriviaQA 5-shot 15.4, ARC-e 57.7 [S1].
  Google: "setting a new level of performance for its size" on IFEval (blog gives no number) [S2]. Gemma 4 E2B for comparison: IFEval 94.6 (thinking) [Gemma 4 notes] - the 270M is not in the same class.
- Best fit per Google: "high-volume, well-defined tasks" - sentiment analysis, entity extraction, query routing, unstructured-to-structured text, creative writing, compliance checks; low cost/latency; on-device; "a fleet of small, task-specific models" [S2].
  Weakness: not for complex conversation or knowledge (TriviaQA 15.4); no Italian or legal evaluation. Role reading (mine): only a narrow auxiliary tool (classifier/router/extractor) after fine-tuning on our own Italian data; never writer or reviewer.
- HF discussion #4 is titled "Trouble Reproducing gemma-3-270m-it IFEval Score" (title only read) [S1].

## 5. Running it on llama.cpp (THIRD-PARTY unless stated)
- Support: the `gemma3` graph is in mainline (current master has `src/models/gemma3.cpp`, converter `conversion/gemma.py`) [T4 #33470]; that issue (open 2026-12-01) says llama.cpp hard-codes "every 6th layer is global" and does not read `layer_types`,
  harmless here because "The released base models use the default patterns" and the 270M pattern is 6 [T1][T4]. Exact PR/build: NOT FOUND.
- SWA: window 512, default `--swa-full false`; library callers can hit a wrong `seq_rm` after a cut into overwritten SWA rows (#31457); llama-server guards it by re-processing the prompt [T4]. Irrelevant for short single-shot aux tasks.
- Quant: 270M at Q8_0 = 292 MB, F16 543 MB, Q4_K_M 253 MB [T2]; the embedding table is 170M of 270M params, so low-bit quantization hits the embeddings; no KLD data exists for 270M (NOT FOUND). Keep Q8_0 (or F16: 543 MB is nothing on a 16 GB card).
- Settings from Unsloth guide (27B example): `--ctx-size 16384 --n-gpu-layers 99 --seed 3407 --prio 2 --temp 1.0 --repeat-penalty 1.0 --min-p 0.01 --top-k 64 --top-p 0.95` [T3]; `-fa` default auto [T4]. Chat template: use `--jinja` with the GGUF-embedded template (Unsloth-fixed) [T4 jinja default enabled].
- Reasoning flags (`--reasoning`, `--reasoning-budget`): DERIVED from the llama.cpp logic (`enable_thinking = enable_reasoning != 0 && template_supports_thinking`) and the template text (no thinking variable) that they have no effect on this model; not tested.

## 6. Open questions
- Google-authored sampling recommendation and original chat template for the 270M (gated repo; need an authenticated read or the Gemma 3 docs page).
- Italian quality (any), and whether a Google QAT Q4_0 GGUF exists for 270M.
- Which exact GGUF publisher (`Q8_0` file) was used and whether its template is Unsloth-modified (different from Google's: NOT FOUND how).
- Next places: https://huggingface.co/google/gemma-3-270m-it (accept license), https://arxiv.org/abs/2503.19786 (Gemma 3 report, not fetched), https://gemma.ai docs for Gemma 3.

## Sources
- [S1] https://huggingface.co/google/gemma-3-270m-it — Google model card (page read via fetch; README text also read raw in the Unsloth mirror copy); gated
- [S2] https://developers.googleblog.com/en/introducing-gemma-3-270m/ — Google Developers Blog, 2025-08-14 (via summarizer)
- [S3] https://gemma.ai/get-started/prompt-formatting/ (301 from ai.google.dev/gemma/docs/core/prompt-formatting-gemma4) — Google docs; Gemma 1-3 format and Gemma 4 comparison table
- [S4] https://huggingface.co/google/gemma-3-270m-it-qat-q4_0-unquantized — Google QAT repo card (gated; via fetch)
- [S5] https://ai.google.dev/gemma/docs/core/huggingface_text_full_finetune — search-result snippet of the earlier Gemma 3 270M recipe (page now redirects to https://gemma.ai/tuning/full-finetune/, a Gemma 4 E2B recipe)
- [T1] https://huggingface.co/unsloth/gemma-3-270m-it — Unsloth mirror: config.json, generation_config.json, chat_template.jinja, README (all read raw)
- [T2] https://huggingface.co/unsloth/gemma-3-270m-it-GGUF — Unsloth GGUF card (sizes, settings quote)
- [T3] https://unsloth.ai/docs/models/tutorials/gemma-3-how-to-run-and-fine-tune — Unsloth Gemma 3 guide
- [T4] https://raw.githubusercontent.com/ggml-org/llama.cpp/master/tools/server/README.md and master source (common/common.h, tools/server/server-context.cpp); issues https://github.com/ggml-org/llama.cpp/issues/33470 and /31457 — fetched 2026-12-02
