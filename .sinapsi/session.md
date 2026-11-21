# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (198 lines, ~4581 tokens) to archive/session-0023.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0023.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-20T22:41 -->
## 2026-11-20T22:41 — rfc/051 W1: every PDF the client renders, preview included, is PDF/A-1b; veraPDF 1b passes 129/129 rules on 8 samples; local, NOT committed

Goal: make every PDF the Daylex app exports PDF/A-1b (PCT, PAT and PTT accept it), verified by veraPDF flavour 1b, with the preview and the export staying one PDF.
Where: client worktree <scratchpad>\client, branch security-client-20261120; touched only render/, assets/icc, the pubspec asset entry and tests.
Changed:
- render/pdfa.dart (new): newPdfaDocument is the one place a pw.Document is made; header 1.4 with a plain xref (no object or xref streams), catalog /Version removed, Info and XMP written from one set of values (part 1, level B), GTS_PDFA1 output intent with sRGB2014.icc, OpaqueImage flattens alpha on white and re-encodes CMYK JPEG as RGB.
- render/pdf_renderer.dart: PdfFontSet.colorProfile (loaded from assets/icc), render() uses newPdfaDocument, images go through OpaqueImage.
- assets/icc/sRGB2014.icc (ICC registry, unchanged, SHA-256 384b832d...) and LICENSE.txt ("without restriction"); pubspec asset line.
- test/pdfa_test.dart (19 tests, one writes the samples when PDFA_SAMPLES_DIR is set), test/pdfa_samples.dart, 4 small image fixtures.
Public pdf API only: analyze.py makes implementation_imports fatal, so unexported types are reached by subclassing PdfInfo and PdfMetadata and by dynamic access; a package upgrade that breaks them fails the tests loudly (StateError on an unknown date format).
Verified:
- veraPDF 1.30.4 --flavour 1b: 8 samples COMPLIANT, 129 passed, 0 failed (every-block, accents-symbols, long-20-pages, untitled, portrait-and-landscape, three large-image files). The pre-change output failed 11 rules.
- pdfa_test.dart: 19 pass; run against the pre-change renderer 14 fail (the font test passes there too: the package already embeds fonts).
- Existing PDF tests pass (renderer, failure, page_fit, agent_page_fit, italian_pdf_review, web_compatibility).
- analyze.py: no issues. test.sh: 405 passed, 4 skipped, 1 failed: add_files_test (maxAttachmentBytes), attachment_files.dart edited by someone else, not PDF code.
- Text extraction identical to the pre-change PDFs on all 4 samples (PyMuPDF).
Cost, 20 pages of text, interleaved, three runs: median 35.8/47.0/38.7 ms before, 29.0/37.6/33.2 ms after; file 58,639 to 64,137 bytes. With small images +4.5 to +6 ms. 20 pages of 1600x1000 PNG: 3021 to 2850 ms (the package's PNG decode dominates, already so), 1.36 to 0.84 MB. JPEG 20 pages: 39 to 37 ms.
Open: not committed; the renderer only makes portrait A4 (landscape is covered through newPdfaDocument); emoji and CJK have no glyph in Inter, as before; a CMYK JPEG comes out 1 px smaller and re-encoded.

<!-- sinapsi:entry 2026-11-21T02:30 -->
## 2026-11-21T02:30 — rfc/051 implemented locally (read everything, chunked uploads to 2 GiB/50,000 pages, app writes 9 formats + PDF/A-1b) and measured with evals: 50/52 vs baseline 43/52; production in maintenance until 23-11 09:30; NOT committed

Goal: carry out the rfc/051 decisions the user accepted on 20-11 (writing in the app, PDF/A-1b, validators, R2 dependencies, global caps only, files beyond 10,000 pages, the court rules), then measure with evals before any release. On 21-11 the user also asked for maintenance until Monday 09:30.
What changed, all local and uncommitted in the session scratchpad worktrees:
- Server (security-server-20261120): 36 files modified and 4 new (casefile/guard, formats, mail, markup).
  - R0 sniffing and ZIP/XML guards; R1 and R2 readers; chunked uploads.
  - kit/limits: 2 GiB per file, 64 MiB inline, 8 MiB per chunk; MAX_PAGES 50,000; BodyBudget; per-page source route.
  - export_file(format) with tools.EXPORT_FORMATS and the format gate.
- Client (security-client-20261120): features/document/export with docx/odt/rtf/txt/md/html/xlsx/ods/csv writers, PDF/A-1b, chunked upload, attachable types generated.
- Fixes found by the evals:
  - document_review protects legal Latin and abbreviations only inside the whole expression. «pro tempore» and «sig.ra» blocked every export, in production too since 04-11.
  - New gates.Kind.EXPORTED, an IDLE refusal: the same export is refused while nothing has modified the document.
  - capability._MISSING_OPERATIONS covers whatsapp/sms/telegram, so a WhatsApp request stops at intake.
- Each fix has a test that fails without it (test_document_review, test_export_file, test_tool_contract).
Verified:
- server pytest: 1262 passed, 22 skipped; ruff clean; eol.py ok;
- client: 520 passed, 5 skipped (last full run, earlier on 21-11).
Evals on staging, candidate 8bb19a03eb91 (8798) against production code ed3ca33f5bbd (8797):
- 50/52 perfect and 414/420 checks, against 43/52 and 387/420;
- shared scenarios only: 46/48 and 388/394, against 43/48 and 373/394;
- the new export scenarios: 8/8; intent_stress runtime and holdout: 0 wrong admissions or stops on both sides.
- parere_caparra probe, 6 runs per side: baseline 1/6 stuck, candidate 0/6. Overall 1/8 against 2/10: pre-existing noise, not a regression.
Maintenance:
- PUT /v1/admin/maintenance on production;
- daylex-maintenance-end.timer (OnCalendar 2026-11-23 09:30 Europe/Rome) turns it off and then disables itself.
rfc/051 updated: the exported gate, legal Latin, the eval measurement. The Proposal section was compressed to stay under its target.
Cleanup:
- the candidate unit paperagent-eval-formats is stopped and /tmp/daylex-formats-eval/token.env deleted;
- the rest of /tmp/daylex-formats-eval stays (eval reports).
Open: commit and push, server release (with LibreOffice on the host) and app release, all awaiting the user's OK.

<!-- sinapsi:entry 2026-11-21T03:52 -->
## 2026-11-21T03:52 — Released with the user's OK: server 35e14f3604b3 (rfc/051) with LibreOffice on the host, app v0.1.0-b2501 on Windows/macOS/Linux, root src/client = client main a0e66f8; production still in maintenance until Mon 23-11 09:30

Goal: the user's explicit OK, with any terminal command, for three steps: commit and push, the server release (LibreOffice on the host), the app release plus the root subtree pull.
Server: fafc97d on security-server-20261120, merged into root src/server as b36058d.
- The first staging candidate was patched file by file. Its SOURCE_SHA was 8bb19a03eb91, not the commit's 35e14f3604b3, and only hashing the release bundle caught it.
- I re-staged from `git archive` and re-ran the full eval: 48/52 and 398/420.
- On the shared scenarios: 44/48 and 372/394, against the production baseline's 43/48 and 373/394. First-call prompt sizes were identical, so the gap from the earlier 50/52 is draw noise. Lesson written.
Host: LibreOffice 26.2.6 nogui, olefile and pillow-heif installed (deploy/install.sh).
- formats_host_check.py read real doc/xls/ppt/docx/xlsx/pptx/odt/ods/odp/rtf/eml/msg/p7m/zip/heic/html/xml/csv under the production unit's sandbox.
- Rollout at 21-11 03:13:35 UTC: /health source 35e14f3604b3, activeRuns 0; /admin 200; installed files equal the bundle (only admin_dist differs).
Client, PR #2 (3cda614). CI failed twice on leftovers from the WhatsApp removal:
- the macOS build still signed the deleted Node helper (cbf2f0e), then echoed an unset app_archs (5c1b3fa);
- the web test did not serve assets/icc (cbf2f0e copies the whole assets folder).
release-notes.md still held b2001's list, which every updated computer had already shown, so I rewrote it in 05f53a7: 6 lines, validated by release_notes.read.
Squash merge a0e66f8. Both release workflows (desktop and PWA) succeeded: GitHub release v0.1.0-b2501. The windows, macos and linux manifests at api.daylex.it/updates serve build 2501 with the new notes.
Root: subtree merge a92d913 (git diff HEAD:src/client vs client main is empty). 9b07877 drops the whatsapp_bridge tsconfig line from .gitignore, plus its 36-byte indexer stub.
Verified: root `python check.py` passes: ruff, 1262 passed / 22 skipped, gen_dart --check current against src/client, tripwire 0. CI is green on all five checks.
Memory: rfc/051 Consequences got the release bullet. Lessons got the 21-11 staging lesson and a new section "Appended since 2026-11-21", since the 14-11 section was 1651/1600.
Host scratch: /tmp/daylex-formats-eval rel, p2, base816 and the bundles removed. The reports (p1/evals/out), the logs and base were kept.
Open: the gen_dart header still names paper_agent_server/ (check.py KNOWN); fixing it needs the next client release. Maintenance lifts Monday via the timer.
