"""08-12, rfc/068 §3 and rfc/067 L6: probe_e's one-page dense tables read in horizontal strips. The page image is cut
into K bands where a row of pixels holds the least ink near each equal split (so no line of text is cut), each band is
read through production's adapter (ocr_worker.minicpm) as a page of its own, and the texts are joined. Is the loss of
a small font the slot (a strip's answer is shorter) or the resolution (the SDK slices a whole page into 9 tiles: a
strip's glyphs reach the model larger)? Run under with_minicpm.sh.

    OCR_URL=... python probe_f.py KEEP LAYOUT_DIR UPRIGHT_DIR [K...]
"""
import io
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

keep, layout, upright = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
strips = [int(k) for k in sys.argv[4:]] or [1, 2, 3, 4]
(keep / "work").mkdir(parents=True, exist_ok=True)
url = os.environ["OCR_URL"]
read = ocr_worker.minicpm({"OCR_MODEL_PORT": url.rsplit(":", 1)[1].strip("/"), "OCR_MODEL_ALIAS": "minicpm-ocr",
                           "OCR_LAYOUT_DIR": str(layout), "OCR_UPRIGHT_DIR": str(upright), "OCR_LAYOUT_DEVICE": "cpu",
                           "OCR_MODEL_PARALLEL": "2", "RUNTIME_DIRECTORY": str(keep / "work")})


def table(rows_n: int, cols: int, size: float, rng: random.Random):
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
            return doc, rows, pdf
        rng.setstate(state)
        rows_n -= 2


def bands(page: Image.Image, k: int) -> list[Image.Image]:
    """`page` in `k` horizontal bands, each cut at the row of pixels with the least ink within 3% of an equal split."""
    width, height = page.size
    ink = (255 - np.asarray(page.convert("L"), dtype=np.int64)).sum(axis=1).tolist()
    window = max(1, height * 3 // 100)
    cuts = [0]
    for i in range(1, k):
        target = height * i // k
        cuts.append(min(range(target - window, target + window), key=lambda y: (ink[y], abs(y - target))))
    cuts.append(height)
    return [page.crop((0, top, width, bottom)) for top, bottom in zip(cuts, cuts[1:])]


rng = random.Random(7)
for rows_n, cols, size in ((64, 8, 4.0), (60, 10, 4.0), (84, 8, 3.2), (84, 10, 3.2), (100, 10, 2.8)):
    doc, rows, pdf = table(rows_n, cols, size, rng)
    page = fx.render(pdf, 300)
    for k in strips:
        started = time.monotonic()
        texts, said = [], []
        for band in bands(page, k):
            png = io.BytesIO()
            band.save(png, "PNG")
            result = read(png.getvalue())
            texts.append(result.text)
            said.append(result.outcome() + (f":{result.reason}" if result.reason else ""))
        text = "\n".join(texts)
        verdicts = [fx.token_class(key.text, text)[0] for key in doc.key_tokens()]
        whole = sum(all(fx.token_class(c[0].text, text)[0] == "exact" for c in r) for r in rows)
        print(f"{doc.name} in {k} strips: {said}, keys exact {verdicts.count('exact')}/{len(verdicts)}, "
              f"rows whole {whole}/{len(rows)}, {time.monotonic() - started:.1f} s", flush=True)
