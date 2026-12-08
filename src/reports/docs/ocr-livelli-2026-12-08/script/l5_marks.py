"""08-12, rfc/071: what the identifier checks of the doc_extract on PYTHONPATH name in each page an engine read, in
the saved readings of SET/FOLDER, and the page as they leave it (a look-alike put back), so two versions of the checks
are compared on the same texts without reading again. A page of a PDF's own text is kept as it is: production checks
only what an engine read.

    python l5_marks.py SET FOLDER OUT.json
"""
import json
import sys
from pathlib import Path

from doc_extract import identifiers

bench, folder, target = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
marks = {}
for path in sorted((bench / folder).glob("*__*.json")):
    got = json.loads(path.read_text(encoding="utf-8"))
    methods = [q.get("method", "ocr") for q in got["quality"]] + ["ocr"] * (len(got["pages"]) - len(got["quality"]))
    checked = [identifiers.verify(page) if method == "ocr" else identifiers.Verified(page)
               for page, method in zip(got["pages"], methods)]
    marks[path.stem] = {"named": [list(c.doubtful) for c in checked], "pages": [c.text for c in checked]}
target.write_text(json.dumps(marks, ensure_ascii=False), encoding="utf-8")
print(target, len(marks), "readings")
