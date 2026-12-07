# Gemma 4 26B-A4B instruct (MoE) — research notes

Retrieved: 2026-12-02. Every fact carries [S#] (Google/developer) or [T#] (THIRD-PARTY); `NOT FOUND` = no source states it; `DERIVED` = my
arithmetic/reading of an official file. S#/T# numbers are the same as in gemma-4-12b-it.md, where the full source list and the shared
family facts live (control tokens, sampling quote, multi-turn rule, llama.cpp flag semantics, tuning table). HF README, config.json,
generation_config.json and chat_template.jinja of google/gemma-4-26B-A4B-it were read raw.

## 1. Identity
- Real official release: `google/gemma-4-26B-A4B-it` (base `google/gemma-4-26B-A4B`), Google DeepMind, Apache 2.0, launched 2026-04-02 (Arena text #6 open model at launch; 26B-A4B Elo 1438) [S7][S9][S8].
  Class `Gemma4ForConditionalGeneration`, transformers 5.5.0.dev0 [S7]. Text + image input only (no audio) [S7].
- GGUF used here: `unsloth/gemma-4-26B-A4B-it-GGUF` (quant not stated in the task). Sizes: UD-Q4_K_M 16.9, UD-Q4_K_XL 17.0, MXFP4_MOE 16.6, UD-IQ4_XS 13.6, Q8_0 26.9, BF16 50.5 GB; MTP Q8_0 462 MB THIRD-PARTY [T5].
  Official routes: `ggml-org/gemma-4-26B-A4B-it-GGUF` [S17]; QAT `google/gemma-4-26B-A4B-it-qat-q4_0-gguf` (Q4_0 static 14.4 GB; NO w4a16-ct build for 26B-A4B) [S15][S18]; assistant `-qat-q4_0-unquantized-assistant` [S15].

## 2. Architecture (as built)
- Type: MoE ("4B activated/26B total" [T13]). Card: 25.2B total, 3.8B active, 30 layers, "Expert Count: 8 active / 128 total and 1 shared" [S7]. Google tuning docs: "Each layer has a shared expert plus 128 routed experts, and the router picks 8 per token" [S21].
  "All 26 billion parameters must be loaded into memory to maintain fast routing and inference speeds" [S18]. The tech report does not state experts/top-k/shared-expert details (NOT FOUND [S8]).
- Config (exact [S7]): `enable_moe_block: true`, `num_experts` 128, `top_k_experts` 8, `moe_intermediate_size` 704, `intermediate_size` 2112 (my reading: the always-on shared/dense MLP), hidden 2816.
  DERIVED: routed experts = 128 x 3 x 2816 x 704 x 30 layers = 22.8B of the 25.2B params (~0.76B per layer, about 0.43 GB per layer at ~4.5 bit) - this is what `--n-cpu-moe` moves.
- Attention: 16 heads, `num_key_value_heads` 8, `head_dim` 256 (sliding layers); global layers `num_global_key_value_heads` 2, `global_head_dim` 512, `attention_k_eq_v: true`; `sliding_window` 1024;
  30 layers = 25 sliding + 5 full (global at 1-based 6,12,18,24,30; 5:1; last layer global) [S7]. RoPE as the 12B (global theta 1M proportional/partial 0.25, sliding 10k) [S7].
  No PLE (`hidden_size_per_layer_input` 0), no KV sharing (`num_kv_shared_layers` 0) [S7]. Vision encoder ~550M, 27 layers [S7]. Vocab 262,144; context 256K (`max_position_embeddings` 262144) [S7].
- KV memory: Google Table 3 (32k ctx, int8 KV): +0.28 GB; weights 52.0 GB bf16 -> 16.2 GB Q4_0 [S8]. DERIVED f16, K and V stored separately: global layers 20,480 B/token -> 2.7 GB @128K, 5.4 GB @256K; sliding layers
  fixed 0.21 GB (Unsloth independently: "llama.cpp's default 256K context for 26B-A4B adds about 5 GB of KV cache" [T2]). Full-size SWA (`--swa-full`) would add 25 layers x 8,192 B x ctx (about 30 GB @128K f16).
- Draft model: official MTP assistant 430M, d_model 1024, 3 local + 1 global attention layer [S8]. Languages: 35+ out of the box / 140+ pre-trained, Italian not named [S7].
- Official quantization: Q4_0 QAT GGUF; "unquantized" QAT half-precision weights [S15].

## 3. Official usage
- Template [S4/S7]: byte-identical to the 12B template (both end with the automatic `<|channel>thought\n<channel|>` when `enable_thinking` is false). Native system role; `<|think|>` in the system turn [S1][S12].
- THINKING verbatim [S7]: "Thinking is enabled by including the `<|think|>` token at the start of the system prompt. To disable thinking, remove the token." Off-state: "the model will still generate the tags but with an
  empty thought block: `<|channel>thought\n<channel|>`". Google adds a model-specific warning: "Larger models (gemma-4-26B-A4B-it, gemma-4-31B-it) may produce a thought channel even when thinking is off. Adding an empty
  thinking token to the prompt can stabilize this." [S12] (the template's generation prompt does that; a client that bypasses the template or pre-fills must add it). Budget/levels: NOT FOUND.
- SAMPLING verbatim [S7]: "Use the following standardized sampling configuration across all use cases:" `temperature=1.0`, `top_p=0.95`, `top_k=64` (generation_config.json identical [S7]). min_p/penalties: NOT FOUND.
- Multi-turn verbatim [S7]: "Thoughts from previous model turns must not be added before the next user turn begins, with the exception of tool call turns where thinking content should be preserved."
- Long context 256K native; no extension method documented [S7][S8]. RULER 32k 97.3, 128k 89.8; LOFT 128k 66.3; GraphWalks 72.6 (no thinking); MRCR 8-needle 128k 44.1 (31B: 66.4) [S8].
- Tool calling: Google-native `<|tool_call>call:name{...}<tool_call|>` format, same as the family [S12][S14]; Tau2 68.2 [S7].
- Serving: Google's llama.cpp page = `llama server -hf ggml-org/gemma-4-26B-A4B-it-GGUF`, QAT `google/gemma-4-26B-A4B-it-qat-q4_0-gguf`; no MoE-offload, cache-type or SWA flags [S17]. Static memory: BF16 57.7 / SFP8 28.8 / Q4_0 14.4 GB [S18].
- MTP: "The speculative decoding gains are smaller for Mixture of Experts models like Gemma 4 26B A4B, because verifying drafted tokens can load extra expert weights... At batch size 1 ... may not yield speedups on hardware
  without good parallelism"; Google blog: batch 4-8 on Apple Silicon up to ~2.2x [S16].
- Fine-tuning [S19][S21]: "Do not apply LoRA to the router during supervised fine-tuning. Prefer 16-bit LoRA when memory allows, because 4-bit quantization can shift top-8 routing." Recipe: r=16, alpha=32, dropout 0, lr 2e-4 cosine, wd 0.01,
  `target_modules` q,k,v,o,gate,up,down + `target_parameters=["experts.gate_up_proj","experts.down_proj"]` (experts are fused 3D tensors), `exclude_modules=r"(model\.(vision_tower|audio_tower)\..*|.*router.*)"`;
  1.88% trainable; bf16 needs ~56 GB VRAM, "Standard bitsandbytes 4-bit quantization skips fused 3D expert tensors", ~21 GB only through Unsloth's 4-bit loader [S21].
  THIRD-PARTY: "MoE QLoRA not recommended"; LoRA >40 GB; use thinking template for 26B/31B [T3]. => a bnb-nf4 route (what we use for the 12B) is NOT the Google-recommended path for this model.
  Merge into a 16-bit base, not into nf4 [S20]. Non-thinking SFT data: add the empty `<|channel>thought\n<channel|>` to training prompts [S12].

## 4. Officially claimed strengths/weaknesses (thinking mode unless noted) [S7][S8]
- 26B-A4B vs 12B vs 31B: MMLU Pro 82.6 / 77.2 / 85.2; GPQA Diamond 82.3 / 78.8 / 84.3; AIME 2026 88.3 / 77.5 / 89.2; LiveCodeBench v6 77.1 / 72.0 / 80.0; Tau2 68.2 / 69.0 / 76.9; BBEH 64.8 / 53.0 / 74.4;
  HLE no tools 8.7 / 5.2 / 19.5, with search 17.2 / - / 26.5; MMMLU 86.3 / 83.4 / 88.4; IFEval 98.5 / 97.2 / 98.9; IFBench 72.0 / 74.0 / 76.0; MRCR 128k 44.1 / 43.4 / 66.4.
- Google: "runs almost as fast as a 4B-parameter model", "excellent choice for fast inference compared to the dense 31B" [S7]. Weaker than 31B on long-context recall and agentic (Tau2).
- Writing/Italian text benchmark: NOT FOUND. Role reading (mine): best candidate for REVIEWER (strongest reasoning/knowledge numbers that fit a 16 GB card with expert offload; run with thinking ON);
  as WRITER it is only marginally ahead of the 12B on instruction following and slower to run here.

## 5. Running it on llama.cpp (THIRD-PARTY unless stated)
- Support: day-0, PR #21309 merged 2026-04-02 ("vision + moe, no audio") [T8]; MTP #23398 [T8]. Unsloth: "Apr 11 Update: Re-download for Google's latest chat template and llama.cpp fixes" [T5].
- MoE offload flags (llama-server master): `-ncmoe, --n-cpu-moe N` "keep the MoE weights of the first N layers in the CPU"; `-cmoe, --cpu-moe` all experts on CPU; `--fit on` (default) auto-adjusts unset args to fit device memory
  (`-fitt` margin, `-fitc` min ctx); Unsloth: `--fit` "currently ignores CPU-repacked weights" [T6][T2]. Our box (16 GB VRAM, 121 GB RAM, 24 cores): 16.9 GB UD-Q4_K_M cannot sit wholly on the GPU; with ~0.43 GB of experts per layer
  (DERIVED) a few layers (order of 5-8 at ctx 64K, to be tuned) go to CPU with `-ngl 99 --n-cpu-moe N`. No measured t/s for this exact setup was found. Reference points: RTX 5060 Ti 16 GB fully on GPU with UD-IQ3_XXS (11.2 GB), q4_0 KV, `-c 262144 -fa 1 -ngl 99 --kv-unified`:
  96-99 t/s short/sustained, 49 t/s at 108K generated, 13.2 GB peak [T11]; UD-IQ4_XS 62 t/s @65K [T11]; snippet-only (not opened): RTX 5070 Ti QAT 110 t/s, GTX 1080 8 GiB `--n-cpu-moe 20` 19.8 t/s [T14].
- SWA/`--swa-full`: that 5060 Ti author: the flag "caused OOM. Removing it reduced the total KV cache from roughly 16 GB to roughly 2 GB"; 65K -> 256K adds only ~1.3 GB (q4_0 KV) [T11]; llama.cpp help: default false [T6]. `--swa-full` + quantized KV bug fixed (#23978 -> #23907) [T9].
  Prefix-cache caveat: with default `swa_full=false` llama-server re-processes the prompt when the cut lands inside overwritten SWA rows, mitigated by `--ctx-checkpoints` (default 32) [T9 #31457][T6]. Issue #21690 (closed; title seen in a search snippet only): "Checkpoints and MMProj on Gemma 4 consume abnormal amounts of RAM, leading to llama-server going OOM" [T14] - use `--no-mmproj` for text-only work.
- KV quantization (decisive): this is "the most quantization-sensitive model tested so far, both for weights and for KV cache". KL vs f16 KV (BF16 GGUF): q8_0 0.377 (31B: 0.108), q4_0 1.088 with top-1 68.0%; weight and cache penalties stack
  ("a Q4_K_M model with q8_0 cache") [T10]. => the old "q4_0 KV" setting is the worst case for this model; use f16 KV (DERIVED: 2.7 GB @128K) and cap `-c`. No q8_0-K / f16-V split test exists (a commenter asked) [T10].
- Quant: Google: prefer QAT Q4_0 over a generic Q4 of equal size [S15]. Unsloth QAT page, 26B-A4B top-1 vs BF16: Unsloth-QAT UD-Q4_K_XL 85.63% (KLD 0.098, 14.25 GB) vs naive Q4_0 70.20% (14.44 GB) [T2] - 4-bit costs this model noticeably;
  Unsloth's non-QAT UD-Q4_K_XL number: NOT FOUND. Higher 5-6-bit MoE quants fit in 121 GB RAM at the price of offloading more layers.
- Thinking default/flags: as the 12B note - `--reasoning auto` turns thinking ON in current master; prefer `--reasoning on|off` over `--chat-template-kwargs` (deprecated) [T7]. peg-gemma4 parser handles the extra empty channel Gemma 4 sometimes emits [T7].
- Known looping: HF discussion #38 - after template/CUDA fixes the 12B had 0 failures in 576 generations "but the 26B A4B model ... still shows runaway 'Actually, I'll...' loops in the thinking channel" (one user's report) [T12];
  Google forum thread "Gemma4: How to prevent looping output in thinking?" exists (contents not read; title seen in search) [T14]; QAT 26B repetition under llama.cpp agents reported on Unsloth discussions (title only).
- Template: same GGUF-metadata caveat as the 12B (Google updated 2026-07-09 and ~07-21) [T12]; our file's template version NOT FOUND.

## 6. Open questions
- Exact t/s of 26B-A4B Q4 with `--n-cpu-moe` on a 5060 Ti + 24 cores; best N; whether f16 KV at 128K fits next to ~10 GB of GPU-resident weights.
- Which Unsloth quant the file is, and whether QAT Q4_0 (14.4 GB, nearly fits 16 GB) beats UD-Q4_K_M for review quality - no Italian/legal evals exist.
- Thinking-loop mitigation: none official; try `--reasoning-budget`, lower context, `repeat_penalty` 1.0 kept (not tested).
- Google gives no guidance on KV dtype, SWA flags or expert offload for llama.cpp.

## Sources
- [S1]-[S4], [S8]-[S9], [S12]-[S21] as listed in gemma-4-12b-it.md. Specific to this file:
- [S7] https://huggingface.co/google/gemma-4-26B-A4B-it (README, config.json, generation_config.json, chat_template.jinja read raw)
- [S15] https://gemma.ai/get-started/qat/ ; [S16] https://gemma.ai/get-started/capabilities/mtp/ + https://blog.google/innovation-and-ai/technology/developers-tools/multi-token-prediction-gemma-4/ ; [S17] https://gemma.ai/deployment/llamacpp/ ; [S18] https://gemma.ai/models/gemma-4/
- [S21] https://gemma.ai/tuning/moe-finetune/ — Google MoE fine-tuning guide ; [S19] https://gemma.ai/tuning/best-practices/ ; [S20] https://gemma.ai/tuning/qlora/
- [T1] https://unsloth.ai/docs/models/gemma-4 ; [T2] https://unsloth.ai/docs/models/gemma-4/qat ; [T3] https://unsloth.ai/docs/models/gemma-4/train ; [T5] https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF
- [T6] llama.cpp server README master ; [T7] llama.cpp master source ; [T8] llama.cpp PR #21309, #23398 ; [T9] llama.cpp issues #23978, #31457, #21690
- [T10] https://localbench.substack.com/p/kv-cache-quantization-benchmark ; [T11] https://njannasch-dev-astro.pages.dev/blog/gemma-4-moe-dense-5060ti-context-window/ ; [T12] https://huggingface.co/google/gemma-4-12B-it/discussions/38
- [T13] https://huggingface.co/blog/gemma4 ; [T14] search-result snippets only (not opened): https://discuss.ai.google.dev/t/gemma4-how-to-prevent-looping-output-in-thinking/173205 ; https://dev.to/mdda/running-gemma-4-26b-on-an-old-gtx-1080-with-llamacpp-4fi5 ; https://qiita.com/rS_alonewolf/items/7859599ed282facb05d7
