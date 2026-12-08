"""MiniCPM-OCR-Jev on a fidelity set, as the authors built it to be used after MiniCPM-OCR 1.0 (docs/minicpm_ocr_jev_en.md):
the SDK's own test-time scaling (`tts`: the greedy reading and n-1 samples at its default sampling, all scored by Jev
on the region crop, the best kept), with every reading scored (`force_score`) and the candidates dumped, so that one run
gives what each use of Jev would have given:
  greedy    the reading production keeps today (the first candidate);
  screening greedy's Jev score against a threshold: the regions a person would be asked to check;
  best-of-n the SDK's choice among the candidates (also what `read` writes as the set's reading, `into`);
  adaptive  greedy kept when its score reaches tau, else the best candidate (the SDK's adaptive rule, one round).

    read  OUT SET [--only NAME...]   every file through fascicolo.extract (fidelity.read), MiniCPM at $OCR_URL and Jev's
                                     render+score service at $JEV_URL; each page's SDK run kept under OUT/regions
    score OUT SET                    per region: the label (does the candidate match the true text, to the character,
                                     spaces aside), Jev's score; AUROC, screening at thresholds, best-of-n and adaptive
                                     against the true keys, page by page as evals.fidelity scores a set
"""
import argparse
import json
import re
import shutil
import sys
import threading
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

from evals import fidelity as fx

M = Path("/srv/daylex/models")
TTS = {"enabled": True, "n": 4, "rm_input_form": "ternary", "force_score": True, "dump_candidates": True,
       "fallback_to_greedy": True}
SEED_BASE = 20260918  # the SDK's tts.adaptive.seed_base


def sample_on_llamacpp() -> None:
    """The SDK's llama.cpp dialect drops `n` and the sampling overrides (minicpmvocr 1.0.5, backends/dialects.py,
    build_llamacpp_payload): on llama-server TTS's n-1 samples are the greedy reading again, one each. vLLM's dialect
    honours both, and vLLM is where the authors run TTS. As vLLM would: the overrides go into the payload, and n becomes
    n requests, each with its own seed (the SDK's seed_base, a hash of the crop, the sample's index), so a run replays."""
    import dataclasses
    import hashlib

    from minicpmvocr.backends import client, dialects

    build = dialects.build_llamacpp_payload

    def with_sampling(req, engine_cfg, mm_cfg, decode_cfg):
        payload = build(req, engine_cfg, mm_cfg, decode_cfg)
        for key, value in (req.decode_overrides or {}).items():
            if key in ("temperature", "top_p", "top_k", "min_p", "seed"):
                payload[key] = value
        return payload

    dialects.DIALECTS["llamacpp"] = dataclasses.replace(dialects.DIALECTS["llamacpp"], build_payload=with_sampling)
    recognize = client.VLMClient.recognize

    def samples(self, image, prompt, max_new_tokens, slice_nums=None, n=1, decode_overrides=None):
        if n <= 1 or self.dialect.name != "llamacpp":
            return recognize(self, image, prompt, max_new_tokens, slice_nums, n, decode_overrides)
        overrides = dict(decode_overrides or {})
        seed = overrides.pop("seed", None)
        if seed is None:
            seed = SEED_BASE ^ int.from_bytes(hashlib.blake2b(image.tobytes(), digest_size=4).digest(), "big")
        runs = [recognize(self, image, prompt, max_new_tokens, slice_nums, 1,
                          overrides | {"seed": (seed + i) & 0x7FFF_FFFF}) for i in range(n)]
        first = dict(runs[0])
        first["texts"] = [r["text"] for r in runs]
        first["output_token_count"] = sum(r.get("output_token_count", 0) for r in runs)
        return first

    client.VLMClient.recognize = client.VLMClient.predict_crop = samples


def read(out: Path, bench: Path, only: list[str]) -> None:
    import os

    import minicpmvocr
    import page_ocr

    from daylex_server.casefile import fascicolo

    regions = out / "regions"
    regions.mkdir(parents=True, exist_ok=True)
    current = {"name": "", "page": 0}
    lock = threading.Lock()

    def keep(folder, ignore_errors=False):
        with lock:
            current["page"] += 1
            target = regions / f"{current['name']}~{current['page']}"
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(folder, target, ignore=shutil.ignore_patterns("crops"))
        shutil.rmtree(folder, ignore_errors=ignore_errors)

    page_ocr.shutil = SimpleNamespace(rmtree=keep)
    sample_on_llamacpp()
    load = minicpmvocr.load_config
    tts = TTS | {"rm_url": os.environ["JEV_URL"]}
    minicpmvocr.load_config = lambda path, overrides: load(path, overrides | {"tts": tts})
    extract = fascicolo.extract

    def one_file(name, mime, data):
        current.update(name=Path(name).stem, page=0)
        return extract(name, mime, data)

    fascicolo.extract = one_file
    fx.read(bench, os.environ["OCR_URL"], "minicpm-ocr", str(M / "PP-DocLayoutV3_infer"), str(M / "paddle_upright"),
            only, parallel=1, into="read-jev")  # the set's reading with best-of-n, scored by evals.fidelity


# ---------------------------------------------------------------- scoring


