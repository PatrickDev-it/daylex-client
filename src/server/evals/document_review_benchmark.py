"""Small diagnostic probe, NOT a representative estimate of Italian accuracy.

Run with the candidate package on PYTHONPATH and the private engine listening locally.
No uploaded documents or personal data leave the server.
"""
from __future__ import annotations

import asyncio
import base64
import json
import time
from pathlib import Path

from evals.harness import parser as evaluation_parser
from paperagent_server.casefile.document_review import DocumentReview

CASES = [
    (False, "Il ricorrente chiede la fissazione dell’udienza."),
    (False, "Le parti hanno sottoscritto il contratto."),
    (False, "La domanda è proposta ai sensi dell’art. 83 c.p.c."),
    (False, "Si deduce il difetto di legitimatio ad causam e si insiste nel petitum."),
    (False, "Il fumus boni iuris e il periculum in mora giustificano la domanda cautelare."),
    (True, "Ho rilettuto il documento."),
    (True, "Le parti ha firmato il contratto."),
    (True, "Un amica ha firmato."),
    (True, "Qual’è il termine?"),
    (True, "Il ricorrente a depositato il ricorso."),
    (True, "Se avrei letto il documento, lo saprei."),
    (True, "Il contratto e stato sottoscritto."),
]


async def main(folder: Path, output: Path) -> None:
    review = DocumentReview("http://127.0.0.1:8084")
    cases = []
    for expected, sentence in CASES:
        start = time.monotonic()
        doc = {"pages": [{"blocks": [{"type": "paragraph", "text": sentence}]}]}
        result = await review.review(doc)
        cases.append({"text": sentence, "hasError": expected,
                      "blocking": any(i["blocking"] for i in result["issues"]),
                      "rules": [i["rule"] for i in result["issues"]],
                      "seconds": round(time.monotonic() - start, 4)})
    document = json.loads((folder / "italiano.json").read_text())
    pdf = base64.b64encode((folder / "italiano.pdf").read_bytes()).decode()
    start = time.monotonic()
    result = await review.review(document, pdf)
    report = {"cases": cases,
              "detectedErrors": sum(c["hasError"] and c["blocking"] for c in cases),
              "errorCases": sum(c["hasError"] for c in cases),
              "falseBlocks": sum(not c["hasError"] and c["blocking"] for c in cases),
              "cleanCases": sum(not c["hasError"] for c in cases),
              "pdf": result["pdf"], "pdfLanguageIssues": result["issues"],
              "pdfReviewSeconds": round(time.monotonic() - start, 4)}
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k not in {"cases", "pdfLanguageIssues"}}, ensure_ascii=False))


if __name__ == "__main__":
    parser = evaluation_parser(repeat=False)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    asyncio.run(main(args.folder, args.output))
