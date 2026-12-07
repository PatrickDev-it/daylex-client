# Ornith-1.0-9B (DeepReinforce) — research notes

Retrieved: 2026-12-02. Every fact carries [S#] pointing at the Sources list. A fact no official source states is marked
`NOT FOUND` (never inferred), or `THIRD-PARTY [S#]` when only a non-developer source states it. `DERIVED` = my arithmetic or a
side-by-side comparison I made.
Method caveat: pages were read through a fetch tool that summarises with a small model; quoted strings are what it returned
(short), numbers should be re-checked on the live card.

## 1. Identity
- It is an official release of a small lab, not a big-lab model: Ornith-1.0 by DeepReinforce ("DeepReinforce Team"), "a self-improving family of open-source models for agentic coding"; 9B is "the
  smallest" member, "designed for efficient single-GPU deployment" [S1]; family = 9B Dense, 31B Dense, 35B MoE, 397B MoE [S1][S12][S13]. Released June 25, 2026 (THIRD-PARTY press [S13]; Simon Willison's post dated
  2026-06-29 [S12]). DeepReinforce was previously known for CUDA-L1 (2025) [S12][S13].
- License: MIT ("MIT licensed, globally accessible, and free from regional limitations") [S1][S2]; Qwen 3.5 and Gemma 4 are Apache 2.0 (THIRD-PARTY [S12]).
- Repos: card at `deepreinforce-ai/Ornith-1.0-9B` [S1]; the card text and Unsloth's model tree also use `ornith-ai/Ornith-1.0-9B` as the base id [S6][S7]; at least four unrelated user copies carry the same name
  (ansulev, anssio, liskasYR, nvcky, ...) - search listing, THIRD-PARTY [search]. Use the org-owned one. Official GGUF: the card says to "publish one at deepreinforce-ai/Ornith-1.0-9B-GGUF" [S2] (planned; existence NOT
  FOUND). The file used here, `Ornith-1.0-9B-Q4_K_M`, is THIRD-PARTY Unsloth: `unsloth/Ornith-1.0-9B-GGUF`, Q4_K_M = 5.7 GB (UD-Q4_K_XL 5.98; Q6_K 7.48; Q8_0 9.53; BF16 17.9 GB) [S6].
- What it is (base): the card says the family is "post-trained on top of Gemma 4 and Qwen 3.5" and does not map sizes to bases; no `base_model` front-matter [S1][S2]. DERIVED: the 9B is a post-train of
  Qwen3.5-9B - its `config.json` matches Qwen/Qwen3.5-9B field for field (32 layers, hidden 4096, FFN 12288, 24 linear + 8 full attention, 16/4 heads, head_dim 256, vocab 248320, ctx 262144, MTP 1,
  vision tower depth 27) [S3][S9], and the card benchmarks it against Qwen3.5-9B [S1]. An explicit "base = Qwen3.5-9B" sentence from DeepReinforce: NOT FOUND. Training method: RL that learns "to generate not only
  solution rollouts, but also the scaffold that drive those rollouts" (GRPO, scaffold -> 3 rollouts) [S1][search]; SFT stage and data: NOT FOUND.

## 2. Architecture (as built)
- Family/type: hybrid linear attention, NOT a plain dense Transformer, although the card says "a dense ~9B model (≈19 GB in bf16)" [S1] (dense = no MoE). Class `Qwen3_5ForConditionalGeneration`, `model_type` qwen3_5 [S3].
  Layout "8 × (3 × (Gated DeltaNet → FFN) → 1 × (Gated Attention → FFN))" [S9]; `layer_types` 24 `linear_attention` + 8 `full_attention` (every 4th layer), `full_attention_interval` 4 [S3].
- Params ~9B; the HF widget shows "1.47M params" (display glitch) [S1][S7]. Layers 32, hidden 4096, FFN 12288, 16 query heads, 4 KV heads, head_dim 256, `attn_output_gate` true; linear attention: 16 key heads x 128,
  32 value heads x 128, conv kernel 4, `mamba_ssm_dtype` float32 [S3].
- MoE: none. Extra heads: `mtp_num_hidden_layers` 1 (a multi-token-prediction head exists in the config) [S3]; whether the weights include it / llama.cpp uses it: NOT FOUND.
- Rope: partial_rotary_factor 0.25, mrope interleaved sections [11,11,10], theta 1e7 [S3]. Vocab 248,320 [S3]. Context: `max_position_embeddings` 262144 [S3]; the card serves with `--max-model-len 262144` [S2]. The base Qwen card
  says "262,144 natively and extensible up to 1,010,000 tokens" with YaRN and warns static YaRN may hurt short texts; "we advise maintaining a context length of at least 128K tokens to preserve thinking capabilities" [S9].
  Ornith's own YaRN guidance: NOT FOUND.
