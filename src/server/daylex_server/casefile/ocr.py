"""One page of OCR, read by the isolated worker (daylex-ocr, `ocr_worker`): the API process never loads an engine."""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass

import httpx

PAGE_TIMEOUT_S = 180
MAX_IMAGE_BYTES = 25 * 1024 * 1024
WORKERS = 2
QUEUE_SIZE = 12
LOW_CONFIDENCE = 60  # Tesseract's word score, on pages indexed before MiniCPM-OCR read them (rfc/060 §6)
UNREAD_REGIONS = "unread_regions"


@dataclass(frozen=True)
class OcrResult:
    text: str = ""
    status: str = "failed"
    mean_confidence: float | None = None  # MiniCPM-OCR gives no recognition score: None from the worker
    words: int = 0
    reason: str = ""

    def wire(self) -> dict:
        return asdict(self)

    def quality(self, page: int) -> dict:
        """A page with a region the engine did not answer is read but uncertain: words of it are missing."""
        uncertain = self.status == "read" and self.reason == UNREAD_REGIONS
        return {"page": page, "method": "ocr", "status": "uncertain" if uncertain else self.status,
                "confidence": self.mean_confidence, "chars": len(self.text), "reason": self.reason}


def read_page(image: bytes) -> OcrResult:
    socket = os.environ.get("OCR_WORKER_SOCKET", "")
    if not socket:
        return OcrResult(reason="engine_unavailable")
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
        return OcrResult(reason="worker_unavailable")
