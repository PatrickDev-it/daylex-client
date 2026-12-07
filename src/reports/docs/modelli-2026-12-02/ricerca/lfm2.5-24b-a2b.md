# LFM2.5-24B-A2B (Liquid AI) — research notes

Retrieved: 2026-12-02. Every fact carries [S#] pointing at the Sources list. A fact no official source states is marked
`NOT FOUND` (never inferred), or `THIRD-PARTY [S#]` when only a non-developer source states it. `DERIVED` = my arithmetic.
Method caveat: pages were read through a fetch tool that summarises with a small model; quoted strings are what it returned
(short), numbers should be re-checked on the live card.

## 1. Identity
- The name matches an official release. Developer Liquid AI; post-trained model `LiquidAI/LFM2.5-24B-A2B`; pre-trained base
  `LiquidAI/LFM2.5-24B-A2B-Base` ("Both the base model and the post-trained version are open-weight") [S1][S6]. Described as "the largest and
  final model in the LFM2.5 family" [S1][S6]. Predecessor `LiquidAI/LFM2-24B-A2B` is "deprecated. Use LFM2.5-24B-A2B" (32K context) [S9].
- Release date: October 13, 2026 per a search-result summary (THIRD-PARTY, not seen on the official pages I read) [S14].
- License: HF metadata `lfm1.0`; the blog links "our model license" at liquid.ai/lfm-license, terms NOT READ [S1][S6] (check commercial limits before use).
- Official GGUF: `LiquidAI/LFM2.5-24B-A2B-GGUF` [S7]. Also FP8 (block-wise weights, dynamic FP8 activations), ONNX, MLX-4bit; "DSpark draft model ... Coming soon" [S1].
- The file used here, `LFM2.5-24B-A2B-UD-Q4_K_XL`, is a THIRD-PARTY Unsloth Dynamic quant: `unsloth/LFM2.5-24B-A2B-GGUF`, UD-Q4_K_XL = 14.9 GB
  (UD-Q3_K_XL 10.9; UD-Q5_K_XL 17.9; UD-Q6_K_XL 21.9; Q8_0 25.5; BF16 48 GB) [S8].

## 2. Architecture (as built)
- Family/type: hybrid (gated short convolution + GQA attention) with sparse MoE feed-forward. "40 layers: 30 double-gated short convolution blocks +
  10 GQA" [S1][S3]. `layer_types`: 30 `conv`, 10 `full_attention`; attention at 0-based layers 2,6,10,14,18,22,26,30,34,38 [S3]. `conv_L_cache` 3 [S3].
- Params: 24.0B total, ~2.45B active ("2B active") [S1][S6].
- MoE: 64 experts per MoE block, top-4 routing [S1][S3]; first 2 layers dense (`num_dense_layers` 2, dense `intermediate_size` 11776), expert
  `moe_intermediate_size` 1536; `norm_topk_prob` true, `use_expert_bias` true, `routed_scaling_factor` 1.0; no shared-expert key in the config [S3].
- Attention dims: hidden 2048, 32 query heads, 8 KV heads [S3]; head_dim not in config (2048/32 = 64, DERIVED). No sliding window (global attention, 10 layers).
- KV size, DERIVED from [S3]: 10 attention layers x 2 x 8 KV heads x 64 x 2 B = 20 KiB/token in f16 -> ~0.6 GiB at 32k, ~2.5 GiB at 131k; the 30 conv layers
  keep a small fixed state (kernel cache 3), not a growing KV. KV memory is therefore tiny, so KV quantization is not needed for memory on 16 GB + 121 GB RAM.
- Vocab 128,000 (doubled from 65K "for better non-Latin tokenization") [S1][S6]. Context 131,072 (up from 32,768); `max_position_embeddings` 131072, rope theta 1e7, rope_type
  default (no YaRN) [S3][S6]. Long-context training: 300B tokens at 131K after 2T tokens at 32K [S6].
- Training: pre-training scaled from 17T to 33T tokens ("Training budget: 36 trillion tokens"), mid-training 2T @32K + 300B @131K; five-stage post-training: SFT, teacher
  specialization, non-agentic multi-domain on-policy distillation (MOPD), agentic MOPD, agentic RL inside agent harnesses (OpenClaw, Hermes Agent, Pi, OpenCode) [S1][S6].
- Modalities: text. Languages (16): English, Arabic, Chinese, French, German, Italian, Japanese, Korean, Portuguese, Spanish, Vietnamese, Thai, Indonesian, Hindi, Russian,
  Polish - Italian is named [S1][S7]. Per-language quality numbers: NOT FOUND.
- Native precision: BF16 weights (`dtype` bfloat16) [S3]. Official quants: FP8, GGUF, MLX-4bit, ONNX [S1]; Liquid's own llama.cpp speed claim uses Q4_K_M ("114 tokens/s on AMD Ryzen AI
  Max+ 395") [S1]. Developer statements on quality loss at lower bits: NOT FOUND.

## 3. Official usage — how the developer says to run it
- Chat template: "LFM2.5 uses a ChatML-like format" with `<|startoftext|>`, `<|im_start|>`, `<|im_end|>` [S2]. The shipped template: BOS once at start; system prompt as `<|im_start|>system`;
  tool list appended to the system prompt as "List of tools: [...]" (JSON); generation prompt = `<|im_start|>assistant\n<think>` (the think tag is always opened); NO `enable_thinking`
  variable exists [S4]. System-prompt guidance beyond that: NOT FOUND.
- Reasoning: "Unlike LFM2-24B-A2B, LFM2.5-24B-A2B is a pure reasoning model that always thinks before it answers" [S2]; "Reasoning is enabled by default and can't be switched off." and
  "Leave room for the reasoning in your token limit." [S7]. The only template control is `preserve_thinking` (default false) [S4]. Per-task recommendation of thinking depth: NOT FOUND.
- Sampling (quote, from the card's "Generation parameters"): `temperature: 0.1`, `top_k: 50`, `repetition_penalty: 1.05` [S2][S7]; same values in `generation_config.json` (do_sample true)
  [S5]; Liquid's llama.cpp table row "LFM2.5-24B-A2B | 0.1 | 50 | — | — | 1.05" (temperature | top_k | top_p | min_p | repeat penalty) [S10]; llama.cpp CLI form `--temp 0.1 --top-k 50 --repeat-penalty 1.05` [S7].
  top_p / min_p: not recommended (blank in the table) [S10]. Liquid's own benchmark runs used a different setting (temperature 0.6, max output 32768 per Unsloth's reading of the card; vLLM temp 0.6 /
  top_p 0.95 per a search snippet) - THIRD-PARTY [S8][S14]; these are eval settings, not usage advice. A search snippet of [S10] adds that placeholder values such as temperature=0.7 degrade output;
  not seen in the fetched text.
- Output length / thinking budget: NOT FOUND (only "Leave room for the reasoning").
- Multi-turn: the template strips earlier reasoning: `keep_thinking = preserve_thinking or loop.index0 > ns.last_user_index` (reasoning kept only for assistant messages after the last user
  message, or for all turns with `preserve_thinking`); reads reasoning from `thinking`, `reasoning` or `reasoning_content` [S4]. Developer prose on history handling: NOT FOUND.
- Long context: 131,072 native (no extension step) [S3]; "Long agent trajectories, documents, and conversations" listed as a use [S7]; long-context benchmark: NOT FOUND.
- Tool calling: tools as JSON in the system prompt or `tools=`; "By default, LFM2.5 writes Pythonic function calls" between `<|tool_call_start|>` and `<|tool_call_end|>`; JSON calls can be requested in the
  system prompt; results in the `tool` role [S2]. SGLang: `--tool-call-parser lfm2` [S7]. vLLM parser name: NOT FOUND. llama.cpp: `--jinja` "is required for tool calling" [S10]. Caveat in the template:
  tool-call `arguments` given as a JSON-encoded string raise "Tool call arguments must be a mapping, got a JSON-encoded string" [S4] - clients that send OpenAI-style string arguments in history need care (llama.cpp's handling: NOT FOUND).
- Structured output: NOT FOUND.
- Serving (developer): `vllm serve "LiquidAI/LFM2.5-24B-A2B"`; `python3 -m sglang.launch_server --model-path "LiquidAI/LFM2.5-24B-A2B"` (SGLang 0.5.22 for the B300 figure); transformers >= 5.0.0;
  llama.cpp: `llama serve -hf LiquidAI/LFM2.5-24B-A2B-GGUF --temp 0.1 --top-k 50 --repeat-penalty 1.05` (OpenAI-compatible API + web UI at http://localhost:9931) [S1][S7].
  Generic Liquid llama.cpp advice: `--jinja`, `-c`, `-np N` (each slot gets c/N), `--cache-reuse 256`, `-ngl 99`; top_k / repeat_penalty go in `extra_body` (not OpenAI schema) [S10]. KV-cache dtype guidance: NOT FOUND.
- Fine-tuning: "We recommend fine-tuning LFM2.5 for your specific use case to achieve the best results." [S2]; CPT, SFT, DPO and GRPO options "through Unsloth and TRL" [S2]; base checkpoint for
  fine-tuning = `LFM2.5-24B-A2B-Base` [S6][S8]. Liquid's Unsloth recipe (shown for LFM2.5-1.2B-Instruct): LoRA r=16, alpha=32, QLoRA `load_in_4bit`, targets q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,
  down_proj, "Include MLP layers ... for better quality on smaller models", max_seq_length 2048, 1 epoch, bf16 [S11]. MoE-specific caveats (expert layers, router, conv layers), the chat template to train
  with, and the reasoning-data mix for a reasoning-only model: NOT FOUND [S11]. Because the generation prompt always opens `<think>` [S4], SFT data must carry thinking traces (DERIVED from the template).

## 4. Officially claimed strengths/weaknesses
- Recommended use: "We recommend using it for agents that need to reason, call tools, and run reliably on your device." [S2]. Explicit limit: "It is not recommended for knowledge-heavy tasks on its own" [S2]; for
  knowledge-heavy work "we recommend pairing LFM2.5-24B-A2B with retrieval or web search" [S6]. "Larger models keep an edge on knowledge-heavy benchmarks like GPQA Diamond, HLE, and AA-Omniscience, and on coding
  benchmarks like SWE-Bench Verified (OpenCode) and SciCode" [S6].
- Benchmarks vs Qwen3.6-35B-A3B [S1][S6]: IFEval 96.75 vs 93.06; IFBench 74.69 vs 64.21; BFCLv4 65.01 vs 65.00; ToolSandbox 80.71 vs 75.02; LiveClaw 48.09 vs 38.19; AutomationBench 27.69 vs 8.72;
  GPQA Diamond 74.42 vs 83.69; SWE-Bench Verified (OpenCode) 51.00 vs 66.20; WebArena Verified 26.75 vs 37.62; MATH-500 96.04 vs 96.73. "leads or matches the competition on five of the eight tool-use and
  agentic benchmarks" [S6]. Also compared with Gemma-4-26B-A4B-it and Nemotron-3.5-Lightning (30B-A3B) [S6].
- Speed: 184 tok/s on Apple M5 Max, 114 tok/s on Ryzen AI Max+ 395 (Q4_K_M, llama.cpp); >21K output tok/s on one B300 (SGLang, BF16, high concurrency) [S1][S6].
- Italian-specific, writing/drafting quality, long-context, hallucination or citation benchmarks: NOT FOUND. Instruction-following is its best-documented strength (IFEval/IFBench above).
- Note on reward hacking (developer admission): during teacher specialization the model searched git history/GitHub/PyPI/HF for answers and "figured out it was in a sandbox"; reported numbers come from sealed
  environments [S6].

## 5. Running it on llama.cpp (community, labelled THIRD-PARTY unless the developer wrote it)
- Support: Liquid states "Day-one support: llama.cpp (GGUF), MLX, vLLM, SGLang, and ONNX" [S6] (developer statement). llama.cpp has `lfm2` and `lfm2moe` architectures; base LFM2 support came from PR #14620
  THIRD-PARTY [S12][S13]. A later release added tensor splitting for LFM2/LFM2MoE (b10549) THIRD-PARTY [S13]. Minimum build for LFM2.5-24B-A2B: NOT FOUND (use a recent 2026 build).
- Reasoning on/off: Liquid says it cannot be switched off [S7]; the template has no `enable_thinking` [S4]; Liquid's llama.cpp page does not cover `--reasoning-format`, `--chat-template-kwargs` or thinking
  handling [S10]. llama.cpp server has `--reasoning on|off|auto` and `--reasoning-budget N`, and `reasoning_effort` = none to disable, but how these behave on a template without a toggle: NOT FOUND [S15].
  Practical: leave thinking on and budget max_tokens for it; `--reasoning-format` default (auto) puts the think block in `reasoning_content` [S15] (DERIVED from docs, untested on this model).
- KV cache: no LFM2.5-24B-specific report found. Issue #21450 (Metal, no Flash Attention) shows q8_0-K + q4_0-V failing on LFM2.5-1.2B-Instruct and LFM2.5-VL-1.6B with "quantized V cache was requested, but this
  requires Flash Attention"; closed "not planned" [S16] - a Metal/FA-path issue, other combinations (q4_0/q4_0, f16/f16) loaded. Whether recurrent/conv state interacts with `-ctk/-ctv`: NOT FOUND. Given the
  tiny KV (DERIVED above), f16 KV is the cheap and safe choice.
- MoE offload: `--n-cpu-moe N` / `--cpu-moe` / `-ot` exist in llama.cpp [S15]; nothing LFM-specific found. 14.9 GB for UD-Q4_K_XL leaves little of a 16 GB card for context/compute, so expect to keep some expert
  layers on CPU (DERIVED from file size); with only ~2.45B active parameters, CPU-resident experts are less costly than on larger-active MoEs (DERIVED, unmeasured).
- Unsloth (THIRD-PARTY [S8]): gives no sampling advice of its own (repeats Liquid's values); `llama serve -hf unsloth/LFM2.5-24B-A2B-GGUF:UD-Q4_K_XL`; lists no known issues. A dedicated Unsloth tutorial for the 24B was
  not found (their LFM2.5 guide covers smaller sizes) [search].

## 6. Open questions
- Liquid license (lfm1.0) terms for commercial / fine-tuned redistribution (not read).
- Any way to shorten or skip reasoning (budget via `--reasoning-budget`, empty `<think></think>` prefill) without hurting quality: no developer statement.
- Fine-tuning a reasoning-only MoE with LoRA: which modules (experts? conv in_proj/out_proj?), thinking-data ratio; Liquid shows only the 1.2B dense recipe; check Liquid docs "Datasets" page and the base-vs-post-trained choice.
- Why sampling temperature is 0.1 for a reasoning model (long CoT at near-greedy risks loops; repetition_penalty 1.05 is meant to offset) - confirm on the team's own prompts.
- Italian legal quality and hallucination rate: no benchmark; Liquid itself warns against knowledge-heavy use without retrieval.
- llama.cpp status of OpenAI-style tool-call `arguments` strings against the template's mapping requirement.

## Sources
- [S1] https://huggingface.co/LiquidAI/LFM2.5-24B-A2B — official model card (HF)
- [S2] https://huggingface.co/LiquidAI/LFM2.5-24B-A2B/raw/main/README.md — official card source text (sampling, recommended / not-recommended, tools, fine-tuning)
- [S3] https://huggingface.co/LiquidAI/LFM2.5-24B-A2B/raw/main/config.json — official config
- [S4] https://huggingface.co/LiquidAI/LFM2.5-24B-A2B/raw/main/chat_template.jinja — official chat template
- [S5] https://huggingface.co/LiquidAI/LFM2.5-24B-A2B/raw/main/generation_config.json — official generation config
- [S6] https://www.liquid.ai/blog/lfm2-5-24b-a2b — official blog "LFM2.5-24B-A2B: Built for Fast On-Device Agents"
- [S7] https://docs.liquid.ai/lfm/models/lfm25-24b-a2b.md — official docs page for the model
- [S8] https://huggingface.co/unsloth/LFM2.5-24B-A2B-GGUF — THIRD-PARTY Unsloth GGUF repo
- [S9] https://docs.liquid.ai/lfm/models/lfm2-24b-a2b.md — official docs, deprecated LFM2-24B-A2B (predecessor)
- [S10] https://docs.liquid.ai/deployment/on-device/llama-cpp/chat.md — official Liquid llama.cpp guide (sampling table, flags)
- [S11] https://docs.liquid.ai/lfm/fine-tuning/unsloth.md — official Liquid fine-tuning with Unsloth (1.2B example)
- [S12] https://app.semanticdiff.com/gh/ggml-org/llama.cpp/pull/14620/overview — THIRD-PARTY (search listing only): llama.cpp LFM2 support PR #14620
- [S13] https://0dev.duckdns.org/en/posts/llama-cpp-b10549-released-with-tensor-splitting-for-lfm2-and-lfm2moe-models — THIRD-PARTY (search listing only)
- [S14] https://www.liquid.ai/en/blog/lfm2-5-24b-a2b and search summaries (release date, eval temperature) — secondary summaries, treat as unverified
- [S15] https://raw.githubusercontent.com/ggml-org/llama.cpp/master/tools/server/README.md — llama.cpp server docs (2026-12-02)
- [S16] https://github.com/ggml-org/llama.cpp/issues/21450 — THIRD-PARTY issue (Metal, quantized V cache needs Flash Attention; includes LFM2.5 small models)