- KV size, DERIVED from [S3]: only the 8 full-attention layers have a growing KV cache: 8 x 2 x 4 x 256 x 2 B = 32 KiB/token in f16 -> ~2 GiB at 64k, ~8 GiB at 262k; the 24 Gated-DeltaNet layers keep a fixed
  recurrent state per sequence (independent of context). `use_cache: false` appears in config.json (training leftover) but `generation_config.json` has `use_cache: true` [S3][S4].
- Modalities: the architecture carries a vision encoder (27 layers, hidden 1152) [S3]; the card describes a text/coding model and mentions no image use; Unsloth GGUF page mentions no mmproj [S6].
- Languages: not stated beyond SWE-bench Multilingual (52.0) [S1]. Base Qwen3.5-9B: "Expanded support to 201 languages and dialects" [S9] (base-model claim, not Ornith's).
- Native precision: bf16 [S3]; quantizations from the developer: none (BF16 ~19 GB) [S1]; Unsloth supplies GGUFs [S6]. Statements about low-bit use: NOT FOUND (Unsloth's Qwen3.5 note: new imatrix data, MXFP4 being
  removed from some Q2-Q4 XL files, THIRD-PARTY [S10]).

## 3. Official usage — how the developer says to run it
- Chat template: Qwen3.5-style ChatML (`<|im_start|>`), modified by DeepReinforce: "We adjust the Qwen chat template to ensure consistency between training and inference" [S1][S2]. From the shipped `chat_template.jinja`
  [S5]: a system message must be first (else exception); tools are listed in a `# Tools` block as JSON in `<tools>` tags; tool calls are XML `<tool_call><function=NAME><parameter=KEY>...</parameter></function></tool_call>`;
  tool results are grouped in one user turn inside `<tool_response>` tags.
- Reasoning: "by default the assistant turn opens with a `<think> … </think>` block before the final answer" [S1][S2]. The card never mentions `enable_thinking`, non-thinking mode, `preserve_thinking` or `/no_think` [S2].
  The template [S5]: if `enable_thinking is defined and false` it emits `<think>\n\n</think>\n\n` (thinking skipped), otherwise `<think>\n` - so a no-think mode exists mechanically but is undocumented
  and untested by the developer; `preserve_thinking` does not exist in the template. Qwen3.5-9B base card: "operate in thinking mode by default"; disable with `"chat_template_kwargs": {"enable_thinking": False}`; "does not officially support the soft switch of Qwen3, i.e., /think and /nothink" [S9].
  Unsloth claims "reasoning is disabled by default" for the 0.8B/2B/4B/9B Qwen3.5 GGUFs (THIRD-PARTY [S10]) - this conflicts with the Qwen card [S9] and with Ornith's template [S5]; test, do not assume.
- Sampling (quote): "Recommended sampling parameters: `temperature=0.6`, `top_p=0.95`, `top_k=20`" [S1][S2]; "temperature=1.0 reproduces the reported benchmark setup" and Terminal-Bench uses top_p=1.0 [S1][S7].
  min_p / presence_penalty / repetition_penalty: not given by Ornith (NOT FOUND). `generation_config.json` carries only eos ids 248044 and 248046, use_cache, transformers 5.8.1 [S4]. Base Qwen3.5 values (for
  reference, not Ornith's): thinking general "temperature=1.0, top_p=0.95, top_k=20, min_p=0.0, presence_penalty=1.5"; precise coding "temperature=0.6, top_p=0.95, top_k=20, min_p=0.0, presence_penalty=0.0" [S9].
- Output length / thinking budget: NOT FOUND for Ornith. Base card: 32,768 tokens for most queries, 81,920 for complex math/programming [S9].
- Multi-turn: Ornith's template keeps `reasoning_content` for ALL earlier assistant turns (each assistant turn is rendered with a think block; the computed `last_query_index` is unused) [S5]; the base Qwen card says
  history "should only include the final output part" [S9]. The developer gives no history guidance (NOT FOUND) - the two disagree, so choose deliberately.
- Tool calling: "Tool calls are returned in the standard OpenAI `tool_calls` field" [S1]; vLLM `--enable-auto-tool-choice --tool-call-parser qwen3_xml --reasoning-parser qwen3`; SGLang `--tool-call-parser qwen3_coder
  --reasoning-parser qwen3` [S1][S2]; "Ornith-1.0-9B excels in tool-calling and agentic coding capabilities" [S2]. llama.cpp parser name: n/a (uses `--jinja` template parser).
- Structured output / JSON guidance: NOT FOUND.
- Serving (developer): Transformers >= 5.8.1, vLLM >= 0.19.1, SGLang >= 0.5.9 [S1][S2]; `vllm serve deepreinforce-ai/Ornith-1.0-9B --max-model-len 262144 --gpu-memory-utilization 0.90 --enable-prefix-caching
  --enable-auto-tool-choice --tool-call-parser qwen3_xml --reasoning-parser qwen3 --trust-remote-code` [S2]; llama.cpp: `llama-server -hf deepreinforce-ai/Ornith-1.0-9B-GGUF --port 8000 -c 262144` [S2]; Ollama
  `ollama run hf.co/deepreinforce-ai/Ornith-1.0-9B-GGUF` [S1]. Without a parser, split on `</think>` [S2]. KV-cache dtype guidance, speculative decoding: NOT FOUND.
- Fine-tuning guidance from DeepReinforce: NOT FOUND (no LoRA recipe, no data mix). THIRD-PARTY Unsloth for Qwen3.5 [S11]: "It is not recommended to do QLoRA (4-bit) training on the Qwen3.5 models, no matter MoE or dense";
  bf16 LoRA for the 9B ~22 GB; targets q,k,v,o,gate,up,down (the page does not discuss the linear-attention projections); "keep a minimum of 75% reasoning"; requires `transformers v5`; custom Mamba Triton kernels
  slow first runs; "must use the same chat template you trained with" at inference [S11]. Unsloth's Ornith page only offers a loader snippet (`max_seq_length=262144`, `load_in_4bit=True`) and no fine-tuning advice [S7].

## 4. Officially claimed strengths/weaknesses
- Positioning: "optimized for terminal-based coding agents" [S2]; "excels in tool-calling and agentic coding" [S2]. Claim: "state-of-the-art performance among open-source models of comparable size on coding benchmarks" (quoted by
  [S12]).
- Benchmarks, Ornith-1.0-9B vs Qwen3.5-9B / Qwen3.5-35B / Gemma4-12B / Gemma4-31B [S1]: Terminal-Bench 2.1 (Terminus-2) 43.1 / 21.3 / 41.4 / 21 / 42.1; Terminal-Bench 2.1 (Claude Code) 40.6 / 18.9 / 38.9; SWE-bench Verified
  69.4 / 53.2 / 70 / 44.2 / 52; SWE-bench Pro 42.9 / 31.3 / 44.6 / 27.6 / 35.7; SWE-bench Multilingual 52 / 39.7 / 60.3 / 32.5 / 51.7; NL2Repo 27.2 / 16.2 / 20.5 / 10.3 / 15.5; Claw-eval Avg 63.1 / 53.2 / 65.4 / 32.5 / 48.5.
  All self-reported.
- Nothing on instruction following (IFEval/IFBench), writing, long-context, multilingual/Italian, factuality, or legal text for Ornith: NOT FOUND. Base-model numbers (not Ornith's): Qwen3.5-9B IFEval 91.5, MMLU-Pro 82.5,
  GPQA Diamond 81.7, MMMLU 81.2, MMLU-ProX 76.3 [S9].
- Limitations: no limitations section on the 9B card [S2]. THIRD-PARTY press says the card warns the models "may underperform on non-coding tasks" [S13] - I could NOT find that sentence in the 9B README [S2]; treat as
  unverified. An RL post-train for coding scaffolds may have shifted general writing behaviour: unmeasured.

## 5. Running it on llama.cpp (community, labelled THIRD-PARTY unless the developer wrote it)
- Support: the developer lists llama.cpp/Ollama/LM Studio/Jan only as consumers of a GGUF [S1][S2]. The architecture is Qwen3.5 (hybrid Gated DeltaNet); Unsloth ships Qwen3.5 GGUFs for llama.cpp and gives `llama-server` commands
  THIRD-PARTY [S10]; Ornith GGUF: `llama serve -hf unsloth/Ornith-1.0-9B-GGUF:UD-Q4_K_XL` [S6]. Minimum build: NOT FOUND.
- Reasoning flags: Unsloth (Qwen3.5): `--chat-template-kwargs '{"enable_thinking":false}'` to disable, `true` to enable (PowerShell needs escaped quotes) [S10]; llama.cpp server has `--reasoning on|off|auto`,
  `--reasoning-budget N`, `--reasoning-format` (none / deepseek / deepseek-legacy / auto) [S14]. Since Ornith's template opens `<think>\n` by default [S5], expect thinking on unless disabled; check the GGUF's embedded
  template is Ornith's (the Unsloth page does not describe it [S6]).
- KV cache: Unsloth only says "If you're getting gibberish, your context length might be set too low. Or try using `--cache-type-k bf16 --cache-type-v bf16`" [S10]; no quality data for q8_0/q4_0 on Qwen3.5 hybrids found.
  Only 8 layers hold KV (DERIVED), so KV is ~2 GiB at 64k in f16 and quantization saves little. llama.cpp keeps `--ctx-checkpoints` (default 32) and `--cache-ram` (default 8192 MiB) for recurrent/hybrid prompt reuse [S14];
  whether Qwen3.5 needs them for multi-turn speed: NOT FOUND.
- Tool calling: llama.cpp issue #20837 (Qwen3.5 9B/35B-A3B/122B-A10B, builds ~8255-8461): with thinking on, the model wrote a tool call inside the reasoning block and the server did not parse it; closed Nov 14, 2026, closing
  commit references a PR about tool calls in reasoning blocks (for Ministral-3), so whether it covers Qwen3.5 is unclear; disabling thinking avoided it THIRD-PARTY [S15]. Unsloth: "Tool-calling improved following our chat template fixes"
  (larger Qwen3.5 GGUFs, re-download) [S10]. Whether Unsloth's Ornith GGUF carries these fixes: NOT FOUND.
- Ollama: "no Qwen3.5 GGUF works in Ollama due to separate mmproj vision files" THIRD-PARTY [S10] (irrelevant for llama.cpp).
- MoE offload flags (`--n-cpu-moe`): not applicable (no MoE). A 5.7 GB Q4_K_M fits entirely on the 16 GB card with ample room for 64k+ context (DERIVED from sizes).
- Unsloth (THIRD-PARTY [S6][S7]): repeats the developer's sampling; no known issues listed; claims "Dynamic 2.0 ... outperforms other leading quants" (marketing).

## 6. Open questions
- Which exact base DeepReinforce used for the 9B (Qwen3.5-9B inferred from config identity) and what SFT/RL data was used; whether general/Italian capability regressed vs Qwen3.5-9B.
- Whether disabling thinking (`enable_thinking=false`) works acceptably on a model RL-trained to think; developer is silent.
- History handling: strip or keep reasoning in multi-turn (template keeps it; Qwen says strip).
- Fine-tuning recipe: Qwen3.5-hybrid LoRA module list (linear-attention projections?), whether to train on top of Ornith or Qwen3.5-9B itself for a writer role.
- Presence-penalty need (Qwen base recommends 1.5 for general thinking; Ornith silent) and output-length budget.
- Whether the Unsloth GGUF embeds Ornith's modified template or the stock Qwen one; MTP head support in llama.cpp.

## Sources
- [S1] https://huggingface.co/deepreinforce-ai/Ornith-1.0-9B — official model card (HF page)
- [S2] https://huggingface.co/deepreinforce-ai/Ornith-1.0-9B/raw/main/README.md — official card source (front matter, quickstart, sampling, serving)
- [S3] https://huggingface.co/deepreinforce-ai/Ornith-1.0-9B/raw/main/config.json — official config
- [S4] https://huggingface.co/deepreinforce-ai/Ornith-1.0-9B/raw/main/generation_config.json — official generation config
- [S5] https://huggingface.co/deepreinforce-ai/Ornith-1.0-9B/raw/main/chat_template.jinja — official chat template
- [S6] https://huggingface.co/unsloth/Ornith-1.0-9B-GGUF — THIRD-PARTY Unsloth GGUF repo
- [S7] https://huggingface.co/unsloth/Ornith-1.0-9B — THIRD-PARTY Unsloth safetensors repo
- [S9] https://huggingface.co/Qwen/Qwen3.5-9B (and /raw/main/README.md, /raw/main/config.json) — official card of the inferred base model (Alibaba Qwen), not DeepReinforce
- [S10] https://unsloth.ai/docs/models/qwen3.5 — THIRD-PARTY Unsloth Qwen3.5 guide (llama.cpp flags, KV note, template fixes)
- [S11] https://unsloth.ai/docs/models/qwen3.5/fine-tune — THIRD-PARTY Unsloth Qwen3.5 fine-tuning guide
- [S12] https://simonwillison.net/2026/jun/29/ornith/ — THIRD-PARTY blog
- [S13] https://decrypt.co/372361/ornith-open-source-coding-model-built-for-agents — THIRD-PARTY press
- [S14] https://raw.githubusercontent.com/ggml-org/llama.cpp/master/tools/server/README.md — llama.cpp server docs (2026-12-02)
- [S15] https://github.com/ggml-org/llama.cpp/issues/20837 — THIRD-PARTY issue (Qwen3.5 tool call inside reasoning block)
- [search] web-search listing of HF repos named Ornith-1.0-9B and of the DeepReinforce method summary (levelup.gitconnected.com, gitee mirror); not read in full; DeepReinforce's own blog post was not retrieved
