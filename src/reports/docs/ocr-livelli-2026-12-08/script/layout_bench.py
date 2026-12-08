"""The layout stage alone, as the SDK builds it for page_ocr (load_config, create_layout_detector on the CPU): seconds
per page over the first N pages of a set, after one warm-up page, with the threads the environment allows
(OMP_NUM_THREADS / OMP_THREAD_LIMIT, set by the caller). Also the regions found per page.

    python layout_bench.py PROVIDER MODEL_DIR SET_DIR N
"""
import statistics
import sys
import time
from pathlib import Path

import minicpmvocr
from minicpmvocr import create_layout_detector, load_config
from PIL import Image

provider, model_dir, bench, n = sys.argv[1], sys.argv[2], Path(sys.argv[3]), int(sys.argv[4])
files = sorted(p for p in bench.glob("*__*.*") if p.suffix in (".png", ".jpg"))[: n + 1]
config = load_config(str(Path(minicpmvocr.__file__).parent / "configs" / "minicpmvocr.yaml"),
                     {"input": {"file_path": str(files[0])}, "layout": {"enabled": True, "provider": provider, "model_dir": model_dir, "device": "cpu",
                                 "use_ocr_for_image_block": True}})
detector = create_layout_detector(config["layout"])
started = time.monotonic()
detector.start()
load = time.monotonic() - started
images = [Image.open(p).convert("RGB") for p in files]
detector.detect([images[0]])
times, regions = [], []
for image in images[1:]:
    t = time.monotonic()
    found = detector.detect([image])[0]
    times.append(time.monotonic() - t)
    regions.append(len(found))
print(f"sdk {minicpmvocr.__version__} {provider}: load {load:.1f} s, {len(times)} pages, s/page median "
      f"{statistics.median(times):.2f} mean {statistics.mean(times):.2f} max {max(times):.2f}, regions/page "
      f"{statistics.mean(regions):.1f}")
