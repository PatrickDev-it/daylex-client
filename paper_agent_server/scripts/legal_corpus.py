"""Preserve explicitly selected private DOCX originals and auditable OOXML extracts.

No training pairs, legal truth labels or physical page numbers are inferred.
Run on the private host; the output must stay outside public release directories.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def preserve(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"Immutable corpus conflict: {path.name}")
        return
    with path.open("xb") as stream:
        stream.write(data)
    path.chmod(0o600)


def extract(path: Path) -> dict:
    parts = []
    with zipfile.ZipFile(path) as archive:
        for name in sorted(archive.namelist()):
            if not name.startswith("word/") or not name.endswith(".xml"):
                continue
            if not (name == "word/document.xml" or any(
                    name.startswith("word/" + p) for p in ("header", "footer", "footnotes", "endnotes", "comments"))):
                continue
            root = ET.fromstring(archive.read(name))
            paragraphs = []
            for index, para in enumerate(root.iter(W + "p"), 1):
                # Deleted text is retained separately, never silently treated as current text.
                text = "".join(n.text or "" for n in para.iter(W + "t"))
                deleted = "".join(n.text or "" for n in para.iter(W + "delText"))
                if text or deleted:
                    paragraphs.append({"paragraph": index, "text": text, "deleted_text": deleted})
            parts.append({"part": name, "paragraphs": paragraphs,
                          "insertions": len(list(root.iter(W + "ins"))),
                          "deletions": len(list(root.iter(W + "del")))})
    return {"extractor": "daylex-ooxml-v1", "physical_pages": None,
            "limitations": ["Layout, images and field evaluation are not represented",
                            "Paragraph text includes inserted text; deletions remain separate",
                            "Assertions are attributable to the author, not adjudicated truth"], "parts": parts}


def build(selection: list[dict], source: Path, destination: Path) -> dict:
    os.umask(0o077)
    manifest = {"schema": 1, "purpose": "private reference corpus; future training candidates",
                "training_started": False, "pairing": "requires reviewed explicit linkage",
                "split_policy": "keep case families together; regression cases are not blind holdout",
                "documents": []}
    for item in selection:
        path = source / item["name"]
        raw = path.read_bytes()
        sha = digest(raw)
        extracted = json.dumps(extract(path), ensure_ascii=False, indent=2).encode("utf-8")
        preserve(destination / "originals" / f"{sha}.docx", raw)
        preserve(destination / "extracted" / f"{sha}.json", extracted)
        manifest["documents"].append({**item, "sha256": sha, "bytes": len(raw),
                                     "extract_sha256": digest(extracted), "label_review": "pending"})
    preserve(destination / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("selection", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    result = build(json.loads(args.selection.read_text(encoding="utf-8")), args.source, args.destination)
    print(json.dumps({"documents": len(result["documents"]), "destination": str(args.destination)}))
