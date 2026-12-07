# Gemma 4 E2B instruct — research notes

Retrieved: 2026-12-02. Every fact carries [S#] (Google/developer) or [T#] (THIRD-PARTY); `NOT FOUND` = no source states it; `DERIVED` = my
arithmetic/reading of an official file. S#/T# numbers are the same as in gemma-4-12b-it.md, where the full source list and the
shared family facts (control tokens, sampling, multi-turn, llama.cpp flags, tuning table) live; this file repeats only what matters
for E2B and the E2B-specific differences. HF README/config/generation_config/template of google/gemma-4-E2B-it were read raw.

## 1. Identity
- Real official release: `google/gemma-4-E2B-it` (base `google/gemma-4-E2B`), Google DeepMind, Apache 2.0, launched 2026-04-02 with the first
  Gemma 4 wave [S6][S9]. "E" = effective parameters [S6]. Model class `Gemma4ForConditionalGeneration`, transformers 5.5.0.dev0 [S6].
- GGUF used here: `gemma-4-E2B-it-Q4_K_M` = Unsloth `unsloth/gemma-4-E2B-it-GGUF` Q4_K_M 3.11 GB (Q8_0 5.05, UD-Q4_K_XL 3.18, BF16 9.31) THIRD-PARTY [T5].
  Google GGUF routes: `ggml-org/gemma-4-E2B-it-GGUF` [S17]; QAT Q4_0 `google/gemma-4-E2B-it-qat-q4_0-gguf` (2.9 GB static) and a "mobile" QAT (1.1 GB; 0.84 GB text-only) [S15][S18].
  Official MTP drafter: `google/gemma-4-E2B-it-assistant` [S16].

## 2. Architecture (as built)
- Type: dense, with Per-Layer Embeddings (PLE) and cross-layer KV sharing; multimodal (text, image, audio) [S6].
- Params: 2.3B "effective", 5.1B with embeddings; vision encoder ~150M, audio encoder ~300M [S6]; tech report: extra embedder 400M + 2,340M [S8]. 35 layers [S6].
- Config (exact [S6]): hidden 1536, intermediate 6144, `use_double_wide_mlp: true`, 8 attention heads, `num_key_value_heads` 1, `head_dim` 256,
  `global_head_dim` 512, `num_global_key_value_heads` null, `attention_k_eq_v: false` (global layers do NOT tie K=V here, "except in E2B and E4B" [S8]),
  `hidden_size_per_layer_input` 256 (PLE width), `vocab_size_per_layer_input` 262144, `max_position_embeddings` 131072, tied embeddings, softcap 30.0.
- Attention pattern: 28 `sliding_attention` + 7 `full_attention`, global at 1-based layers 5,10,15,20,25,30,35 (4:1; final layer global); `sliding_window` 512 [S6][S8].
  RoPE: global theta 1M proportional, partial_rotary 0.25; sliding theta 10k [S6].
- KV SHARING: `num_kv_shared_layers: 20` of 35 [S6]; "we share the KV cache with ratios of 20/35 and 18/42 for the E2B and E4B model" [S8]. HF: the last N layers "don't compute
  their own key and value projections" and "reuse the K and V tensors from the last non-shared layer of the same attention type" THIRD-PARTY (Hugging Face blog) [T13].
  So only layers 1-15 own a cache: 12 sliding + 3 global (DERIVED). Google Table 3: KV at 32k ctx int8 = +0.05 GB; weights 4.6 GB bf16 -> 0.8 GB mobile [S8].
  DERIVED f16 KV (no K=V, own-KV layers only): about 0.2 GB @32K, 0.8 GB @128K - KV is not a constraint for E2B. Whether llama.cpp allocates only the 15 own-KV layers: NOT FOUND.
- No MoE. Drafter: 76M MTP assistant [S8]. Vocab 262,144; native context 128K [S6]. Context-extension method: NOT FOUND.
- Languages: "35+ out of the box, pre-trained on 140+" (Italian not named) [S6]. Italian audio: FLEURS Italian WER 0.041, CoVoST it->en BLEU 40.8 [S8].
- Official quantization: Q4_0 QAT GGUF, w4a16 compressed-tensors, mobile formats (custom `wNa8o8`, 2-bit decoding layers) "tuned for on-device RAM limits rather than raw quality" [S15].

## 3. Official usage
- Template [S6, exact]: same Google template as 12B/26B EXCEPT that with thinking disabled it does NOT append the empty `<|channel>thought\n<channel|>` block (the
  generation prompt is just `<|turn>model\n`). Matches the card: "For all models except for the E2B and E4B variants, if thinking is disabled, the model will still generate the tags but
  with an empty thought block" [S1][S6][S13]. Native `system` role; system turn carries `<|think|>` + instructions + tool declarations [S12].
- THINKING verbatim [S6]: "Thinking is enabled by including the `<|think|>` token at the start of the system prompt. To disable thinking, remove the token." Template/API: `enable_thinking=True|False`
  (default false) [S4][S13]. Thinking budget/levels: NOT FOUND; "LOW" system instruction is a PoC (~20% fewer thinking tokens) [S12].
- SAMPLING verbatim [S6]: "Use the following standardized sampling configuration across all use cases:" `temperature=1.0`, `top_p=0.95`, `top_k=64` (identical generation_config.json [S6]).
  min_p / penalties: NOT FOUND.
- Multi-turn verbatim [S6]: "Thoughts from previous model turns must not be added before the next user turn begins, with the exception of tool call turns where thinking content should be preserved." [S12]
- Long context 128K native [S6]; RULER 32k 83.0, RULER 128k 70.4, LOFT 128k 50.5, GraphWalks 4.1, MRCR 8-needle 128k 19.1 [S8] (clear degradation; do not feed it long contexts for exactness).
- Tool calling: same `<|tool_call>call:...{...}<tool_call|>` format with `<|"|>` string delimiters as the rest of the family [S12][S14]; E2B Tau2 24.5 [S6] (weak agent).
- Serving: Google llama.cpp page = `-hf ggml-org/gemma-4-E2B-it-GGUF`, QAT `google/gemma-4-E2B-it-qat-q4_0-gguf`; no cache/SWA flags [S17].
- Speculative decoding: official assistant `-it-assistant`; "the efficient embedder is noted for E2B and E4B only" (top-k over token clusters, 4096 instead of 262k projection) [S16][S8].
- Fine-tuning [S19][S22]: keep PER-LAYER EMBEDDINGS FROZEN: "Do not unfreeze or save the per-layer embedding table during supervised fine-tuning"; use bf16 ("the audio encoder can overflow float16");
  avoid `adamw_bnb_8bit`/`paged_adamw_8bit` on E2B/E4B (32-bit embedding state -> OOM; the official full-FT recipe uses `adamw_torch_8bit`, lr 5e-5, 5 epochs, bs 2, max_length 512, ~28-32 GB peak);
  "Do not stop your run or raise the learning rate when you see a high starting loss on E2B or E4B". LoRA/QLoRA recipe is written on E2B: nf4 + double quant + bf16 compute, r=16 alpha=32 on q,k,v,o,gate,up,down,
  lr 2e-4, merge by reloading base in 16-bit [S20]; <10 GB peak at seq 2048, batch 2 [S20]. Non-thinking data: add the empty channel to training prompts only for 12B/26B/31B (E2B does not emit it) [S12].
  THIRD-PARTY: E2B/E4B share KV, and with `use_cache=False` (QLoRA, gradient checkpointing) upstream Transformers produced garbage until Unsloth's fix [T3]; Unsloth advises QLoRA on E4B over LoRA on E2B [T3].

## 4. Officially claimed strengths/weaknesses (thinking mode unless noted) [S6][S8]
- IFEval 94.6, IFBench 38.0, MMLU Pro 60.0, MMMLU 67.4, GPQA Diamond 43.4, AIME 2026 37.5, LiveCodeBench v6 44.0, Tau2 24.5, BBEH 21.9 (vs 12B 97.2 / 74.0 / 77.2 / 83.4 / 78.8 / 77.5 / 72.0 / 69.0 / 53.0).
  Gemma 3 27B (no thinking) for reference: MMLU Pro 67.6, MMMLU 70.7, IFBench 32.0 [S1].
- Strength per Google: tiny footprint (Q4_0 2.9 GB), audio/ASR (FLEURS Italian WER 0.041), edge deployment [S6][S8]. Weakness: long-context and reasoning scores are the lowest of the family.
- Writing/Italian text benchmark: NOT FOUND. Role reading (mine): too weak on knowledge (MMMLU 67.4) and instruction-following depth (IFBench 38) to be the accuracy-critical WRITER or any REVIEWER;
  suitable as a fast classifier/router/extractor or short-form drafter whose output a stronger model checks.

## 5. Running it on llama.cpp (THIRD-PARTY unless stated)
- Support: in mainline since 2026-04-02 [T8]. Flags/defaults shared with the 12B note (thinking is ON by default under `--reasoning auto` in master; Google's template default is off;
  llama.cpp sampling defaults temp 0.8/top_k 40/min_p 0.05 differ from Google's) [T7].
- Thinking-off behaviour: E2B template adds no empty channel, so the E2B 'off' prompt differs from 12B/26B 'off' [S6]; llama.cpp's gemma4 parser tolerates both [T7].
- Quant: Unsloth: "8-bit for the small models (E2B, E4B)", recommends Q8_0 [T1]; QAT page: Unsloth UD-Q4_K_XL of the QAT checkpoint 2.62 GB, top-1 vs BF16 98.16% vs naive Q4_0 89.29%, mean KLD 0.00173 vs 0.05109 [T2];
  a generic non-QAT Q4_K_M (ours) has no KLD figure (NOT FOUND). The PLE table is large but only looked up: users pin it to CPU with `-ot "per_layer_token_embd\.weight=CPU"` (seen in a user's command, issue #32900) [T9].
- SWA/prefix cache: issue #21468 (closed 2026-04-24): on E2B `--cache-reuse` was "not supported" even with `--swa-full`; a commenter blamed the 20 shared-KV layers, the later fix report (PR #21513, b8709) worked for one user
  and not for another; with `-hf` the auto-loaded mmproj also disables cache reuse ("cache_reuse is not supported by multimodal") - use `--no-mmproj` for text-only [T9]. Expect full re-processing of the prompt on divergence.
- KV quant: Gemma KV q8_0/q4_0 sensitivity was measured only on 31B and 26B-A4B [T10]; E2B untested. KV is tiny (DERIVED) so keep f16.
- Crash report with E4B (same family, q8_0 KV + draft-mtp + grammar after thousands of requests: CUDA illegal memory access in SET_ROWS after SWA checkpoint invalidation), open [T9 #32900].
- MTP: `--spec-type draft-mtp --spec-draft-n-max 2`, MTP GGUF 97.8 MB Q8_0 [T4][T5].

## 6. Open questions
- Is the Unsloth Q4_K_M GGUF made from the July 2026 Google template? (E2B card says "Apr 11 Update: Re-download for Google's latest chat template and llama.cpp fixes" [T5].) NOT FOUND for our file.
- Does llama.cpp skip KV allocation for shared layers? Real Italian quality of E2B: no data.
- Cross-model speculative drafting (E2B drafting for 12B/26B, same 262k vocab): not documented by Google; untested.

## Sources
- [S1]-[S4], [S8]-[S9], [S12]-[S20] as listed in gemma-4-12b-it.md. Specific to this file:
- [S6] https://huggingface.co/google/gemma-4-E2B-it (README, config.json, generation_config.json, chat_template.jinja read raw)
- [S15] https://gemma.ai/get-started/qat/ ; [S16] https://gemma.ai/get-started/capabilities/mtp/ ; [S17] https://gemma.ai/deployment/llamacpp/ ; [S18] https://gemma.ai/models/gemma-4/
- [S22] https://gemma.ai/tuning/full-finetune/ — Google full fine-tune recipe on E2B (the page states a lr inconsistency 5e-5 vs 2e-5)
- [T1] https://unsloth.ai/docs/models/gemma-4 ; [T2] https://unsloth.ai/docs/models/gemma-4/qat ; [T3] https://unsloth.ai/docs/models/gemma-4/train ; [T4] https://unsloth.ai/docs/models/mtp
- [T5] https://huggingface.co/unsloth/gemma-4-E2B-it-GGUF ; [T7] llama.cpp master source (arg.cpp, server-context.cpp, parsers/gemma4.cpp) 2026-12-02
- [T8] https://github.com/ggml-org/llama.cpp/pull/21309 ; [T9] https://github.com/ggml-org/llama.cpp/issues/21468 and /32900 ; [T10] https://localbench.substack.com/p/kv-cache-quantization-benchmark
- [T13] https://huggingface.co/blog/gemma4 — shared-KV description