def flat(text: str) -> str:
    """Text as compared here: page_ocr's plain text of the region, NFC and folded quotes, no spaces or table bars."""
    from page_ocr import plain_text
    return re.sub(r"[\s|]+", "", fx.normal(plain_text(text)))


def wrong(candidate: str, truth: str) -> int:
    """Edits between the candidate and the stretch of the true page closest to it (0: the region was read right)."""
    c = flat(candidate)
    return fx.best_distance(c, truth)[0] if c else 0


def candidates(run: Path) -> list[dict]:
    """The SDK's candidate dump for one page, a record per region in reading order."""
    rows = []
    for dump in run.rglob("*.jsonl"):
        for line in dump.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if "candidates" in row and "scores" in row:
                rows.append(row)
    return sorted(rows, key=lambda r: r["case_id"])


def auroc(pos: list[float], neg: list[float]) -> float:
    """P(a right region scores above a wrong one), ties half."""
    if not pos or not neg:
        return float("nan")
    below = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return below / (len(pos) * len(neg))


def score(out: Path, bench: Path) -> None:
    truth = json.loads((bench / "truth.json").read_text(encoding="utf-8"))
    regions = []  # one per region: the page, its label, greedy's score and edits, each candidate's score and edits
    for page in sorted((out / "regions").iterdir()):
        name = page.name.split("~")[0].split("__")[0]
        gt = fx.normal("\n".join(truth[name]["lines"]))
        truth_flat = re.sub(r"[\s|]+", "", gt)
        for row in candidates(page):
            texts, scores, verdicts = row["candidates"], row["scores"] or [], row["verdicts"] or []
            if len(scores) != len(texts):
                print("unscored", page.name, row["case_id"], row.get("rm_error"))
                continue
            edits = [wrong(t, truth_flat) for t in texts]
            regions.append({"page": page.name, "label": row["label"], "texts": texts, "scores": scores,
                            "scored": [v == "scored" for v in verdicts], "edits": edits,
                            "best": row["best_index"], "raw": row.get("raw_candidate_count"),
                            "sec": {k: row.get(f"{k}_sec") or 0.0 for k in ("greedy", "sample", "rm")}})
    (out / "regions.json").write_text(json.dumps(regions, ensure_ascii=False, indent=0), encoding="utf-8")

    def summary(rows, title):
        greedy_ok = [r["scores"][0] for r in rows if r["scored"][0] and r["edits"][0] == 0]
        greedy_bad = [r["scores"][0] for r in rows if r["scored"][0] and r["edits"][0] > 0]
        print(f"{title}: {len(rows)} regions, greedy wrong {len(greedy_bad)}, not scored "
              f"{sum(not r['scored'][0] for r in rows)}, AUROC {auroc(greedy_ok, greedy_bad):.3f}")
        return greedy_ok, greedy_bad

    ok, bad = summary(regions, "all")
    by_label = defaultdict(list)
    for r in regions:
        by_label[r["label"]].append(r)
    for label, rows in sorted(by_label.items(), key=lambda kv: -len(kv[1])):
        summary(rows, f"  {label}")

    print("\nscreening on greedy's score: regions sent to a person, wrong regions caught, wrong let through")
    for t in (0.5, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99):
        sent = sum(s < t for s in ok + bad)
        caught = sum(s < t for s in bad)
        print(f"  t={t:<5} sent {sent:>4} ({100 * sent / max(1, len(ok) + len(bad)):5.1f}%)  caught {caught:>3}/{len(bad)}"
              f"  through {len(bad) - caught}")

    def chosen(r, rule):
        if rule == "greedy":
            return 0
        if rule == "best":
            return r["best"]
        tau = float(rule)
        return 0 if r["scores"][0] >= tau else r["best"]

    print("\nchoice among the candidates: regions wrong, edits, regions changed from greedy")
    for rule in ("greedy", "best", "0.98", "0.9", "0.7", "0.5"):
        picks = [chosen(r, rule) for r in regions]
        wrong_n = sum(r["edits"][i] > 0 for r, i in zip(regions, picks))
        edits = sum(r["edits"][i] for r, i in zip(regions, picks))
        changed = sum(i != 0 for i in picks)
        print(f"  {rule:7} wrong {wrong_n:>4}  edits {edits:>5}  changed {changed:>4}")
    oracle = sum(min(r["edits"]) > 0 for r in regions)
    print(f"  oracle  wrong {oracle:>4}  (a right candidate existed for the rest)")
    distinct = Counter(len(set(r["texts"])) for r in regions)
    print("distinct candidates per region:", dict(sorted(distinct.items())))
    raw = Counter(r["raw"] for r in regions)
    print("raw candidates per region:", dict(sorted(raw.items())))
    print("seconds over every region (one region at a time): " + ", ".join(
        f"{k} {sum(r['sec'][k] for r in regions):.0f}" for k in ("greedy", "sample", "rm")))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("step", choices=["read", "score"])
    p.add_argument("out", type=Path)
    p.add_argument("bench", type=Path)
    p.add_argument("--only", nargs="*", default=[])
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    read(a.out, a.bench, a.only) if a.step == "read" else score(a.out, a.bench)


sys.exit(main())
