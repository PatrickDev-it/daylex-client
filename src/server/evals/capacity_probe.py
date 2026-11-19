"""Matched synthetic capacity probe; contains no client documents or production credentials."""
import asyncio
import json
import time
from pathlib import Path

import httpx
from harness import parser


async def main(label):
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8081", timeout=240) as client:
        props = (await client.get("/props")).json()
        results = []

        async def one(index, repetitions=100):
            prompt = ("Documento sintetico: il contratto prevede consegna entro trenta giorni. " * repetitions
                      + f"\nRichiesta {index}: riassumi in tre frasi senza aggiungere fatti.")
            start = time.monotonic()
            response = await client.post("/v1/chat/completions", json={
                "messages": [{"role": "user", "content": prompt}], "max_tokens": 160,
                "temperature": 0, "seed": 42, "chat_template_kwargs": {"enable_thinking": False}})
            body = response.json()
            return {"seconds": round(time.monotonic() - start, 3), "status": response.status_code,
                    "usage": body.get("usage"), "timings": body.get("timings"),
                    "error": body.get("error"),
                    "text": body.get("choices", [{}])[0].get("message", {}).get("content", "")}

        for concurrency in (1, 3, 4, 8):
            start = time.monotonic()
            runs = await asyncio.gather(*(one(n + 100 * concurrency) for n in range(concurrency)))
            results.append({"concurrency": concurrency, "wallSeconds": round(time.monotonic()-start, 3), "runs": runs})
        # Matched ~15k prompt on both configurations; the separate 4-way probe tests beyond 16k.
        long = await one(999, 1250)
        report = {"label": label, "slots": props["total_slots"],
                  "ctx": props["default_generation_settings"]["n_ctx"], "results": results, "long": long}
        Path(f"/tmp/daylex-capacity-{label}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(json.dumps({"label": label, "batches": [(r["concurrency"], r["wallSeconds"]) for r in results], "long": long["status"]}))


if __name__ == "__main__":
    arguments = parser(repeat=False)
    arguments.add_argument("label")
    asyncio.run(main(arguments.parse_args().label))
