# Server — the agent API

**Owns.** The API the app talks to (`daylex_server/`, one deployable package), what installs and runs it on the
GPU host (`deploy/`), its evals (`evals/`), and its side of the contract with the client (`contract/`,
`scripts/gen_dart.py`). Its decisions are the root repository's RFCs and ADRs; this layout is rfc/048.

**Public surface.** What other code, the host and apps already installed depend on; changing it is a protocol or a
deploy change, never a refactor:
- HTTP routes and the NDJSON event stream, versioned in `daylex_server/protocol.py` (`PROTOCOL_VERSION`).
- The contract with the app, held by `python scripts/gen_dart.py --app <client>/app --check`: five `.g.dart` files
  the server generates (`gen_dart.py` without `--check` writes them) from `protocol.py`, `tools.py`,
  `operations_contract.py` and `deploy/common.env`; `contract/tool_cases.json`, a copy of the app's
  `test/fixtures/tool_cases.json` (the app's executor is the reference, docsim follows); the app's wording of a
  missing page or block, which `agent/gates.py` reads back.
- Module paths named on the host: units `app:app`, `ocr_worker:app`, `watchdog`, `retrieval_runtime`; `backup`,
  `access`, `language`, `legal.build`, `legal.verify`, `legal.pipeline`, `legal.jobs`, `legal.library`,
  `composition` from `deploy/*.sh` (`composition` also from the root's `check.py`); `app.SOURCE_SHA`, `client`, `docsim`, `goals`, `protocol` from the eval tools run on the host.
  `tests/test_layers.py` (`PUBLIC`) fails if one stops resolving, and so does any `daylex_server.<path>` or
  `daylex_server/<path>.py` spelled anywhere in this area.
- The release bundle: `git archive --format=tar.gz <commit>` of the server branch (`daylex_server/` at its root),
  installed by `deploy/rollout-api.sh` and fingerprinted by `app.SOURCE_SHA`. In the root repository the same files
  are `git archive <commit> src/server`.

**Inside the package**, one table in `tests/test_layers.py` (`UNITS`) says what each unit may import, the units and
the third-party packages, and the suite holds the code to it both ways (nothing undeclared, nothing declared unused):
- Leaves, what more than one part shares, import only leaves: `kit/` (text compared as a reader compares it, dates
  and amounts, the word lists, the evidence model, the prompts' rules, the settings, the model server's client, the
  retrieval contract), and at the top, where a consumer outside names them: `protocol`, `tools`, `docsim`, `access`,
  `operations_contract`, `watchdog`, `composition` (what runs on the host: every unit, how it runs, every venv and
  its modules, rfc/077) and `fingerprint` (`SOURCE_SHA`).
- Slices, one part of the work each: `legal/` (the law library and its sources), `casefile/` (a conversation's
  attachments and what is drawn from them), `agent/` (a run, from admission to the voice), `operations/` (devices
  and the administrative API), `goals`.
- Shells start a process and wire the rest; nothing imports them: `app`, `ocr_worker`, `retrieval_runtime`,
  `backup`, `language`, `client`.
- No module imports itself back, lazily or under `TYPE_CHECKING` included; a name is imported from the module that
  defines it. A name a second slice needs moves to the leaf that owns it, at that second caller, not before.
- The retrieval runtime reaches only what `deploy/retrieval-requirements.txt` installs: its venv has no pydantic.
- The OCR worker reaches only what `deploy/ocr-requirements.lock` and `modules/page_ocr` install, in its own
  CPython 3.13 venv: Paddle publishes no 3.14 wheel (rfc/060 §6).

**Depends on** the independently installable file reader, planner and page OCR packages and these server packages:
- `fastapi`, `uvicorn`: the API; `httpx`: its calls to the model and the services; `doc_extract` with its `ole`,
  `heic` and `pdf` extras reads every format (rfc/051, rfc/061), PDFs and photos page by page with the OCR worker as
  its engine: `casefile/formats.py` binds it to Italian, the Word limits and this machine's LibreOffice, `fascicolo`
  to the worker, the OCR deadline and the case file's coverage; `pypdfium2` and `pillow` (not PyMuPDF, which is AGPL)
  also render the page images of `document_review`. `pyproject.toml` names the modules with their extras and
  `uv.lock` is the one resolution of all of it (rfc/076); `deploy/requirements.lock` is its export with hashes, for
  the host, written by `python scripts/lock.py`.
- extra `retrieval` (`onnxruntime`, `numpy`, `tokenizers`): the retrieval service only, pinned for its model;
  extra `test` (`pytest`, `ruff` 0.16 pinned, `reportlab`): checks only; `gguf`, the tokenizer-bias build's only
  (`language`), is a build tool the host pins in `deploy/host.env` (`BUILD_TOOLS`).
- At run time, over HTTP or files on the host: llama-server, the retrieval, OCR, grammar and voice services,
  `/etc/daylex/*.env`; as programs, LibreOffice headless (`soffice`, for .doc, .xls, .ppt) and `openssl` (a
  .p7m the reader cannot open), both installed by `deploy/install.sh`.

**Commands**, from this folder (the root's `check.py` runs the `check` block):

```check
python -m ruff check .
uv lock --check
python scripts/lock.py --check
python -m pytest -q -p no:cacheprovider
```

On Windows, run `uv sync --locked --extra test` and `uv run --locked --extra test python -m pytest`
from `src/server`.

`python check.py --host trainer` from the root runs this block, the modules' and the cross checks on the dedicated
host, in a venv installed as `deploy/install.sh` installs this area: `requirements.lock`, then the modules
the composition gives the API venv, `--no-deps`. After `uv lock`, `python scripts/lock.py` writes the export.

Not in the block, each for its reason:
- `python scripts/gen_dart.py --app <client>/app --check` needs the client; the root's `check.py` runs it across the
  two areas.
- `powershell -File deploy\rebuild.ps1 -PackageOnly` builds the archive a rebuild would send, and sends nothing.
- `python scripts/release_check.py --host trainer --hold held` reads the installed host, read only, and names how it
  differs from the commit checked out: source, venvs against their locks and modules, units against the composition,
  the production hold (rfc/077). It needs the host and a tree equal to HEAD: run it before and after a release.
- On this workstation the suite skips what only the host has (`fcntl`, the admin console's build); the host runs all.

## Personal cloud orchestration

New installations start locally. The optional personal planner uses the owner's Claude subscription through the Claude Agent SDK.
The local model resolves private references and classifies ordered goals. The planner gets public task
categories and available or required actions. It returns a validated schedule for the executor.
The worker on the dedicated host reads the materials, searches its library, prepares notes and executes app tools.
After execution, the personal profile asks Opus to choose the chat report's wording from verified outcome codes.
It answers with indices into sentences the server already approved and never writes one; the API checks each index.
Private findings are displayed in a separate app card.
The editor must acknowledge a write and the server checks its effect when replacing a field.
A report the model cannot give is composed without it, from the same sentences: the run keeps its outcome, and the
reason is recorded in `reportFailure` (rfc/088).
Selecting Sonnet changes the planner. The final personal report still requires an Opus response from the SDK.
A failure to classify or validate stops the plan. The existing GGUF model stays configurable.

### First login on the dedicated host

The full rebuild packages the modules the lock pins (`vendorable.py export`, rfc/112) into `/opt/daylex/modules`
(rfc/075), installs the modules
the composition gives the API venv (`agent_providers` with the SDKs and the bundled Claude Code binary among them), and
creates the restricted Unix account and socket. Sign in to the owner's personal account once through Anthropic's own
login flow on this host. Run these commands in a private terminal on the host.

```sh
sudo daylex-personal-planner status
sudo daylex-personal-planner enable
sudo daylex-personal-planner disable
```

The enable command signs in when necessary and checks a synthetic schedule on the restricted socket before switching the API. Disable returns the API to local execution and closes the socket. Claude Code owns credential storage and refresh in the
persistent home `/var/lib/daylex-planner`. The app and API never receive Claude OAuth tokens. The home
survives API and planner restarts. Revocation, expiry requiring interaction or replacement of the host
may require a new login. Run the enable command in an interactive terminal to reauthorize.

The API contacts the planner through a Unix socket. The hybrid installation limits the API's IP traffic
to loopback using systemd network filtering. A separate worker rebuilds the cloud prompt from a fixed
vocabulary and has private temp storage and no access to case files, backups or API logs.
The provider sees account and connection metadata plus the public operation sequence. Claude tools,
project instructions, plugins and conversation persistence are disabled for the personal planning call.

One budget bounds a request (rfc/086): `PLANNER_BUDGET` in `agent/public_task.py`, the seconds the API waits for the
worker, which it sends in the request. The worker ends `WORKER_MARGIN` sooner, and the provider call `PROVIDER_MARGIN`
sooner still, so the innermost deadline fires first and its own reason is the one that crosses. The unit's
`RuntimeMaxSec` is the budget plus `UNIT_GRACE`, and `tests/test_composition.py` holds `daylex-planner@.service` to it.
The API asks again only after the worker answered or closed its connection, never when its own deadline cut the wait.

### Provider selection

The installer provisions this personal profile once in `/etc/daylex/planner-profiles.json` with mode 0600.
The empty key selects the personal planner. Set `PLANNER_OWNER_DEVICE=all-authenticated` to share it with every authenticated Daylex account in the demonstration environment. The API keeps the authenticated account identity for files and logs. For a restricted installation, `host-only` permits only the host token, or set the SHA-256 of the key digest, a colon and the device identifier to allow one paired desktop as well. The personal default is Opus 5.5 with high effort. The app can select Opus or Sonnet and low, medium or high effort for each new request.

```json
{"":{"provider":"claude","auth":"personal","model":"claude-opus-5-5","effort":"high"}}
```

For a key-backed experiment replace the owner's profile with a provider, model ID and personal API key.
Supported adapters are `claude` (Messages), `codex` (Responses) and `gemini` (Gemini API).
Only the explicitly provisioned holder can use a profile. Each request receives a fresh systemd credential
snapshot. The SDK adapters use the credential's API quota. Claude also offers linked plan credits.
[Anthropic plan credits](https://platform.claude.com/docs/en/about-claude/api-credits-for-subscribers)

The code-only rollout requires prior installation of the planner package, the socket, the service account
and the units from the matching deploy tree. For local-only rollback set `PLANNER_PROVIDER=local` and
restart the API. The loopback filter continues protecting the private API. Previous installs without
`PLANNER_PROVIDER` retain their local workflow. Worker sizing and intent quality need a host benchmark.
