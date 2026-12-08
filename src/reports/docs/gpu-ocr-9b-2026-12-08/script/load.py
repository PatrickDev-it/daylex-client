"""rfc/074: a steady load on the 9B, CLIENTS at once, each asking in turn until SECONDS have passed, and what every
answer cost: time to the first token (queue and prompt), the prompt's speed, the generation's speed.

    python3 load.py URL OUT.jsonl --clients 4 --seconds 600 --prompt-tokens 12000 --answer-tokens 300 [--turns 1]

The prompts are the lines of synthetic documents (a bench's truth.json), shuffled per request behind a request id,
so no two share a prefix the server could reuse; with --turns N a client keeps one conversation for N turns, each
turn carrying the whole conversation before it, as an agent's run does. The answer has a fixed length (ignore_eos),
so generation speed is compared on equal work. Standard library only. Prints the summary as JSON, last."""
import argparse
import json
import random
import statistics
import threading
import time
import urllib.request
from pathlib import Path

CHARS_PER_TOKEN = 1.65  # the synthetic documents, dense with figures, on Qwen's vocabulary (measured 08-12)


def lines(truths: list[Path]) -> list[str]:
    out = []
    for path in truths:
        for doc in json.loads(path.read_text(encoding="utf-8")).values():
            out += [line for line in doc["lines"] if line.strip()]
    return out


def document(rng: random.Random, pool: list[str], tokens: int) -> str:
    text, size = [], 0
    while size < tokens * CHARS_PER_TOKEN:
        line = rng.choice(pool)
        text.append(line)
        size += len(line) + 1
    return "\n".join(text)


def ask(url: str, messages: list[dict], answer: int) -> dict:
    body = {"model": "qwen3.5-9b", "messages": messages, "max_tokens": answer, "ignore_eos": True, "stream": True,
            "temperature": 0.7, "chat_template_kwargs": {"enable_thinking": False},
            "stream_options": {"include_usage": True}}
    request = urllib.request.Request(f"{url}/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    started = time.monotonic()
    first, text, timings, usage = None, [], {}, {}
    with urllib.request.urlopen(request, timeout=1800) as response:
        for raw in response:
            line = raw.decode().strip()
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            chunk = json.loads(line[6:])
            for choice in chunk.get("choices") or []:
                piece = (choice.get("delta") or {}).get("content")
                if piece:
                    first = first or time.monotonic()
                    text.append(piece)
            timings = chunk.get("timings") or timings
            usage = chunk.get("usage") or usage
    ended = time.monotonic()
    return {"ttft_s": round((first or ended) - started, 3), "total_s": round(ended - started, 3),
            "prompt_tokens": usage.get("prompt_tokens", timings.get("prompt_n")),
            "cached_tokens": timings.get("cache_n"), "prompt_n": timings.get("prompt_n"),
            "prompt_tps": round(timings.get("prompt_per_second", 0), 1), "answer_tokens": timings.get("predicted_n"),
            "decode_tps": round(timings.get("predicted_per_second", 0), 2), "answer": "".join(text)}


def client(index: int, a: argparse.Namespace, pool: list[str], stop: float, out, lock: threading.Lock) -> None:
    rng = random.Random(a.seed * 1000 + index)
    asked = 0
    while time.monotonic() < stop:
        messages = [{"role": "system", "content": f"Richiesta {index}-{asked}-{rng.random()}. Rispondi in italiano."}]
        for turn in range(a.turns):
            size = a.prompt_tokens if turn == 0 else a.turn_tokens
            messages.append({"role": "user", "content": document(rng, pool, size) +
                             "\n\nRiassumi i documenti sopra in punti, con cifre, date e nomi come sono scritti."})
            try:
                result = ask(a.url, messages, a.answer_tokens)
            except Exception as error:  # noqa: BLE001 - a failed request is a result too
                result = {"error": f"{type(error).__name__}: {error}"[:300]}
                time.sleep(2)  # never a loop of refusals
            messages.append({"role": "assistant", "content": result.pop("answer", "")})
            result |= {"client": index, "turn": turn, "at": round(time.monotonic() - (stop - a.seconds), 1)}
            with lock:
                out.write(json.dumps(result) + "\n")
                out.flush()
            if time.monotonic() >= stop:
                break
        asked += 1


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    return round(values[min(len(values) - 1, int(round(q * (len(values) - 1))))], 3)


def summary(rows: list[dict]) -> dict:
    ok = [r for r in rows if "error" not in r]
    out = {"requests": len(rows), "errors": len(rows) - len(ok)}
    for turn in sorted({r["turn"] for r in ok}):
        mine = [r for r in ok if r["turn"] == turn]
        ttft = [r["ttft_s"] for r in mine]
        decode = [r["decode_tps"] for r in mine if r["decode_tps"]]
        out[f"turn{turn}"] = {
            "n": len(mine), "prompt_tokens_mean": round(statistics.mean(r["prompt_tokens"] or 0 for r in mine)),
            "cached_mean": round(statistics.mean(r["cached_tokens"] or 0 for r in mine)),
            "ttft_p50": percentile(ttft, 0.5), "ttft_p95": percentile(ttft, 0.95),
            "prompt_tps_p50": percentile([r["prompt_tps"] for r in mine], 0.5),
            "decode_tps_p50": percentile(decode, 0.5), "decode_tps_p05": percentile(decode, 0.05),
            "total_p95": percentile([r["total_s"] for r in mine], 0.95)}
    span = max((r["at"] for r in ok), default=0) or 1
    out["answer_tokens_per_s"] = round(sum(r["answer_tokens"] or 0 for r in ok) / span, 1)
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("url")
    p.add_argument("out", type=Path)
    p.add_argument("--truths", type=Path, nargs="*", default=[])
    p.add_argument("--clients", type=int, default=4)
    p.add_argument("--seconds", type=float, default=600)
    p.add_argument("--prompt-tokens", type=int, default=12000)
    p.add_argument("--turn-tokens", type=int, default=1500, help="what each later turn adds")
    p.add_argument("--answer-tokens", type=int, default=300)
    p.add_argument("--turns", type=int, default=1)
    p.add_argument("--seed", type=int, default=74)
    p.add_argument("--until", type=float, default=0, help="summarize only the answers that ended by then (s)")
    p.add_argument("--summary-only", action="store_true", help="summarize OUT as it stands, ask nothing")
    a = p.parse_args()
    if a.summary_only:
        rows = [json.loads(line) for line in a.out.read_text(encoding="utf-8").splitlines()]
        print(json.dumps(summary([r for r in rows if not a.until or r.get("at", 0) <= a.until])))
        return
    pool = lines(a.truths)
    lock = threading.Lock()
    stop = time.monotonic() + a.seconds
    with a.out.open("w", encoding="utf-8") as out:
        threads = [threading.Thread(target=client, args=(i, a, pool, stop, out, lock)) for i in range(a.clients)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    rows = [json.loads(line) for line in a.out.read_text(encoding="utf-8").splitlines()]
    print(json.dumps(summary(rows)))


main()
