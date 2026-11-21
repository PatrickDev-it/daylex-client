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
  missing page or block, which `agent/gates.py` reads back.
- Module paths named on the host: units `app:app`, `ocr_worker:app`, `watchdog`, `retrieval_runtime`; `backup`,
  `access`, `language`, `legal.build`, `legal.verify`, `legal.pipeline`, `legal.jobs`, `legal.library` from
  `deploy/*.sh`; `app.SOURCE_SHA`, `client`, `docsim`, `goals`, `protocol` from the eval tools run on the host.
  `tests/test_layers.py` (`PUBLIC`) fails if one stops resolving, and so does any `paperagent_server.<path>` or
  `paperagent_server/<path>.py` spelled anywhere in this area.
- The release bundle: `git archive --format=tar.gz <commit>` of the server branch (`paperagent_server/` at its root),
  installed by `deploy/rollout-api.sh` and fingerprinted by `app.SOURCE_SHA`. In the root repository the same files
  are `git archive <commit> src/server`.

**Inside the package**, one table in `tests/test_layers.py` (`UNITS`) says what each unit may import, the units and
the third-party packages, and the suite holds the code to it both ways (nothing undeclared, nothing declared unused):
- Leaves, what more than one part shares, import only leaves: `kit/` (text compared as a reader compares it, dates
  and amounts, the word lists, the evidence model, the prompts' rules, the settings, the model server's client, the
  retrieval contract), and at the top, where a consumer outside names them: `protocol`, `tools`, `docsim`, `access`,
  `operations_contract`, `watchdog`.
- Slices, one part of the work each: `legal/` (the law library and its sources), `casefile/` (a conversation's
  attachments and what is drawn from them), `agent/` (a run, from admission to the voice), `operations/` (devices
  and the administrative API), `goals`.
- Shells start a process and wire the rest; nothing imports them: `app`, `ocr_worker`, `retrieval_runtime`,
  `backup`, `language`, `client`.
- No module imports itself back, lazily or under `TYPE_CHECKING` included; a name is imported from the module that
  defines it. A name a second slice needs moves to the leaf that owns it, at that second caller, not before.
- The retrieval runtime reaches only what `deploy/retrieval-requirements.txt` installs: its venv has no pydantic.

**Depends on**, all declared in `pyproject.toml`, nothing from another area:
- `fastapi`, `uvicorn`: the API; `httpx`: its calls to the model and the services; `pypdfium2`, `pillow`: PDF text
  and pages for OCR (not PyMuPDF, which is AGPL); `olefile`, `pillow-heif`: Outlook .msg and old Office files, phone
  photos in HEIC (rfc/051).
- extra `retrieval` (`onnxruntime`, `numpy`, `tokenizers`): the retrieval service only, pinned for its model;
  extra `test` (`pytest`, `ruff` 0.16 pinned, `reportlab`): checks only; `gguf`, the tokenizer-bias build's only
  (`language`), is a build tool the host pins in `deploy/host.env` (`BUILD_TOOLS`).
- At run time, over HTTP or files on the host: llama-server, the retrieval, OCR, grammar and voice services,
  `/etc/paperagent/*.env`; as programs, LibreOffice headless (`soffice`, for .doc, .xls, .ppt) and `openssl` (a
  .p7m the reader cannot open), both installed by `deploy/install.sh`.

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
