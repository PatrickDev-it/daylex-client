# gpt-oss-20b (OpenAI) — research notes

Retrieved: 2026-12-02. Every fact carries [S#] pointing at the Sources list. A fact no official source states is marked
`NOT FOUND` (never inferred), or `THIRD-PARTY [S#]` when only a non-developer source states it. `DERIVED` = my arithmetic
from an official number, shown so it can be checked.
Method caveat: pages were read through a fetch tool that summarises with a small model; quotes below are the strings it
returned (each short), numbers were read from official pages but should be re-checked against the live card before being
hard-coded into config.

## 1. Identity
- The name matches an official release. Developer OpenAI; HF repo `openai/gpt-oss-20b`; license "Permissive Apache 2.0" [S1].
  Paper page "Published Aug 8, 2025"; collection "Updated Aug 7, 2025" [S1]. No separate base repo is named on the card [S1]
  (one post-trained reasoning model; a base checkpoint is NOT FOUND).
- Official docs: model card paper [S5], launch post [S4], README [S6], harmony spec [S7], cookbook local run [S8], cookbook
  fine-tune [S9], chat template [S10].
- The file used here, `gpt-oss-20b-Q4_K_M`, is NOT an OpenAI artifact: it is a re-quant by Unsloth, THIRD-PARTY [S13]
  (`unsloth/gpt-oss-20b-GGUF`, Q4_K_M = 11.6 GB; Q8_0 12.1 GB; UD-Q4_K_XL 11.9 GB; F16 13.8 GB [S13]).
  OpenAI ships only MXFP4 ("there is currently no other quantization" [S8]).

## 2. Architecture (as built)
- Family/type: sparse MoE decoder Transformer, text-only. "Mixture-of-experts" [S4]; text-only [S4][S5].
- Params: 21B total ("20.9B"), 3.6B active per token [S4][S5]. 24 layers, residual width 2880 [S5][S2].
- Attention: alternating sliding-window / full dense layers: `layer_types` = sliding, full, sliding, full ... (12 + 12),
  `sliding_window` 128 [S2]; "the bandwidth is 128 tokens" [S5]. 64 query heads, head_dim 64, 8 KV heads (GQA group 8)
  [S2][S5]. Each head has a learned bias in the softmax denominator ("similar to attention sinks") [S5].
- MoE: 32 experts, 4 active per token (`num_local_experts` 32, `experts_per_token` 4) [S2][S4]; shared experts: none listed
  [S2]; `router_aux_loss_coef` 0.9, `swiglu_limit` 7.0 [S2].
- Extra heads / drafts shipped by developer: NOT FOUND. (A RedHat EAGLE3 speculator exists, listed as a source on a
  third-party GGUF page, THIRD-PARTY [S14].)
- Vocab 201,088, tokenizer o200k_harmony (BPE, o200k + harmony tokens) [S5][S2]. Context: `max_position_embeddings` 131072,
  rope yarn factor 32.0 from original 4096, theta 150000 [S2]; "extend the context length of dense layers to 131,072
  tokens using YaRN" [S5]; "natively support context lengths of up to 128k" [S4]. YaRN is already baked into the config;
  no separate enable step is documented (NOT FOUND).
- KV size, DERIVED from [S2]: only the 12 full-attention layers need long KV: 12 x 2 x 8 x 64 x 2 B = 24 KiB/token in f16
  -> ~0.75 GiB at 32k, ~3 GiB at 131k; the 12 sliding layers need ~window-sized cache (128 + ubatch padding in llama.cpp).
- Languages: "mostly English, text-only dataset, with a focus on STEM, coding, and general knowledge" [S4]; knowledge cutoff
  June 2024 [S5][S10]. Italian is not named as a training language [S4][S5], but it is in the MMMLU table (section 4).
- Native precision: "The models were post-trained with MXFP4 quantization of the MoE weights" [S1]; MoE weights quantized to
  MXFP4 at "4.25 bits per parameter", >90% of all params [S5]; everything else BF16 ("All other tensors will be in BF16")
  and BF16 is the recommended activation precision [S6]. `quantization_config`: quant_method mxfp4, not converted:
  attention, router, embed_tokens, lm_head [S2]. "come natively quantized in MXFP4 ... gpt-oss-20b only requires 16GB" [S4].
- What the developer says about lower-bit use: NOT FOUND (no statement on re-quantizing the MXFP4 experts).
  THIRD-PARTY [S11]: ggml-org guide says use the original MXFP4 files ("roughly equivalent to ggml's Q4_0") and that no
  further quantization is needed.

## 3. Official usage — how the developer says to run it
- Chat format: "should only be used with the harmony format as it will not work correctly otherwise" [S1][S6]. Roles
  system > developer > user > assistant > tool [S5][S7]. Channels: `analysis` (CoT, "Avoid showing these to end-users"),
  `commentary` (tool calls/preambles), `final` (user-facing) [S7]. System block: identity line, `Knowledge cutoff:`,
  `Current date:`, `Reasoning: <level>`, `# Valid channels: analysis, commentary, final. Channel must be included for every
  message.` [S7][S10]. Instructions ("system prompt") belong in the developer message [S7]; the template maps a leading
  system/developer message to the developer block with "# Instructions"; a system message after index 0 is silently dropped
  [S10]. Generation prompt emits only `<|start|>assistant` [S10].
- Reasoning levels: "low, medium, and high" [S4]; set in the system prompt, e.g. "Reasoning: high" [S1][S5]; "The recommended
  format is:" `Reasoning: high`, "The default is medium" [S7]; template default `reasoning_effort` = "medium" [S10]. The
  reference CLI says "Reasoning effort (default: low)" [S6] (a different default from the template; template governs
  llama.cpp). Higher level -> longer average CoT [S5]. There is NO "reasoning off": lowest is low (NOT FOUND otherwise).
  Per-task-type recommendation: only descriptions "Low: fast responses for general dialogue; Medium: balanced; High: deep,
  detailed analysis" [S1]. SWE-bench Verified 20b: 37.4 low / 53.2 medium / 60.7 high [S1].
- Sampling (quote): "We recommend sampling with `temperature=1.0` and `top_p=1.0`." [S6]. `generation_config.json` has
  do_sample true and NO temperature/top_p/top_k keys [S3]. top_k: OpenAI states none (NOT FOUND); Unsloth says top_k=0
  (or try 100), THIRD-PARTY [S12]. Repetition/presence penalty: NOT FOUND from OpenAI (llama.cpp guide: do not use, THIRD-PARTY [S11]).
- Output length / thinking budget: NOT FOUND (only "Higher reasoning levels increase average CoT length" [S5]).
- Multi-turn: "you should drop any previous CoT content on subsequent sampling" when the previous assistant turn ended in a
  `final` message; exception: with tool calls "we should pass the previous chain-of-thought back in" until the final answer
  [S7]; "reasoning traces from past assistant turns should be removed" [S5]; template does this ("CoT is dropped during
  all previous turns", analysis kept only for tool-call turns with no later final message) [S10]. Store a finished reply
  by replacing trailing `<|return|>` with `<|end|>` [S7]. Developers "should not directly show CoTs to users" [S4]; raw CoT
  may contain hallucinations, filter/summarise it [S5]; no direct supervision on the CoT [S4].
- Long context: native 131072 via YaRN already in config [S2][S5]; cost/degradation numbers NOT FOUND.
- Tool calling: harmony. Call = `<|start|>assistant to=functions.NAME<|channel|>commentary json<|message|>{args}<|call|>`;
  result = `<|start|>functions.NAME to=assistant<|channel|>commentary<|message|>...<|end|>` [S10][S7]. Stop tokens:
  `<|return|>` (done) and `<|call|>` (tool call) are stop tokens; `<|end|>` is not [S7]; generation_config EOS ids
  200002, 199999, 200012 [S3]. Built-in browser (`search`,`open`,`find`) and python tools exist (reference implementation,
  "purely for educational purposes") [S6]. Parser names for vLLM/SGLang/llama.cpp: not on the developer card (NOT FOUND);
  vLLM has a `gptoss` reasoning parser, THIRD-PARTY [S17].
- Structured output: put a `# Response Formats` JSON-Schema block at the end of the developer message; the prompt alone
  "only influences" behaviour and does not enforce it — "you need your own grammar and enforcement during sampling" [S7].
- Serving (developer): `vllm serve openai/gpt-oss-20b`; `ollama run gpt-oss:20b`; `lms get openai/gpt-oss-20b`;
  `python3 -m sglang.launch_server --model-path "openai/gpt-oss-20b"` [S1]. llama.cpp is not mentioned by OpenAI [S1][S6].
  Hardware: "best with at least 16GB VRAM or unified memory"; CPU offload possible but slower [S8]. KV-cache dtype guidance:
  NOT FOUND. Speculative decoding: NOT FOUND.
- Fine-tuning (OpenAI cookbook [S9]): TRL SFT; load with `Mxfp4Config(dequantize=True)`, bf16, `attn_implementation="eager"`,
  `use_cache=False`; LoRA `r=8`, `lora_alpha=16`, `target_modules="all-linear"` PLUS expert projections via
  `target_parameters` (`7.mlp.experts.gate_up_proj`, `7.mlp.experts.down_proj`, same for layers 15 and 23): "it's also
  important to include the projection layers within the expert modules" [S9]. Dataset format uses roles
  developer/user/assistant with a `thinking` field (analysis channel) and `content` (final) [S9]. SFTConfig: lr 2e-4, 1 epoch,
  batch 4 x accum 4, max_length 2048, warmup 0.03, cosine_with_min_lr 0.1, gradient checkpointing; reference run on one H100
  80GB, 1,000 examples, ~18 min [S9]. Merge with `merge_and_unload()` [S9]. OpenAI: 20b "can be fine-tuned on consumer
  hardware" [S1]. Training data mix guidance (reasoning vs non-reasoning): NOT FOUND from OpenAI.

## 4. Officially claimed strengths/weaknesses
- Positioning: gpt-oss-20b "for lower latency, and local or specialized use cases" [S6]; strong at reasoning, tool use, coding
  [S4]. 120b "matches or exceeds o4-mini on competition coding" [S4]; 20b numbers: SWE-bench Verified 53.2 (medium) [S1];
  GPQA Diamond 58.59 and "medium reasoning with tools 67.1" as shown on the card (reasoning level of the first figure not
  visible in my extract) [S1].
- Multilingual (MMMLU, 20b, Italian row): low 73.6 / medium 79.0 / high 80.5; 20b average 67.0 / 73.5 / 75.7; o4-mini Italian
  87.7 [S5].
- Factual recall (weak): SimpleQA accuracy 0.067, hallucination rate 0.914; PersonQA accuracy 0.155, hallucination rate 0.532
  (20b, no browsing) [S5]. Relevant to legal citation work: parametric knowledge is thin, the model must be fed sources.
- Instruction hierarchy (20b): system-prompt extraction 0.881; prompt-injection hijacking 0.639; phrase protection system/user
  0.793, developer/user 0.661; password protection 0.947/0.946; both gpt-oss models "generally underperform OpenAI o4-mini"
  [S5].
- IFEval/IFBench, long-context, writing-quality benchmarks for 20b: NOT FOUND in the sources read.

## 5. Running it on llama.cpp (community, labelled THIRD-PARTY unless the developer wrote it)
- Support: native `gpt-oss` architecture; llama-server reports chat format "GPT-OSS" and the server README lists `gpt-oss`
  among built-in templates and `--gpt-oss-20b-default` [S16]. Official-ish GGUF: `ggml-org/gpt-oss-20b-GGUF` (MXFP4 12.1 GB)
  THIRD-PARTY [S14]. Required version/PR: NOT FOUND (any 2026 build supports it).
- ggml-org guide (THIRD-PARTY [S11]): `llama-server -hf ggml-org/gpt-oss-20b-GGUF --ctx-size 0 --jinja -ub 2048 -b 2048`;
  for 16 GB VRAM: `--ctx-size 32768 --jinja -ub 4096 -b 4096` (whole model on GPU, ~14.9 GB at 8192 ctx); partial offload:
  `--n-cpu-moe N` (e.g. 22 on 8 GB VRAM); `-fa` for flash attention; `--jinja` "uses the chat template embedded in the GGUF".
  Sampling: `--temp 1.0 --top-p 1.0`; "Don't use repetition penalties"; disabling top-k (OpenAI recommendation) can add CPU
  overhead, llama-server defaults top-k 40 / min-p 0.1, one commenter suggests `--min-p 0.01` [S11].
- Reasoning effort in llama.cpp (THIRD-PARTY): `--chat-template-kwargs '{"reasoning_effort": "high"}'` [S11][S15]; the log keeps
  printing "Reasoning: medium" but ggerganov said it takes effect; per-request: `chat_template_kwargs` in HTTP body or
  `extra_body` in the OpenAI client; passing `reasoning_effort` directly via the OpenAI client did not work (issue #15130,
  Aug 2025, auto-closed stale Oct 2025) [S15]. Current server README documents `--reasoning-effort LEVEL` (default keeps the
  template default) and a request field `reasoning_effort` ("If `none`, reasoning/thinking is disabled. Otherwise, the value
  is made available to the jinja template") [S16]; whether `none` is meaningful for gpt-oss: NOT FOUND (OpenAI defines
  no off mode). One user reports endless output loops on 20B when effort != medium (issue #15130 comment, Aug 22 2025) [S15].
- `--reasoning-format`: modes none / deepseek / deepseek-legacy / auto (default auto) [S16]; a community thread asks why `none` is
  suggested for gpt-oss and notes harmony parsing/grammar interplay [S18]. Tool-call problems reported in Cline/Roo Code
  (clients not using native tool calls), workaround = custom grammar [S11]; LM Studio parse failure `to=function` vs
  `<|message|>` [search listing, THIRD-PARTY, github.com/lmstudio-ai/lmstudio-js/issues/493]. Current llama.cpp status of these: NOT FOUND.
- KV-cache quantization: `-ctk/-ctv` accept f32,f16,bf16,f8_e4m3,q8_0,q4_0,q4_1,iq4_nl,q5_0,q5_1 (default f16) [S16].
  A quantized V cache requires Flash Attention ("quantized V cache was requested, but this requires Flash Attention");
  issue #21450 is a Metal-only report (q8_0 K + q4_0 V fails; q4_0/q4_0 and f16/f16 work at 131072 ctx on gpt-oss-20b),
  closed "not planned" [S19]. A quality measurement of q8_0/q4_0 KV for gpt-oss-20b: NOT FOUND. (Attention sinks + SWA make
  the model a candidate for sensitivity, but that is speculation: untested.) Full-attention KV is only ~24 KiB/token (DERIVED above),
  so f16 KV costs ~3 GiB at 131k and quantizing it saves little on 16 GB + 121 GB RAM.
- Unsloth (THIRD-PARTY [S12][S13]): OpenAI values "temperature=1.0, top_p=1.0, top_k=0", min context 16,384; Unsloth llama.cpp
  line uses `--jinja -ngl 99 --ctx-size 16384 --temp 1.0 --top-p 1.0 --top-k 0`; "-ot .ffn_.*_exps.=CPU" for expert offload;
  claims fixed chat templates (tojson backslashes, analysis vs final channel for tool-call thoughts); "Any quant smaller than
  F16, including 2-bit has minimal accuracy loss" (marketing claim, no per-tensor policy given) [S12]. Why every 4-bit..6-bit
  quant is 11.5-12 GB (experts apparently left in MXFP4): NOT FOUND (inference from sizes only) -> inspect the GGUF
  tensor types before trusting "Q4_K_M" to mean the experts were re-quantized.
- Fine-tuning notes (THIRD-PARTY [S12]): QLoRA 20B = 14 GB VRAM, BF16 LoRA 44 GB; MXFP4 training kernels have no backward pass;
  Unsloth converts MoE experts to `nn.Linear` for bitsandbytes; keep "at least 75% reasoning and 25% non-reasoning" examples;
  float16 on T4 overflows (trained in BF16).

## 6. Open questions
- Does Unsloth's `Q4_K_M` keep the expert tensors in MXFP4 or re-quantize them? Dump tensor types (`gguf-dump`) or compare with
  the ggml-org MXFP4 file; evaluate on Italian legal prompts.
- Effect of q8_0/q4_0 KV cache on gpt-oss reasoning quality and loop rate (no source found); test f16 vs q8_0 on long reasoning.
- Whether `reasoning_effort` "low/high" loops on 20B persist in current llama.cpp; current tool-call parser behaviour.
- OpenAI gives no guidance on output length, penalties, top_k, KV dtype, or reasoning/non-reasoning training mix for LoRA.
- GPQA 58.59 reasoning level; IFEval/IFBench/long-context numbers for 20b (look in the arXiv model card PDF tables directly).

## Sources
- [S1] https://huggingface.co/openai/gpt-oss-20b — official model card (HF), paper date Aug 2025
- [S2] https://huggingface.co/openai/gpt-oss-20b/raw/main/config.json — official config
- [S3] https://huggingface.co/openai/gpt-oss-20b/raw/main/generation_config.json — official generation config
- [S4] https://openai.com/index/introducing-gpt-oss/ — OpenAI launch post
- [S5] https://arxiv.org/html/2508.10925 — OpenAI "gpt-oss-120b & gpt-oss-20b Model Card" (arXiv HTML)
- [S6] https://github.com/openai/gpt-oss — official README (sampling, precision, reference tools)
- [S7] https://developers.openai.com/cookbook/articles/openai-harmony — official harmony format guide
- [S8] https://developers.openai.com/cookbook/articles/gpt-oss/run-locally-ollama — official cookbook, local run
- [S9] https://developers.openai.com/cookbook/articles/gpt-oss/fine-tune-transfomers — official cookbook, fine-tuning
- [S10] https://huggingface.co/openai/gpt-oss-20b/raw/main/chat_template.jinja — official chat template
- [S11] https://github.com/ggml-org/llama.cpp/discussions/15396 — THIRD-PARTY llama.cpp guide for gpt-oss (ggml-org community)
- [S12] https://unsloth.ai/docs/new/gpt-oss-how-to-run-and-fine-tune — THIRD-PARTY Unsloth guide
- [S13] https://huggingface.co/unsloth/gpt-oss-20b-GGUF — THIRD-PARTY GGUF repo (file sizes)
- [S14] https://huggingface.co/ggml-org/gpt-oss-20b-GGUF — THIRD-PARTY MXFP4 GGUF
- [S15] https://github.com/ggml-org/llama.cpp/issues/15130 — THIRD-PARTY issue: reasoning_effort via chat-template-kwargs
- [S16] https://raw.githubusercontent.com/ggml-org/llama.cpp/master/tools/server/README.md — llama.cpp server docs (fetched 2026-12-02)
- [S17] https://docs.vllm.ai/en/stable/api/vllm/reasoning/gptoss_reasoning_parser/ — THIRD-PARTY (listing only, page not read)
- [S18] https://github.com/ggml-org/llama.cpp/discussions/15341 — THIRD-PARTY discussion (search snippet only)
- [S19] https://github.com/ggml-org/llama.cpp/issues/21450 — THIRD-PARTY issue: Metal quantized KV needs Flash Attention
