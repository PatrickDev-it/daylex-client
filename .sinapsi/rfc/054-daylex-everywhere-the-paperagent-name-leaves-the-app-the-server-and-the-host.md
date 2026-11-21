# RFC 054 — Daylex everywhere: the PaperAgent name leaves the app, the server and the host

> Status: **RELEASED** · ACCEPTED (user, 21-11: "Il paper agent lo devi completamente rimuovere da tutte le parti") ·
> Classification: **LTS REQUIRED** · Host: **migrated 21-11 16:50 UTC** (server ea28113) · App: **v0.1.0-b3201**
> (daylex-client main cf25b47, 21-11 22:45 UTC); update from 2901 verified in the Windows and Linux VMs (21-11)

## Release criterion
Observable behaviour: no file, window, process, folder, PDF metadata, unit or package a lawyer or an operator meets
carries the PaperAgent name. An app installed before the rename updates and keeps every chat, document, setting and
browser login with nothing done by the lawyer.

## Context
- The product is Daylex. PaperAgent survives in the following places:
  - the Dart package `paper_agent`;
  - the Windows and Linux executables (`paper_agent(.exe)`);
  - the Windows window title;
  - the data folders (`%APPDATA%\PaperAgent`, `~/Library/Application Support/PaperAgent`, `~/.local/share/paperagent`,
    `~/.paperagent`);
  - the macOS bundle id `com.daylex.paperAgent`;
  - the PDF producer;
  - the agent's name in the chat;
  - four Italian strings and the `PAPERAGENT_*` variables;
  - the Python package `paperagent_server`;
  - 13 `paperagent-*` units;
  - `/opt/paperagent`, `/etc/paperagent` and the system user `paperagent`.
- Apps already installed (≤ b2901) run their OWN updater script on the next update (`installer.dart`):
  - On Windows it refuses an archive without `paper_agent.exe` and starts that name.
  - On Linux it requires and starts `paper_agent`.
  - Their Start-menu shortcut, uninstall icon and Linux `.desktop` file point at it.
