# Gemma 4 12B (Unified) instruct — research notes (also holds the shared Gemma 4 family facts)

Retrieved: 2026-12-02. Every fact carries [S#] (Google/developer) or [T#] (THIRD-PARTY) pointing at the Sources list. A fact no
official source states is marked `NOT FOUND` (never inferred), or `THIRD-PARTY [T#]` when only a non-developer source states it.
`DERIVED` = my own arithmetic/reading of an official file, shown so it can be checked.
Reading note: the HF README, config.json, generation_config.json, tokenizer_config.json and chat_template.jinja of the Google repos
were downloaded and read raw (exact). gemma.ai docs, blogs, Unsloth pages and the arXiv HTML were read through a page summarizer:
numbers are as reported there, quotes may be shortened. The other three notes files reuse the same S#/T# numbers.

## 1. Identity
- The name is real, but it is NOT the original April lineup: Gemma 4 launched 2026-04-02 as E2B, E4B, 26B A4B, 31B [S9]; the
  "12B Unified" was added 2026-06-03 [S10]. Developer: Google DeepMind. License: Apache 2.0 [S1].
- Instruct repo: `google/gemma-4-12B-it` (capital B on the Hub); base repo: `google/gemma-4-12B` [S1 front matter]. Architecture class
  `Gemma4UnifiedForConditionalGeneration`, `model_type gemma4_unified`, transformers 5.10.0.dev0 [S2]. Tech report: arXiv 2607.02770,
  v1 2026-07-02, v2 2026-07-24 [S8]. Training-data cutoff January 2025 [S1][S8].
- GGUF used here: `unsloth/gemma-4-12b-it-GGUF` Q4_K_M = 7.12 GB (UD-Q4_K_XL 7.37, Q8_0 12.7, BF16 23.8) THIRD-PARTY [T5].
  Google-endorsed GGUFs: `ggml-org/gemma-4-12B-it-GGUF` [S17] and the QAT `google/gemma-4-12B-it-qat-q4_0-gguf` (Q4_0, 6.98 GB) [S15][S23].
- Official docs: ai.google.dev/gemma/docs/... now answers 301 to gemma.ai/... (Google DeepMind copyright footer) [S12-S22].

## 2. Architecture (as built)
- Type: DENSE, decoder-only, text+image+audio, "encoder-free": raw image patches and audio waveforms are projected into the LLM embedding
  space by lightweight linear layers, one decoder-only transformer, "allowing the entire model to be fine-tuned in one pass" [S1].
  Vision: 48x48x3 patches -> one 35M-param matmul + 2D coordinate embeddings; audio: 16 kHz, 40 ms chunks (640 floats) linear
  projection; says "same decoder structure as Gemma 4 31B Dense" [S8][S11]. 11.95B params, 48 layers [S1][S2].
- Attention (config.json, exact [S2]): hidden 3840, intermediate 15360, 16 attention heads, `num_key_value_heads` 8 (sliding layers),
  `head_dim` 256, GLOBAL layers `num_global_key_value_heads` 1 with `global_head_dim` 512, `attention_k_eq_v: true` (global layers reuse
  keys as values; Google: "global layers feature unified Keys and Values, and apply Proportional RoPE (p-RoPE)" [S1]).
- Pattern: 48 `layer_types` = 40 `sliding_attention` + 8 `full_attention`; global at 1-based layers 6,12,18,24,30,36,42,48 (5:1, final
  layer global) [S2]. `sliding_window` 1024 [S1][S2]. RoPE: global theta 1,000,000, `rope_type proportional`, `partial_rotary_factor` 0.25;
  sliding theta 10,000 default [S2]. QKNorm + pre/post RMSNorm [S8]. `final_logit_softcapping` 30.0, `tie_word_embeddings` true [S2].
- No per-layer embeddings (`hidden_size_per_layer_input: 0`), no KV sharing (`num_kv_shared_layers: 0`), no MoE (`enable_moe_block false`) [S2].
- Official KV memory (Table 3, 32k ctx, int8 KV): 12B weights 24.0 GB bf16 -> 7.65 GB Q4_0, KV +0.28 GB [S8].
  DERIVED from S2 (f16, K and V stored separately): global-layer KV = 16,384 B/token -> 2.15 GB @128K, 4.29 GB @256K; sliding layers
  capped by the window -> 0.34 GB regardless of context. Full-size SWA cache (`--swa-full`) would add 40 layers x 8,192 B/token x ctx
  (about 45 GB @128K, 90 GB @256K, f16) -> it cannot fit 16 GB VRAM.
- Draft model: official MTP assistant, 400M, 4-layer block (3 local + 1 global attention) cross-attending to the target's KV [S8][S16].
- Vocab 262,144 (SentencePiece) [S2][S8]; native context 256K (`max_position_embeddings` 262144) [S1][S2]. No YaRN/extension
  method is documented; the doc says nothing about enabling extra scaling (NOT FOUND [S8]: "Long-context extension procedure ... not stated").
- Languages: "Out-of-the-box support for 35+ languages, pre-trained on 140+ languages" [S1]. The 35 are NOT listed; Italian is not
  named as supported anywhere official (NOT FOUND). Italian appears only in audio tests: FLEURS Italian WER 12B 0.030, CoVoST it->en BLEU 43.3 [S8].
- Precision/quantization: BF16 weights [S2]; official QAT: Q4_0 GGUF, w4a16 compressed-tensors, and "unquantized" QAT-extracted
  half-precision weights, announced 2026-06-05 [S15].

## 3. Official usage — how Google says to run it
- Chat template [S4, exact]: Google "Canonical" template, header `Published: 2026-07-09`, "Fixed tool-calling loops, turn closures, and
  thinking content-ordering". Roles `<|turn>system|user|model` ... `<turn|>`; Google doc: "Roles: system, user, model", system role
  is native ("introduces native support for the `system` role") [S1][S12]. System content (incl. tool declarations) lives in ONE system
  turn ("Put thinking and other system instructions, such as tool definitions, in a single system turn") [S12]. `enable_thinking`
  and `preserve_thinking` both default to false in the template [S4].
- THINKING — verbatim [S1]: "Thinking is enabled by including the `<|think|>` token at the start of the system prompt. To disable
  thinking, remove the token." Output: `<|channel>thought\n[Internal reasoning]<channel|>` then the answer. "For all models except for
  the E2B and E4B variants, if thinking is disabled, the model will still generate the tags but with an empty thought block:
  `<|channel>thought\n<channel|>[Final answer]`". Template toggle: `enable_thinking=True/False` in `apply_chat_template`; with it
  false the template itself appends the empty block `<|channel>thought\n<channel|>` after `<|turn>model\n` for 12B and 26B [S4][S13].
  Parse with `skip_special_tokens=False` ("mandatory") then `processor.parse_response` [S13]. Reasoning-effort levels / thinking
  budget: NOT FOUND (only a PoC: a system instruction asking for "LOW" thinking "reportedly cut thinking tokens by about 20%", "not a trained feature" [S12]).
  Recommendation per task type: only "internal reasoning improves function-calling accuracy and parameter choice" [S14]. All Gemma 4
  benchmark numbers in the tech report are THINKING mode ("All models are in thinking mode unless explicitly stated") [S8].
- SAMPLING — verbatim [S1]: "Use the following standardized sampling configuration across all use cases:" `temperature=1.0`,
  `top_p=0.95`, `top_k=64`. Same in generation_config.json (`do_sample true`, temperature 1.0, top_k 64, top_p 0.95) [S3]. min_p and
  repetition/presence penalties: NOT FOUND (no recommendation). No separate thinking vs non-thinking sampling.
- Output length / thinking budget: NOT FOUND (examples use `max_new_tokens=1024` only) [S13].
- Multi-turn — verbatim [S1]: "No Thinking Content in History: In multi-turn conversations, the historical model output should only
  include the final response. Thoughts from previous model turns must not be added before the next user turn begins, with the
  exception of tool call turns where thinking content should be preserved." To drop thinking mid-chat also remove `<|think|>` [S12].
  Template enforces it: reasoning is rendered only for messages after the last user message (or when `preserve_thinking` and tool
  calls) and `strip_thinking` is applied to assistant text [S4].
- Long context: native 256K, no flag needed. Card: "longer context generally leads to better outputs, up to a certain point" [S1].
  Measured (no thinking): RULER 32k 96.4, RULER 128k 91.2, LOFT 128k 66.4, GraphWalks <128k 71.0; MRCR v2 8-needle 128k 43.4 (thinking) [S8].
- Tool calling: `<|tool>declaration:name{...}<tool|>`, call `<|tool_call>call:name{arg:<|"|>x<|"|>}<tool_call|>`, result
  `<|tool_response>response:name{...}<tool_response|>`; strings use `<|"|>`; `<|tool_response>` is an extra stop sequence [S12][S14][S4].
  Do not strip thoughts between calls inside one turn [S12]. Parser names for vLLM/SGLang: NOT FOUND in Google pages fetched.
- Structured output: "structured JSON output" is claimed [S9]; no format guidance beyond that (NOT FOUND).
- Serving: Google's llama.cpp page only shows `llama cli|server -hf ggml-org/gemma-4-12B-it-GGUF` and QAT `google/gemma-4-12B-it-qat-q4_0-gguf`,
  `-c 32768` for multimodal; no cache-type, `--swa-full`, `--jinja` or reasoning flags [S17]. "Many libraries like Transformers and
  llama.cpp handle the complexities of the chat template for you" [S1]. KV-cache dtype guidance: NOT FOUND (only Table 3 assumes int8 KV [S8]).
  Static weight memory (Google): 12B BF16 26.7 / SFP8 13.4 / Q4_0 6.7 GB, KV extra [S18].
- Speculative decoding: MTP drafters for every size; "up to 3x" and "exact same quality as standard autoregressive generation" [S16].
  For QAT targets the assistant "must also be a QAT checkpoint with the same precision" (`-qat-q4_0-unquantized-assistant`) [S23][S15].
- Fine-tuning (we do LoRA from a bnb-nf4 copy) [S19][S20]: base `-it`; LoRA lr 1e-4..2e-4, effective batch 16-32, 1-3 epochs, 8-bit AdamW,
  weight decay 0.01, max grad norm 1.0, cosine, warmup 3-5%; hold out 5-10%; mix 5-15% general replay; mask prompt tokens (-100); stop
  on `<turn|>` (id 106) and `<eos>` (id 1); keep tied embeddings; keep default SDPA ("512 head dimension isn't supported by standalone
  FlashAttention-2"); to keep reasoning "at least 50% of SFT examples include reasoning traces" [S19] (Unsloth says >=75% THIRD-PARTY [T3]).
  For data WITHOUT thinking, add the empty channel to training prompts: `<|turn>model\n<|channel>thought\n<channel|>` [S12].
  12B: "LoRA on attention and MLP projections affects text, vision, and audio, because all three share decoder layers"; text-only: freeze
  towers with `exclude_modules=r"model\.(vision_tower|audio_tower)\..*"` [S19]. QLoRA recipe (E2B example, same API): nf4 +
  double-quant, bf16 compute, r=16 alpha=32 dropout 0 on q,k,v,o,gate,up,down; "Merging into 4-bit weights adds rounding error":
  reload base in 16-bit, then `merge_and_unload()` [S20]. Google gives NO 12B-specific QLoRA recipe ("limited to a link to a visual guide") [S20].
  Whether a fine-tune keeps QAT quality after Q4_0 conversion: NOT FOUND.

## 4. Officially claimed strengths/weaknesses (thinking mode unless noted) [S1][S8]
- 12B vs 26B-A4B vs E2B: IFEval 97.2 / 98.5 / 94.6; IFBench 74.0 / 72.0 / 38.0; Tau2 avg-3 69.0 / 68.2 / 24.5; MMLU Pro 77.2 / 82.6 / 60.0;
  MMMLU 83.4 / 86.3 / 67.4; GPQA Diamond 78.8 / 82.3 / 43.4; AIME 2026 77.5 / 88.3 / 37.5; LiveCodeBench v6 72.0 / 77.1 / 44.0;
  BigBench Extra Hard 53.0 / 64.8 / 21.9; HLE (no tools) 5.2 / 8.7 / -; MRCR 128k 43.4 / 44.1 / 19.1; Gemma 3 27B (no think): MMLU Pro 67.6, IFBench 32.0.
- Google positions it "nearing our 26B model" on benchmarks at "less than half the total memory footprint", runs on 16 GB VRAM [S10].
- Writing/creative benchmark: NOT FOUND (Arena text Elo only for 31B 1451 and 26B-A4B 1438 [S8]; none for 12B). Italian text benchmark: NOT FOUND.
- Limitations stated: factual accuracy, common sense, nuance; "Open-ended or highly complex tasks might be challenging" [S1].
- Role reading (mine, from the numbers): 12B is the better value as WRITER (dense, 7 GB, all on GPU, IFBench/Tau2/RULER-128k equal or above
  26B-A4B); 26B-A4B leads on knowledge/math (GPQA +3.5, MMLU Pro +5.4, AIME +10.8, BBEH +11.8) so it fits REVIEWER.

## 5. Running it on llama.cpp (THIRD-PARTY unless stated)
- Support: Gemma 4 landed in mainline 2026-04-02 (PR #21309 "support gemma 4 (vision + moe, no audio)") [T8]; 12B GGUFs published by
  ggml-org/Unsloth/Google [S17][T5]; Gemma 4 MTP merged 2026-06-07 (#23398) [T8]. Minimum build: NOT FOUND (Unsloth: "any recent stock build" [T5]).
- Thinking default (llama.cpp master source, read 2026-12-02): `--reasoning auto` (default) = thinking ON when the template supports it
  (`enable_thinking = params.enable_reasoning != 0 && template_supports_thinking`), although Google's template default is false [T7].
  `--chat-template-kwargs '{"enable_thinking":false}'` still works but is deprecated in favour of `--reasoning on|off` [T7][T6]. Unsloth:
  thinking off with `{"enable_thinking":false}`; "llama-cli might not work reliably ... use llama-server" [T1]; and with thinking on and a small
  `max_tokens` the answer lands in `reasoning_content` and `content` is empty [T5]. `--reasoning-budget N` + `--reasoning-budget-message` force
  the end tag (quality effect on Gemma 4 NOT FOUND) [T6][T7]. llama.cpp has a dedicated `peg-gemma4` parser (thought channel -> `reasoning_content`,
  schema-enforced tool calls; detected by `'<|tool_call>call:'` in the template) [T7].
- `--jinja`: default enabled in master [T6]; Unsloth card still says pass `--jinja` [T5]. Template drift: Google re-issued the template 2026-07-09 and
  again ~2026-07-21 (HF discussion #38: tool-call loops from reasoning re-injection) [S4][T12]; GGUFs carry the template at conversion time, so check
  the embedded `tokenizer.chat_template` (header date) or pass `--chat-template-file` with Google's file; rewrite in place with `gguf_new_metadata.py --chat-template-file` [T12].
  Whether OUR 12B Q4_K_M GGUF carries the July template: NOT FOUND (must be inspected). llama.cpp `preserve_reasoning` (default true) vs Google's
  `preserve_thinking` kwarg: mapping NOT FOUND.
- Sampling defaults in llama.cpp when the client sends nothing: temp 0.8, top_k 40, top_p 0.95, min_p 0.05, repeat 1.0 [T7 common.h]. To match Google set
  `--temp 1.0 --top-k 64 --top-p 0.95` (Unsloth commands do exactly this [T1]); `--min-p 0` is my inference, Google specifies no min_p.
- SWA cache: `--swa-full` default false = SWA layers keep about window + n_ubatch cells; true = full-size cache [T6][T9 #31457]. The full cache lets
  prefix reuse work but costs memory (see S2 DERIVED above; the 26B blog report: it "caused OOM" [T11]). With the default, llama-server re-processes the prompt when a
  cut lands inside overwritten SWA rows ("forcing full prompt re-processing") and relies on context checkpoints (`--ctx-checkpoints`, default 32) [T9 #31457][T6].
  `--swa-full` + quantized KV: memory grew to the f16 size; closed "Solved by #23907" 2026-06-03 [T9 #23978].
- KV-cache quantization: Gemma 4 is more quantization-sensitive than Qwen: KL vs f16-KV (BF16 GGUF) q8_0: 31B 0.108, 26B-A4B 0.377; q4_0 26B-A4B 1.088
  (top-1 68.0%); the 12B was NOT tested; "q8_0 practically lossless does not hold for Gemma" [T10]. Since only 8 global layers grow with context, f16 KV
  costs 4.3 GB at 256K (DERIVED), so f16 KV is affordable on 16 GB; q4_0 KV is the setting to avoid.
- Quant choice: Google: "prefer a QAT build over a generic Q4 of the same size" [S15]. Unsloth: UD-Q4_K_XL for 12B; QAT 12B GGUF 6.72 GB; top-1 vs BF16: Unsloth-QAT 88.76% vs naive Q4_0 74.08%
  (12B is the weakest of the family under 4-bit) [T2]. Our Q4_K_M is a generic non-QAT 4-bit.
- Fit: Q4_K_M 7.12 GB + f16 KV up to 4.6 GB at 256K + compute buffers fits 16 GB fully on GPU (DERIVED). MTP: `--spec-type draft-mtp --spec-draft-n-max 2` with the MTP GGUF, ~2 GB extra memory,
  1.4-2.2x [T4]; server bug "MTP models fail to load when running llama-server" (reranking env var conflict) [T9 #24443]; draft-mtp greedy output may diverge on quantized targets (#25618, open).
- Known: audio on 12B had issues (#24138, closed) [T9]; none relevant to text-only use were found.

## 6. Open questions
- Italian: no official list of the 35 languages; no Italian text benchmark; test on real legal Italian before trusting.
- Template version of our Unsloth GGUF; llama.cpp build in use (`--reasoning` default flipped thinking on in recent builds).
- Effect of `--reasoning-budget` truncation, of LoRA + Q4_K_M re-quantization versus QAT, and of KV q8_0 on the 12B: no data found.
- Google gives no thinking-budget guidance and no per-task sampling; one config for all.
- Look next: github.com/google-gemma cookbook, HF discussions of google/gemma-4-12B-it, llama.cpp issues label "gemma".

## Sources
- [S1] https://huggingface.co/google/gemma-4-12B-it — Google model card (README read raw)
- [S2] https://huggingface.co/google/gemma-4-12B-it/blob/main/config.json — Google (read raw)
- [S3] https://huggingface.co/google/gemma-4-12B-it/blob/main/generation_config.json — Google (read raw)
- [S4] https://huggingface.co/google/gemma-4-12B-it/blob/main/chat_template.jinja — Google (read raw); 26B-A4B template is byte-identical, E2B differs (see E2B notes)
- [S5] https://huggingface.co/google/gemma-4-12B-it/blob/main/tokenizer_config.json — Google (read raw)
- [S6] https://huggingface.co/google/gemma-4-E2B-it — Google E2B card/config/template (raw)
- [S7] https://huggingface.co/google/gemma-4-26B-A4B-it — Google 26B-A4B card/config/template (raw)
- [S8] https://arxiv.org/abs/2607.02770 (HTML v2 https://arxiv.org/html/2607.02770v2) — Gemma 4 Technical Report, 2026-07-02/07-24 (via summarizer)
- [S9] https://blog.google/innovation-and-ai/technology/developers-tools/gemma-4/ — launch blog, 2026-04-02
- [S10] https://blog.google/innovation-and-ai/technology/developers-tools/introducing-gemma-4-12B/ — 12B launch blog, 2026-06-03
- [S11] https://developers.googleblog.com/gemma-4-12b-the-developer-guide/ — 12B developer guide, 2026-06-03
- [S12] https://gemma.ai/get-started/prompt-formatting/ (301 from ai.google.dev/gemma/docs/core/prompt-formatting-gemma4) — Google docs
- [S13] https://gemma.ai/get-started/capabilities/thinking/ — Google docs
- [S14] https://gemma.ai/get-started/capabilities/function-calling/ — Google docs
- [S15] https://gemma.ai/get-started/qat/ and https://blog.google/innovation-and-ai/technology/developers-tools/quantization-aware-training-gemma-4/ — QAT docs/blog, 2026-06-05
- [S16] https://gemma.ai/get-started/capabilities/mtp/ and https://blog.google/innovation-and-ai/technology/developers-tools/multi-token-prediction-gemma-4/ — MTP, 2026-05-05
- [S17] https://gemma.ai/deployment/llamacpp/ — Google docs, llama.cpp
- [S18] https://gemma.ai/models/gemma-4/ — Google docs overview + memory table
- [S19] https://gemma.ai/tuning/best-practices/ — Google fine-tuning best practices
- [S20] https://gemma.ai/tuning/qlora/ — Google (Q)LoRA recipe (E2B example)
- [S23] https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf — Google QAT GGUF card
- [T1] https://unsloth.ai/docs/models/gemma-4 — Unsloth run guide
- [T2] https://unsloth.ai/docs/models/gemma-4/qat — Unsloth QAT page (KLD/top-1 tables)
- [T3] https://unsloth.ai/docs/models/gemma-4/train — Unsloth fine-tuning guide
- [T4] https://unsloth.ai/docs/models/mtp — Unsloth MTP guide
- [T5] https://huggingface.co/unsloth/gemma-4-12b-it-GGUF (also -26B-A4B-it-GGUF, -E2B-it-GGUF) — Unsloth GGUF cards
- [T6] https://raw.githubusercontent.com/ggml-org/llama.cpp/master/tools/server/README.md — llama-server flags, master 2026-12-02
- [T7] llama.cpp master source common/arg.cpp, common/common.h, tools/server/server-context.cpp, common/chat.cpp, common/parsers/gemma4.cpp (fetched 2026-12-02)
- [T8] https://github.com/ggml-org/llama.cpp/pull/21309 (merged 2026-04-02), /pull/23398 (MTP, merged 2026-06-07)
- [T9] llama.cpp issues https://github.com/ggml-org/llama.cpp/issues/23978, /21468, /31457, /24443, /25618, /24138
- [T10] https://localbench.substack.com/p/kv-cache-quantization-benchmark — KV quant KL benchmark, 2026-04-24
- [T11] https://njannasch-dev-astro.pages.dev/blog/gemma-4-moe-dense-5060ti-context-window/ — RTX 5060 Ti 16 GB blog
- [T12] https://huggingface.co/google/gemma-4-12B-it/discussions/38 — template re-injection loops, Google replies July 2026
- [T13] https://huggingface.co/blog/gemma4 — Hugging Face launch blog (shared KV, PLE)
