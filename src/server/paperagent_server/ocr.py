"""One page of OCR, locally or through the explicitly configured isolated worker."""
from __future__ import annotations

import csv
import io
import os
import subprocess
import time
from dataclasses import asdict, dataclass

import httpx

PAGE_TIMEOUT_S = 180
MAX_IMAGE_BYTES = 25 * 1024 * 1024
WORKERS = 2
QUEUE_SIZE = 12
LOW_CONFIDENCE = 60


@dataclass(frozen=True)
class OcrResult:
    text: str = ""
    status: str = "failed"
    mean_confidence: float | None = None
    words: int = 0
    reason: str = ""

    def wire(self) -> dict:
        return asdict(self)

    def quality(self, page: int) -> dict:
        uncertain = self.status == "read" and self.mean_confidence is not None and self.mean_confidence < LOW_CONFIDENCE
        return {"page": page, "method": "ocr", "status": "uncertain" if uncertain else self.status,
                "confidence": self.mean_confidence, "chars": len(self.text),
                "reason": "low_ocr_confidence" if uncertain else self.reason}


def parse_tsv(tsv: str) -> OcrResult:
    lines: dict[tuple[str, ...], list[str]] = {}
    scores: list[float] = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") != "5" or not (text := str(row.get("text") or "").strip()):
            continue
        key = tuple(row.get(k, "") for k in ("page_num", "block_num", "par_num", "line_num"))
        lines.setdefault(key, []).append(text)
        try:
            score = float(row.get("conf", "-1"))
        except ValueError:
            continue
        if 0 <= score <= 100:
            scores.append(score)
    text = "\n".join(" ".join(words) for words in lines.values())
    return OcrResult(text, "read" if text else "empty", round(sum(scores) / len(scores), 2) if scores else None,
                     sum(len(words) for words in lines.values()))


def recognize(image: bytes) -> OcrResult:
    """Tesseract confidence is a recognition score, never a probability of factual truth."""
    if not image or len(image) > MAX_IMAGE_BYTES:
        return OcrResult(reason="invalid_image_size")
    deadline = time.monotonic() + PAGE_TIMEOUT_S
    best = OcrResult()
    for mode in ("1", "6"):
        remaining = deadline - time.monotonic()
        if remaining < 1:
            break
        try:
            done = subprocess.run(["tesseract", "stdin", "stdout", "-l", "ita", "--psm", mode, "tsv"],
                                  input=image, capture_output=True, timeout=remaining,
                                  env={**os.environ, "OMP_THREAD_LIMIT": "1"}, check=False)
        except subprocess.TimeoutExpired:
            return best if best.text else OcrResult(reason="timeout")
        except OSError:
            return best if best.text else OcrResult(reason="engine_unavailable")
        if done.returncode:
            return best if best.text else OcrResult(reason="engine_error")
        result = parse_tsv(done.stdout.decode("utf-8", "replace"))
        if mode == "1" or (result.mean_confidence or 0) > (best.mean_confidence or 0) and result.words >= best.words:
            best = result
        if best.text and (best.mean_confidence or 0) >= LOW_CONFIDENCE:
            break
    return best


def read_page(image: bytes) -> OcrResult:
    socket = os.environ.get("OCR_WORKER_SOCKET", "")
    if not socket:
        return recognize(image)
    try:
        with httpx.Client(transport=httpx.HTTPTransport(uds=socket), base_url="http://ocr",
                          timeout=PAGE_TIMEOUT_S + 10) as client:
            response = client.post("/page", content=image, headers={"Content-Type": "application/octet-stream"})
            if response.status_code == 429:
                return OcrResult(reason="queue_full")
            response.raise_for_status()
            result = OcrResult(**response.json())
            if result.status not in {"read", "empty", "failed"} or not isinstance(result.text, str):
                raise ValueError("invalid worker response")
            if result.mean_confidence is not None and not 0 <= result.mean_confidence <= 100:
                raise ValueError("invalid confidence")
            return result
    except (httpx.HTTPError, ValueError, TypeError, OSError, RuntimeError):
        # Never silently move isolated CPU work back into the API process.
        return OcrResult(reason="worker_unavailable")
