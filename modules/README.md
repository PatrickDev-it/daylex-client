# Reusable modules

Each module is an independently installable package with its own manifest, README, tests and lock (rfc/061). A module
knows nothing of the products that install it: their policy, credentials, identity, language and UI stay in the
consumer's adapter. The server consumes the public API of each, like any other user would: that is why this folder
sits at the root beside `src/`, outside the product, and is not an area (rfc/075, the root README).

The modules live on the shelf of our modules, `D:\@modules` (`/mnt/d/@modules` on Ubuntu), a git repository of its
own (remote `github.com/PatrickDev-it/modules`) shared with our other projects (rfc/112). This folder tracks only
this README and `lock.json`, the release of each module Daylex ships; each `modules/<module>` is a link to the shelf,
ignored by git. A clone makes the links once, and the server resolves through them:

    python -I D:\@modules\vendorable.py link .

A module is changed on the shelf, under its four rules (its README): edit, test it alone on the trainer, commit there
and `vendorable.py release <module>`; Daylex adopts the release with `vendorable.py lock . <module>`, then `uv lock` in
`src/server` and `python scripts/lock.py`, and commits the lock after its check. `check.py` refuses a lock that is not
the shelf's release, and sends the host, like the rebuild its package, the sources the lock pins
(`vendorable.py export`), never the links' working tree.

A module's surface is its package's `__all__`: its public names and its public submodules, each of which declares
its own `__all__`. Nothing else is a contract; the server's `tests/test_layers.py` refuses a name reached past it
(rfc/078).
`agent_providers` sends one prompt to any model provider (Anthropic, OpenAI, Gemini, DeepSeek, any Chat Completions
server) with the caller's credential, or to Claude through the signed-in Claude Code login.
`bounded_planner` turns closed goal codes into a validated schedule and a checked report; the model is the caller's.
`page_ocr` reads one page image into plain text with MiniCPM-OCR 1.0 and PP-DocLayoutV3; its tests need neither.
`doc_extract` names a file by its content and reads the text of every office, mail, archive, signed, markup and
PDF format in the caller's language, within hostile-file limits; the caller's LibreOffice converts the rest and
the caller's OCR engine reads scanned pages and photos.

```check
python -m unittest discover -s agent_providers/tests -t agent_providers
python -m unittest discover -s bounded_planner/tests -t bounded_planner
python -m unittest discover -s page_ocr/tests -t page_ocr
python -m pytest -q -p no:cacheprovider doc_extract/tests
python -m ruff check agent_providers bounded_planner doc_extract page_ocr
```
