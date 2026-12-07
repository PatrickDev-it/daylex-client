# NVIDIA Nemotron 3.5 Bolt E4B (official name "NVIDIA-Nemotron-3.5-Bolt-E4B-4GB" / "-BF16") — research notes

Retrieved: 2026-12-02. Every fact carries [S#] pointing at the Sources list. A fact no official source states is marked
`NOT FOUND` (never inferred), or `THIRD-PARTY [S#]` when only a non-developer source states it. `DERIVED` = my arithmetic.
Method caveat: pages were read through a fetch tool that summarises with a small model; quoted strings are what it returned,
numbers should be re-checked on the live card. The NVIDIA technical report PDF exceeded the fetch size limit (10 MB) and
was NOT read [S3].

## 1. Identity
- What it is, in one line: a post-train by NVIDIA of Google's Gemma-4-E4B-it ("a small language model (SLM) further post-trained
  from Gemma-4-E4B-it by NVIDIA") [S1]; "Bolt E4B builds on Gemma 4 E4B with Nemotron post-training" [S2]. It is NOT a Nemotron-H /
  Mamba-hybrid model, NOT MoE, and NOT a new pre-train; architecture type is "Gemma-4-E4B" [S1][S4].
- Developer NVIDIA; published October 23, 2026 (HF release listed 10/23/2026; model dates Dec 2025 - May 2026, data cutoff May 2026)
  [S1][S2]. License: OpenMDW-1.1 ("Use of this model is governed by the OpenMDW License Agreement, version 1.1"); Gemma 4 itself is Apache 2.0;
  "ready for commercial or non-commercial use" [S1][S5].
- Official repos (exact ids): `nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-BF16` (full precision HF format) [S1];
  `nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB` (Q4_K_M GGUF `Nemotron-3.5-Bolt-E4B-Q4_K_M.gguf`, 6.18 GB) [S5];
  `nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB-DFlash` (drafter GGUF `Nemotron-3.5-Bolt-E4B-DFlash-BF16.gguf`) [S5]; NVFP4 DFlash drafter for the HF
  checkpoint [S2]. Docs: product page [S2], tech report [S3], cards [S1][S5].
- File used here, `NVIDIA-Nemotron-3.5-Bolt-E4B-UD-Q6_K_XL`, is a THIRD-PARTY Unsloth Dynamic quant (`unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF`,
  UD-Q6_K_XL = 7.26 GB; UD-Q4_K_XL 5.06 GB; UD-Q8_K_XL 8.19 GB; BF16 15.1 GB) [S6]; NVIDIA's own GGUF is Q4_K_M only.
- Meaning of "E4B" (NVIDIA does not define it [S1][S2]; Google does, for the base): "The 'E' in E2B and E4B stands for 'effective' parameters" - Per-Layer
  Embeddings (PLE) give each decoder layer its own large per-token lookup table; E4B = 4.5B effective, 8B with embeddings [S4]. NVIDIA: "8B total,
  4B effective" [S1][S5]. Sibling: a larger "Bolt 74B-A9B" was announced Oct 15, 2026 (THIRD-PARTY news snippets [S11]; not read).

## 2. Architecture (as built)
- Family/type: dense decoder with sliding/global attention and PLE (Gemma 4 text stack, class `Gemma4ForConditionalGeneration`, text_config
  `gemma4_text`) [S7]. No MoE, no SSM/Mamba, no linear attention.
- Layers 42: `layer_types` = 35 sliding_attention + 7 full_attention, pattern 5 sliding then 1 full, repeated 7x; "the final layer is always global" [S7][S4].
  `sliding_window` 512 [S7][S4]. hidden 2560, FFN 10240, 8 heads, 2 KV heads, `head_dim` 256 (sliding) and `global_head_dim` 512 (full) [S7].
  `num_kv_shared_layers` 18 (the last 18 layers reuse K/V of earlier layers) [S7]; `hidden_size_per_layer_input` 256 and
  `vocab_size_per_layer_input` 262144 (PLE) [S7]. Whether llama.cpp exploits KV sharing to shrink its cache: NOT FOUND.
- Rope: full attention `proportional` theta 1,000,000 partial_rotary 0.25; sliding `default` theta 10,000; `final_logit_softcapping` 30.0;
  tied embeddings; vocab 262,144 [S7].
- Context: `max_position_embeddings` 65536 and "Input: up to 64K tokens; output: up to 64K tokens" [S7][S1] (the base Gemma 4 E4B is 128K [S4]; NVIDIA
  documents 64K only). No extension method documented (NOT FOUND).
- Extra heads / drafts: DFlash parallel drafter "proposes all draft tokens in one forward pass", "up to 21% higher throughput relative to
  Gemma-4-E4B's original MTP drafter" [S2]; drafter is a separate repo [S1][S5].
- Modalities: card says text input / text output [S5]. (Base Gemma 4 E2B/E4B also take image and audio [S8 THIRD-PARTY]; mmproj for Bolt: NOT FOUND.)
- Languages: "English and coding languages are the primary languages. Spanish, French, German, Italian, and Japanese are also supported. Post-training also
  included Chinese" [S1] (Italian is named on the HF card). Product page: "support for 35 languages, building on a base model pre-trained on +140 languages"
  [S2]. Per-language quality numbers: NOT FOUND.
- Precision: BF16 weights [S7]. Official quant: Q4_K_M via llama.cpp "with importance-matrix (imatrix) calibration", ~1M tokens of RL rollouts [S2];
  Q4_K_M vs BF16 on NVIDIA's suite: MultiChallenge 55.60 vs 53.10, RULER 64K 85.76 vs 86.99 [S5]. NVFP4 only for the drafter [S2]. NVIDIA says
  quantized variants (NVFP4, W4A16, GGUF) are things "developers can produce themselves" [S1]. Statements about quality below Q4_K_M: NOT FOUND.

## 3. Official usage — how the developer says to run it
- Chat template: Gemma 4 style; native `system` role [S4]. Consecutive user and system messages supported (THIRD-PARTY [S6]). Stray tool messages are not
  allowed: "Bolt-E4B's chat template currently does not allow stray tool responses"; for async tools send an immediate pending `tool` message, later a
  `user` message with the result [S1][S5].
- Reasoning toggle: chat-template kwarg `enable_thinking` True/False in `chat_template_kwargs`; "Thinking is on by default"; no system-prompt tag is
  documented [S1][S5]. (Base Gemma 4 uses `<|think|>` at the start of the system prompt [S4]; Bolt's card does not mention it.) `conversational_mode: True` gives
  "concise and without as much textual formatting" replies, combinable with thinking and tool calling [S1][S5]. Runtime thinking budget: llama-server
  `--reasoning on --reasoning-budget <tokens>` [S5]; vLLM via a two-step client that caps reasoning tokens and then asks for the final answer [S1]; "Restricted
  token allocations may truncate thought processes mid-sentence" [S1][S5]. Per-task recommendation of mode: "enable reasoning for complex requests or disable
  it for faster responses" [S2]; no finer guidance (NOT FOUND).
- Sampling (quote): "Temperature 1.0, top_p 0.95 in both thinking modes." [S1][S5]. No top_k, min_p or penalty in NVIDIA's text; the shipped
  `generation_config.json` has temperature 1.0, top_k 64, top_p 0.95, do_sample true (Gemma defaults) [S9]. Output length: up to 64K [S1]; recommended
  thinking budget value: NOT FOUND.
- Multi-turn: NVIDIA-specific rule NOT FOUND. Base Gemma 4 rule: thoughts from previous model turns must not be added before the next user turn, except in tool-call
  turns [S4]. Training mix: "every sample in the RLVR/RLHF training blend" used in both modes, 2:1 non-reasoning : reasoning samples per batch [S2].
- Long context: native 64K only [S7]. Benchmarked long-context: LongBench v2 (48K) 50.5, LongMemEval 72.1, RULER (64K) 87.0 [S2].
- Tool calling: native `tools` array, read `message.tool_calls` [S1]. vLLM: `--enable-auto-tool-choice --tool-call-parser gemma4 --reasoning-parser gemma4` [S1].
  llama.cpp: no parser name to pass; serve with `--jinja` [S5].
- Structured output: trained on structured-output data (StructEval-T 80.4) [S2]; JSON-mode / grammar guidance: NOT FOUND.
- Serving (developer): vLLM image `vllm/vllm-openai:v0.31.0` with `--dtype bfloat16 --max-model-len 65536 --enable-auto-tool-choice --tool-call-parser gemma4
  --reasoning-parser gemma4` [S1]; SGLang and Docker Model Runner listed [S1]; llama.cpp (from the 4GB card): docker `ghcr.io/ggml-org/llama.cpp:server-cuda13-b11459`
  with `-c 65536 -ngl 999 --jinja`; with drafter add `--spec-draft-model <drafter.gguf> --spec-type draft-dflash --spec-draft-n-max 7` [S5]. (The Model Summary
  still says "llama.cpp (recipe pending)" [S5] although recipes are given.) KV-cache dtype guidance: NOT FOUND. Hardware: Linux, NVIDIA Ampere/Blackwell/Hopper [S1].
- Fine-tuning guidance: "intended primarily for customization and post-training rather than direct production inference"; SFT, RL (NeMo RL, NeMo Gym),
  distillation, domain adaptation, quantization [S1]. Trained with GRPO-based multi-environment RL (IF, multi-step tool use, multi-turn, structured output)
  [S1]. LoRA targets / template for training / thinking-data ratio from NVIDIA: NOT FOUND. THIRD-PARTY (Unsloth, for Gemma 4 E4B) [S10]: QLoRA E4B recommended over E2B LoRA,
  "E4B LoRA is even better"; r=8 alpha=8 example; train with the non-thinking `gemma-4` template for small models; keep "a minimum of 75% reasoning" if you want to preserve
  reasoning; E2B/E4B share KV state across layers, and `use_cache=False` (forced by gradient checkpointing setups) produced garbage logits until fixed [S10].

## 4. Officially claimed strengths/weaknesses
- Positioning: "optimized for speed and intelligence per GB in conversational agents": voice/device assistants, interactive personas, embedded interfaces [S2][S1]. Legal drafting
  / long-form writing is not a stated target (NOT FOUND).
- Table (Bolt E4B / Nemotron 3 Nano 4B / Qwen 3.5 4B / Gemma 4 E4B), evaluated in reasoning mode except RoleBench, EQ-Bench v3 and RULER (non-reasoning) per [S5]; table from [S2]: Brevity Bench 82.5/73.6/75.3/80.0; MultiChallenge 53.1/35.3/51.8/42.1;
  RoleMRC 80.6/47.0/65.8/74.6; BFCL-v3 68.5/61.1/70.9/66.4; Tau2-Bench 55.1/29.2/75.1/38.5; When2Call-MT 63.4/27.7/37.8/62.9; IFBench 63.8/60.1/58.9/42.8;
  IHEval 84.8/51.3/60.6/67.0; StructEval-T 80.4/63.5/76.0/79.3; LongBench v2 (48K) 50.5/31.4/59.9/49.3; LongMemEval 72.1/25.2/66.8/70.9; RULER (64K) 87.0/91.5/95.1/86.5;
  GaRAGe 42.6/25.2/24.7/34.7; RAGTruth 77.6/71.4/75.6/77.0. IFEval: not reported (NOT FOUND). Weaker than Qwen 3.5 4B on RULER, LongBench v2, BFCL-v3, Tau2-Bench [S2][S5].
- Italian / legal / knowledge benchmarks, MMLU-class numbers: NOT FOUND. Limits stated: "Current benchmarks only partially capture what makes these agents work well"; "Results may vary
  with hardware, inference software, and configuration" [S2]; task-specific evaluation still necessary; training data demographic skews [S1].
- Speed (Q4_K_M, batch 1, llama.cpp CUDA): RTX 5070 12GB 133.4 tok/s, 3.5 GB VRAM, 548 ms TTFT at 3K input [S2].

## 5. Running it on llama.cpp (community, labelled THIRD-PARTY unless the developer wrote it)
- Support: arch is Gemma 4. Gemma 4 landed in llama.cpp via PR #21309 "model: support gemma 4 (vision + moe, no audio)", merged 2026-04-02, followed by fixes for chat template
  (#21326), tokenizer (#21343, #21488), a Gemma 4 parser (#21418), final-logit softcapping (#21390), BOS (#21500) THIRD-PARTY [S12]. NVIDIA itself publishes a llama.cpp recipe
  pinned to build b11459 [S5] (developer statement). Whether older builds mishandle PLE/KV-sharing: NOT FOUND.
- Reasoning flags: `--reasoning on|off|auto`, `--reasoning-budget N` (-1 unrestricted, 0 immediate end) [S13]; request-level `chat_template_kwargs: {"enable_thinking": false}` [S1][S13]
  (Unsloth for Gemma 4: "llama-cli might not work reliably, so use llama-server for disabling reasoning" THIRD-PARTY [S8]).
- KV cache: Gemma-family quality is sensitive to quantized KV. THIRD-PARTY [S14]: Gemma 4 26B-A4B q8_0 KL 0.377, q4_0 KL 1.088 (68.0% top-1); Gemma 4 31B q8_0 KL 0.108; Qwen 3.6 < 0.04 at q8_0;
  author concludes q8_0 "is practically lossless" is wrong for Gemma; E4B/E2B not tested. THIRD-PARTY [S15]: after llama.cpp "attention rotation" worked (as of 2026-04-26), q8_0 KV cost ~1% same-top-p on
  the 26B; another commenter saw KLD99 0.09 (f16 KV) vs 8.34 (q8_0 KV) and could not reproduce on E2B. PR #21277 ("do not quantize SWA KV cache") was merged then reverted the same day (#21332),
  so SWA-layer KV cache quantization behaviour at current HEAD is NOT FOUND [S16]. Quantized V cache needs Flash Attention (error text in [S17]). Practical: 35 sliding layers (512) + 7 global layers means the
  cache is small; f16 KV is the safe choice (DERIVED from the above, not stated by NVIDIA).
- Tool calling: issue #22786 "Gemma 4 tool call returned as content" on E4B-it (build b8919, tool call emitted as `<|tool_call>call:...<tool_call|>` text; closed, label bug-unconfirmed) THIRD-PARTY [S18];
  a similar report for E2B with empty replies after tool results [S18]. Use `--jinja`.
- Memory: PLE tables are large lookup tables (8B total vs 4.5B effective) [S4]; whether llama.cpp keeps them on CPU cheaply: NOT FOUND. MoE offload flags (`--n-cpu-moe`) do not apply: model is dense.
- Unsloth (THIRD-PARTY [S6][S8]): sampling "Temperature 1.0, top_p 0.95" (same as NVIDIA); for Gemma 4 small models "the recommended starting point is 8-bit" (Q8_0); thinking and
  `conversational_mode` toggles as NVIDIA; Gemma 4 context 128K in base.

## 6. Open questions
- NVIDIA technical report content (training details, any Italian / multilingual data, KV or quantization notes) - not read (PDF > 10 MB); download manually.
- Real KV-cache cost of E4B in llama.cpp (does it implement the 18 shared-KV layers? are SWA layers quantized by -ctk/-ctv?) and PLE placement in VRAM vs RAM.
- Effect of q8_0 KV on E4B quality (only larger Gemma 4 models were measured).
- Reasoning-mode multi-turn rule (strip or keep thinking) specific to Bolt; llama.cpp handling of `reasoning_content` in history.
- Best LoRA recipe (modules, ratio of thinking data) from NVIDIA; Unsloth's is for the Google base.
- Italian-language legal quality: no benchmark; must be measured on the team's own dev set.

## Sources
- [S1] https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-BF16 — official model card (BF16 repo)
- [S2] https://research.nvidia.com/labs/nemotron/Nemotron-3.5-Bolt-E4B-4GB/ — official NVIDIA product/research page (benchmarks, quantization, DFlash)
- [S3] https://research.nvidia.com/labs/nemotron/files/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB-Technical-Report.pdf — official tech report (NOT read: size limit)
- [S4] https://huggingface.co/google/gemma-4-E4B-it — Google base model card (E = effective, PLE, 512 window, thinking token, sampling)
- [S5] https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB — official model card (Q4_K_M GGUF, llama.cpp recipe)
- [S6] https://huggingface.co/unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF — THIRD-PARTY Unsloth GGUF repo
- [S7] https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-BF16/raw/main/config.json — official config
- [S8] https://unsloth.ai/docs/models/gemma-4 — THIRD-PARTY Unsloth Gemma 4 guide
- [S9] https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-BF16/raw/main/generation_config.json — official generation config
- [S10] https://unsloth.ai/docs/models/gemma-4/train — THIRD-PARTY Unsloth Gemma 4 fine-tuning guide
- [S11] https://www.hpcwire.com/aiwire/2026/10/15/nvidia-expands-nemotron-family-with-highest-efficiency-super-vl-and-bolt-models/ — THIRD-PARTY news (search snippet only)
- [S12] https://github.com/ggml-org/llama.cpp/pull/21309 — THIRD-PARTY llama.cpp Gemma 4 support PR (first 100k chars read)
- [S13] https://raw.githubusercontent.com/ggml-org/llama.cpp/master/tools/server/README.md — llama.cpp server docs (2026-12-02)
- [S14] https://localbench.substack.com/p/kv-cache-quantization-benchmark — THIRD-PARTY KV-cache KL benchmark (Gemma 4 26B/31B, Qwen 3.6)
- [S15] https://huggingface.co/google/gemma-4-26B-A4B-it/discussions/34 — THIRD-PARTY HF discussion on q8_0 KV and attention rotation
- [S16] https://github.com/ggml-org/llama.cpp/pull/21277 — THIRD-PARTY PR (SWA KV quantization, reverted)
- [S17] https://github.com/ggml-org/llama.cpp/issues/21450 — THIRD-PARTY issue (Metal; "quantized V cache ... requires Flash Attention")
- [S18] https://github.com/ggml-org/llama.cpp/issues/22786 — THIRD-PARTY issue (Gemma 4 E4B tool call returned as content)
