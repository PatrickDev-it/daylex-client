"""08-12, rfc/068 §3: the 3-strip re-reading measured where probe_f could not, before page_ocr takes it.

`real`: every page of a set that holds a table (hard1: estratto, fatture, interessi, anagrafica in their 7 variants),
read whole and in 3 strips through production's adapter (ocr_worker.minicpm): keys exact and rows whole against the
truth, so rows across a band, headings and cells of several lines show whether the join holds.
`short`: dense tables of a few rows, whose answer is never cut short, so no signal sends them to the strips: are they
read wrong whole, and in strips?
`cpu`: probe_e's tables that failed on the CPU (64 x 8 and 60 x 10 at 4 pt) and one page of each real table layout, in
3 strips, every band timed against the adapter's request_timeout_s. Run under with_minicpm.sh (GPU=0 for `cpu`).

    OCR_URL=... python probe_g.py KEEP LAYOUT_DIR UPRIGHT_DIR real|short|cpu [SET]
"""
import io
import json
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image

from daylex_server import ocr_worker
from evals import fidelity as fx

keep, layout, upright, mode = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
bench = Path(sys.argv[5]) if len(sys.argv) > 5 else None
(keep / "work").mkdir(parents=True, exist_ok=True)
(keep / "texts").mkdir(exist_ok=True)
url = os.environ["OCR_URL"]
read = ocr_worker.minicpm({"OCR_MODEL_PORT": url.rsplit(":", 1)[1].strip("/"), "OCR_MODEL_ALIAS": "minicpm-ocr",
                           "OCR_LAYOUT_DIR": str(layout), "OCR_UPRIGHT_DIR": str(upright), "OCR_LAYOUT_DEVICE": "cpu",
                           "OCR_MODEL_PARALLEL": "2", "RUNTIME_DIRECTORY": str(keep / "work")})


def bands(page: Image.Image, k: int) -> list[Image.Image]:
    """probe_f's bands: `page` in `k` horizontal bands, each cut at the row of pixels with the least ink within 3% of
    an equal split."""
    width, height = page.size
    ink = (255 - np.asarray(page.convert("L"), dtype=np.int64)).sum(axis=1).tolist()
    window = max(1, height * 3 // 100)
    cuts = [0]
    for i in range(1, k):
        target = height * i // k
        cuts.append(min(range(target - window, target + window), key=lambda y: (ink[y], abs(y - target))))
    cuts.append(height)
    return [page.crop((0, top, width, bottom)) for top, bottom in zip(cuts, cuts[1:])]


def strips(page: Image.Image, k: int) -> tuple[str, list[str], list[float]]:
    """`page` read in `k` strips: the texts joined, what each band said and how long each took."""
    texts, said, seconds = [], [], []
    for band in bands(page, k):
        png = io.BytesIO()
        band.save(png, "PNG")
        started = time.monotonic()
        result = read(png.getvalue())
        seconds.append(round(time.monotonic() - started, 1))
        texts.append(result.text)
        said.append(result.outcome() + (f":{result.reason}" if result.reason else ""))
    return "\n".join(texts), said, seconds


def scored(name: str, text: str, keys: list[str], rows: list[list[str]]) -> dict:
    verdicts = [fx.token_class(key, text)[0] for key in keys]
    return {"keys": len(keys), "exact": verdicts.count("exact"), "altered": verdicts.count("altered"),
            "missing": verdicts.count("missing"), "rows": len(rows), "whole": sum(fx.row_whole(r, text) for r in rows)}


def synthetic(rows_n: int, cols: int, size: float, rng: random.Random):
    """probe_e's register: the same draws, so the same tables."""
    while True:
        state = rng.getstate()
        rows = [[[fx.K(fx.short_date(fx.day(rng)), "date")], [fx.K(f"{rng.randint(1, 99999):05d}", "code")]]
                + [[fx.K(fx.euro(fx.amount(rng, 100, 99_999_999)), "amount")] for _ in range(cols - 2)]
                for _ in range(rows_n)]
        head = [["Data"], ["Prot."]] + [[f"Voce {c}"] for c in range(1, cols - 1)]
        doc = fx.Doc(f"registro-{rows_n}x{cols}-{size}pt", "registro", [
            fx.Block("table", rows=[head] + rows, header=1, widths=[483 / cols] * cols, size=size, face="mono",
                     align="right")])
        pdf = fx.native_pdf(doc)
        if len(pdfium.PdfDocument(pdf)) == 1:
            return doc.name, fx.render(pdf, 300), [k.text for k in doc.key_tokens()], [[c[0].text for c in r] for r in rows]
        rng.setstate(state)
        rows_n -= 2


def run(name: str, page: Image.Image, keys: list[str], rows: list[list[str]], ks: tuple[int, ...]) -> None:
    for k in ks:
        text, said, seconds = strips(page, k)
        (keep / "texts" / f"{name}-{k}.txt").write_text(text, encoding="utf-8")
        line = {"page": name, "strips": k, "said": said, "seconds": seconds} | scored(name, text, keys, rows)
        with (keep / f"{mode}.jsonl").open("a", encoding="utf-8") as out:
            out.write(json.dumps(line, ensure_ascii=False) + "\n")
        print(json.dumps(line, ensure_ascii=False), flush=True)


def page_of(path: Path) -> Image.Image:
    if path.suffix == ".pdf":
        return fx.render(path.read_bytes(), 300)
    return Image.open(path).convert("RGB")


if mode in ("real", "cpu"):
    truth = json.loads((bench / "truth.json").read_text(encoding="utf-8"))
    tables = sorted(p for p in bench.glob("*__*.*") if truth[p.stem.split("__")[0]]["rows"])
if mode == "real":
    for path in tables:
        t = truth[path.stem.split("__")[0]]
        run(path.stem, page_of(path), [k for k, _ in t["keys"]], t["rows"], (1, 3))
elif mode == "short":
    rng = random.Random(11)
    for rows_n, cols, size in ((12, 10, 3.2), (20, 10, 3.2), (12, 10, 2.8), (20, 10, 2.8), (12, 12, 2.4),
                               (20, 12, 2.4)):
        name, page, keys, rows = synthetic(rows_n, cols, size, rng)
        run(name, page, keys, rows, (1, 3))
elif mode == "cpu":
    rng = random.Random(7)
    for rows_n, cols, size in ((64, 8, 4.0), (60, 10, 4.0)):
        name, page, keys, rows = synthetic(rows_n, cols, size, rng)
        run(name, page, keys, rows, (3,))
    for layout_name in ("estratto", "fatture", "interessi", "anagrafica"):  # one page of each, its hardest variant
        path = next(p for p in tables if p.stem.startswith(f"{layout_name}-10__") and "faded" in p.stem)
        t = truth[path.stem.split("__")[0]]
        run(path.stem, page_of(path), [k for k, _ in t["keys"]], t["rows"], (1, 3))
