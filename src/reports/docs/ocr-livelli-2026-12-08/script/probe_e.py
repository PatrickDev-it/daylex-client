"""08-12, rfc/068: pages that are one dense table, each fitting one A4 page (probe_d's tables ran onto a second page,
and only the first was read), read through production's adapter (ocr_worker.minicpm: page_ocr, then the worker's
status and reason) against a MiniCPM-OCR server at $OCR_URL. For each table: the worker's status, outcome and reason,
the keys and whole rows found, the region's answer in tokens (the SDK's own crop record) and the seconds. Run under
with_minicpm.sh once per slot size; the server's memory is printed at the end.

    OCR_URL=... SLOT=8192 python probe_e.py KEEP LAYOUT_DIR UPRIGHT_DIR
"""
import io
import json
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pypdfium2 as pdfium

from daylex_server import ocr_worker
from evals import fidelity as fx

keep, layout, upright = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
for folder in ("work", "pages"):
    (keep / folder).mkdir(parents=True, exist_ok=True)
_rmtree = shutil.rmtree


def _stash(path, ignore_errors=False, **kw):  # keep each page's engine folder, to read the SDK's crop records
    p = Path(path)
    if p.name.startswith("page-") and p.parent == keep / "work":
        p.rename(keep / "pages" / p.name)
    else:
        _rmtree(path, ignore_errors=ignore_errors, **kw)


shutil.rmtree = _stash
url = os.environ["OCR_URL"]
read = ocr_worker.minicpm({"OCR_MODEL_PORT": url.rsplit(":", 1)[1].strip("/"), "OCR_MODEL_ALIAS": "minicpm-ocr",
                           "OCR_LAYOUT_DIR": str(layout), "OCR_UPRIGHT_DIR": str(upright), "OCR_LAYOUT_DEVICE": "cpu",
                           "OCR_MODEL_PARALLEL": "2", "RUNTIME_DIRECTORY": str(keep / "work")})


def table(rows_n: int, cols: int, size: float, rng: random.Random):
    """A register of `rows_n` rows, fewer if that many do not fit one page: the document and its PDF."""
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
            return doc, rows, pdf
        rng.setstate(state)
        rows_n -= 2


rng = random.Random(7)
print(f"slot {os.environ.get('SLOT', '?')}", flush=True)
for rows_n, cols, size in ((64, 8, 4.0), (60, 10, 4.0), (84, 8, 3.2), (84, 10, 3.2), (100, 10, 2.8)):
    doc, rows, pdf = table(rows_n, cols, size, rng)
    png = io.BytesIO()
    fx.render(pdf, 300).save(png, "PNG")
    before = {p.name for p in (keep / "pages").iterdir()}
    started = time.monotonic()
    result = read(png.getvalue())
    seconds = time.monotonic() - started
    verdicts = [fx.token_class(k.text, result.text)[0] for k in doc.key_tokens()]
    whole = sum(all(fx.token_class(c[0].text, result.text)[0] == "exact" for c in r) for r in rows)
    tokens = []
    for name in sorted({p.name for p in (keep / "pages").iterdir()} - before):
        for record in (keep / "pages" / name).rglob("crop_timing.jsonl"):
            tokens += [(json.loads(line)["label"], json.loads(line)["prompt_tokens"],
                        json.loads(line)["completion_tokens"]) for line in record.read_text().splitlines()]
    print(f"{doc.name}: {len(rows)} rows, status {result.status} outcome {result.outcome()} reason {result.reason!r}, "
          f"keys exact {verdicts.count('exact')}/{len(verdicts)}, rows whole {whole}/{len(rows)}, "
          f"{seconds:.1f} s, regions (label, prompt, answer) {tokens}", flush=True)
port = url.rsplit(":", 1)[1].strip("/")
for line in subprocess.run(["ps", "-C", "llama-server", "-o", "rss=,args="], capture_output=True, text=True).stdout.splitlines():
    if f"--port {port}" in line:
        print(f"llama-server RSS {int(line.split()[0]) // 1024} MB")
print(subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader"],
                     capture_output=True, text=True).stdout.strip())