- `install-linux.sh` (b2901's and this one) installs the Linux app in `~/.local/share/daylex/app`.
- WebKit keeps a Mac app's logins under its bundle id (`~/Library/WebKit/<id>`, `~/Library/HTTPStorages/<id>`).

## Proposal
App (client):
1. The package is `daylex`, the app class `DaylexApp`, the window channel `daylex/window`, and the logs are prefixed
   `Daylex:`. Variables are `DAYLEX_URL`, `DAYLEX_TOKEN`, `DAYLEX_MOCK` and `DAYLEX_DATA`. The legacy config moves to
   `~/.daylex`. The chat agent is «Daylex». The PDF producer is «Daylex».
2. Executables: `Daylex.exe` on Windows (with a Runner.rc saying Daylex) and `daylex` on Linux. A compatibility launcher
   keeps the old name for old installs:
   - Windows: `paper_agent.exe` (about 30 lines of C++, with the app icon) starts `Daylex.exe` with the same arguments.
   - Linux: `paper_agent` is a 2-line `exec` script.
   - The updaters of this release require and start the new names.
3. Once, at start, before the instance lock (`migrateRenamedData`):
   - The old data folder is renamed to the new one, and `~/.paperagent` becomes `~/.daylex`. On the Mac, WebKit's two
     stores move to the new bundle id.
   - The new data folders (`currentAppDataDir`): `%APPDATA%\Daylex`, `~/Library/Application Support/Daylex`, and on
     Linux `~/.local/share/it.daylex.desktop`, named after the app id as Flutter names an app's support folder there.
     Not `~/.local/share/daylex`: it holds the installed app, so it always exists and the move would never happen
     (found in the Linux VM, 21-11; fixed in client 78e93b6).
   - A move happens only when the destination does not exist and no older app holds the old folder.
   - If the move fails (a file held open), the app keeps working in the old folder and tries again at the next start.
     `appDataDir()` returns the old folder while the new one does not exist.
4. Windows and Linux: at start, the shortcuts and the uninstall icon that point at the launcher are pointed at the new
   executable. The launcher can go once no install ≤ b2901 remains.
5. The macOS bundle id becomes `it.daylex.desktop`, the id Linux and the Keychain already use; one Dart constant,
   `appId` (`user_dirs.dart`), tested against `AppInfo.xcconfig` and `linux/CMakeLists.txt`. The app is signed ad
   hoc, so the Keychain's designated requirement is the cdhash, which every build changes anyway: no new prompt.
6. The legacy names live in ONE file (`renamed_data.dart`), which is deleted with the launcher.

Server and host:
7. The Python package becomes `daylex_server`.
8. Units become `daylex-*`. Paths become `/opt/daylex`, `/etc/daylex`, `/srv/daylex`, `/var/lib/private/daylex(-staging)`,
   `/var/log/private/daylex`, `/var/lib/daylex-eval`. The system user becomes `daylex` (`usermod -l`, same uid 1000,
   no chown), the groups `daylex-workers` and `daylex-watchdog`. The sysctl file is `90-daylex.conf`.
9. One script, `deploy/rename-host.sh` (`check BUNDLE`, `run BUNDLE`, `REHEARSAL=1 run BUNDLE`, `rollback`):
   - Preflight: the bundle's `daylex_server` must equal the live `paperagent_server` under the name map, byte for byte.
   - 13 steps (record, stop, dirs, config, venvs, code, programs, units, caddy, accounts, links, archives, start).
     Each is written to the journal `/var/backups/daylex-rename` before it starts and undone last-first; any error
     rolls back on its own.
   - A fingerprint of the host (paths, modes, owners, units, accounts) is taken first and compared after a rollback.
   - Done when: the stable /health fields equal those before, the public status says maintenance, the three update
     manifests and the admin console answer, and every unit that ran runs.
10. The generated Dart headers name `src/server/scripts/gen_dart.py` and `daylex_server/…` (the open gen_dart item).

## Alternatives
- Keep the old executable name. Rejected: it shows in Task Manager and in the install folder.
- Copy `Daylex.exe` as `paper_agent.exe`. Rejected: the old shortcut would run a process named paper_agent.
- A forced reinstall. Rejected: it means action from the lawyer.
- Copy the data instead of renaming it. Rejected: it doubles 100s of MB, and a cut copy looks like the work. A rename is
  atomic on one volume.
- Keep the bundle id. Rejected: it is a part that says paperAgent.
- Linux: keep the data in `~/.local/share/daylex` beside `app/`, merging the old folder into it entry by entry.
  Rejected: data and binaries in one folder, and a merge is not one atomic rename.

## Decision
Proposal 1-10. `src/reports/` keeps its historical records as they are: they are history, not a part anyone runs.

## The host, as run (21-11)
- Two rehearsals on the production host, each a full run then the way back. The first found the backup checksum
  sidecars back at 0644 (a `sed` into a new file takes the umask); fixed in ea28113. The second rolled back to an
  identical fingerprint. The real run passed every check; from a PC: status, the three manifests, the archives at
  their sizes, admin 200.
- DynamicUser state needs no chown: on disk it is idmapped as nobody. The llama and voice binaries find their
  libraries by `$ORIGIN` (patchelf on the host, `CMAKE_BUILD_RPATH_USE_ORIGIN` in `bootstrap.sh`), not by
  `LD_LIBRARY_PATH=/opt/paperagent/bin`. The VM timers needed only the rename.
- Backups are `daylex-*.tar.gz`. An archive from before 21-11 restores at `/` with
  `tar --transform 's/paperagent/daylex/g'`; its env files still say paperagent.
- History, contents unchanged: `/etc/daylex/*.pre-*` and `*.before-*`, `/opt/daylex/{api-backups,benchmarks,
  operations,experiments}`, admin staging copies, ingestion records, `/etc/caddy/admin-boundary-*`, `/tmp` scratch
  copies (gone at reboot).
- By hand after the run: the header of `access-keys.tsv` (the one `daylex_server.access` writes) and two SSH key
  comments (same fingerprints).
- Open: the eval instance (transient, port 8797) is staged again as `daylex-eval` with the next code under test; its
  state dir needs a chown to the new dynamic uid. The journal and the script go after a week (≥ 28-11).

## The app update, as run in the VMs (21-11)
Each VM ran 2901's own updater script (verbatim from 816c721) on the new build's archive, over data the 2901 app made.
- Windows 11: data and the browser's Cookies and localStorage byte-identical in `%APPDATA%\Daylex`; Start-menu,
  desktop and taskbar shortcuts and the uninstall icon point at `Daylex.exe`; «Novità», theme, the portal login and
  a legacy document (cover as editable blocks) kept; window title «Daylex». First start 27 s (Defender's cloud
  lookup of the unsigned new executables, under the splash), later starts 1.2 s; Authenticode signing removes it.
- Ubuntu (Wayland): the first run found the folder collision of proposal 3. After the fix: `paperagent` moved to
  `it.daylex.desktop` byte for byte, `migration.log` written, the menu entry starts `daylex`, the chat and the
  theme on screen.
- macOS: not run on a Mac; CI unit tests cover the moves.
- Root repo: `check.py`'s tripwire refuses any PaperAgent name in a live file (one pattern, `paper_?agent`); its one
  known file is `deploy/rename-host.sh`, until 28-11.

## Consequences
- The launcher and `renamed_data.dart` stay until the status heartbeat shows no build ≤ 2901.
- WebKit login migration on a real Mac stays unverified.
- Operators: new unit names (`journalctl -u daylex-api`) and paths. The host's backup pull (`daylex.ps1`) and
  `deploy-server.py` change with it.
- The grammar engine exits 143 on SIGTERM, so each stop marks it failed (before the rename too):
  `SuccessExitStatus=143` belongs in its unit.
