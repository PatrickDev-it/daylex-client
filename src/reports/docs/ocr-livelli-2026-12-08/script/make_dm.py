"""07-12: extreme1's dot-matrix pages, each also with its dots joined before the OCR, as a reader of such prints would
prepare them: a Gaussian blur (radius 2: the dots, 6 px apart, run into strokes), the ink grown (a 5 px minimum filter)
and the page at half size (LANCZOS: what the SDK's adaptive `scale` round does to a crop). A set of its own, with the
truth of the documents it holds, for `evals.fidelity read` and `score`; the variant names say the preparation.

    python make_dm.py EXTREME_SET OUT
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageFilter

source, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
truth = json.loads((source / "truth.json").read_text(encoding="utf-8"))
kept = {}
for path in sorted(source.glob("*__dotmatrix.png")):
    name = path.stem.split("__")[0]
    kept[name] = truth[name]
    page = Image.open(path).convert("L")
    page.save(out / f"{name}__dm.png")
    page.filter(ImageFilter.GaussianBlur(2)).save(out / f"{name}__dmblur.png")
    page.filter(ImageFilter.MinFilter(5)).save(out / f"{name}__dmgrow.png")
    page.resize((page.width // 2, page.height // 2), Image.Resampling.LANCZOS).save(out / f"{name}__dmhalf.png")
(out / "truth.json").write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
print(len(kept), "documents in", out)
