# Server — the agent API

**Owns.** The API the app talks to (`paperagent_server/`, one deployable package), what installs and runs it on the
GPU host (`deploy/`), its evals (`evals/`), and its side of the contract with the client (`contract/`,
`scripts/gen_dart.py`). Its decisions are the root repository's RFCs and ADRs; this layout is rfc/048.

**Public surface.** What other code, the host and apps already installed depend on; changing it is a protocol or a
deploy change, never a refactor:
- HTTP routes and the NDJSON event stream, versioned in `paperagent_server/protocol.py` (`PROTOCOL_VERSION`).
- The contract with the app, held by `python scripts/gen_dart.py --app <client>/app --check`: five `.g.dart` files
  the server generates (`gen_dart.py` without `--check` writes them) from `protocol.py`, `tools.py`,
  `operations_contract.py` and `deploy/common.env`; `contract/tool_cases.json`, a copy of the app's
  `test/fixtures/tool_cases.json` (the app's executor is the reference, docsim follows); the app's wording of a
  missing page or block, which `gates.py` reads back.
- Module paths named on the host: units `app:app`, `ocr_worker:app`, `watchdog`, `retrieval_runtime`; `backup`,
  `access`, `language`, `legal.build`, `legal.verify`, `legal.pipeline`, `legal.jobs`, `legal.library` from
  `deploy/*.sh`; `app.SOURCE_SHA`, `client`, `docsim`, `goals`, `protocol` from the eval tools run on the host.
- The release bundle: `git archive --format=tar.gz <commit>` of the server branch (`paperagent_server/` at its root),
  installed by `deploy/rollout-api.sh` and fingerprinted by `app.SOURCE_SHA`. In the root repository the same files
  are `git archive <commit> src/server`.

**Depends on**, all declared in `pyproject.toml`, nothing from another area:
- `fastapi`, `uvicorn`: the API; `httpx`: its calls to the model and the services; `pypdfium2`, `pillow`: PDF text
  and pages for OCR (not PyMuPDF, which is AGPL).
- extra `retrieval` (`onnxruntime`, `numpy`, `tokenizers`): the retrieval service only, pinned for its model;
  extra `test` (`pytest`, `ruff` 0.16 pinned, `reportlab`): checks only.
- At run time, over HTTP or files on the host: llama-server, the retrieval, OCR, grammar and voice services,
  `/etc/paperagent/*.env`.

**Commands**, from this folder (the root's `check.py` runs the `check` block):

```check
python -m ruff check .
python -m pytest -q -p no:cacheprovider
```

Not in the block, each for its reason:
- `python scripts/gen_dart.py --app <client>/app --check` needs the client; the root's `check.py` runs it across the
  two areas.
- `powershell -File deploy\rebuild.ps1 -PackageOnly` builds the archive a rebuild would send, and sends nothing.
- On this workstation the suite skips what only the host has (`fcntl`, the admin console's build); the host runs all.
