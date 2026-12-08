"""A fidelity set read through production's path (evals.fidelity read: fascicolo.extract, page_ocr, MiniCPM-OCR at
$OCR_URL) with some of the SDK's settings changed, one variable at a time against the same pages: OVERRIDES is JSON
merged, key by key, over the settings page_ocr gives the SDK, e.g.
  '{"layout": {"provider": "ppdoclayout4_paddlex", "model_dir": ".../PP-DocLayoutV4_infer"}}'
The reading goes to SET/INTO, for `python -m evals.fidelity score SET --into INTO`.

    python sdk_bench.py SET INTO OVERRIDES [--only NAME...]
"""
import argparse
import json
import os
from pathlib import Path

from evals import fidelity as fx

M = Path("/srv/daylex/models")


def merged(base: dict, extra: dict) -> dict:
    out = dict(base)
    for key, value in extra.items():
        out[key] = merged(out.get(key) or {}, value) if isinstance(value, dict) else value
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("bench", type=Path)
    p.add_argument("into")
    p.add_argument("overrides", type=json.loads)
    p.add_argument("--only", nargs="*", default=[])
    a = p.parse_args()
    import minicpmvocr
    load = minicpmvocr.load_config
    minicpmvocr.load_config = lambda path, overrides: load(path, merged(overrides, a.overrides))
    print("sdk", minicpmvocr.__version__, "overrides", json.dumps(a.overrides), flush=True)
    fx.read(a.bench, os.environ["OCR_URL"], "minicpm-ocr", str(M / "PP-DocLayoutV3_infer"), str(M / "paddle_upright"),
            a.only, into=a.into)


main()
