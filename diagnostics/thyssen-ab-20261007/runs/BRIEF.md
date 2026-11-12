# Diagnostic brief — PaperAgent A/B case study (READ-ONLY analysis)

HARD RULES: do NOT modify, create or delete any file in the project. Do NOT run fixes. Do NOT read or list any `.sinapsi/`
directory. You may read code, grep, and run read-only commands. Report evidence as `file:line` + function name.
Classify every finding as ACCERTATO (proved by code + case data), PROBABILE (code makes it likely, not proved), IPOTESI.
Never blame "the LLM" by default: look for the code path that feeds, shapes, accepts or fails to catch the error.

## System
- Server (Python, FastAPI, Qwen3-14B via llama.cpp, 8 slots x 16k ctx): `C:\Users\Patrick\Downloads\Daylex\paper_agent_server\paperagent_server\`
  (runs.py façade → runstate, admission, scheduler, gates, dispatch, hooks, pipeline, anchors, renumber; fascicolo.py = per-chat
  case file with OCR/PDF text, cards, passages; precedents.py/matrix.py = "matrice di sentenza"; critique.py, support.py,
  checks.py, docsim.py = verification; playbooks.py = guides/reviewers; analysis.py = case_analysis card; context.py;
  outline.py; tools.py; legal/ = norms library + router).
- App (Flutter): `C:\Users\Patrick\Downloads\Daylex\paper_agent\lib\` — features/agent (agent_controller, tool_runner,
  turn_tracker, run_stream), features/document (document_tools.dart applies ops, render/pdf_renderer.dart exports PDF).

## The case (same prompt + same 136-page PDF run 3 times: A 2026-10-05, B 2026-10-06, C 2026-10-07)
Exports (readable): `C:\Users\Patrick\AppData\Local\Temp\claude\c--Users-Patrick-Downloads-Daylex\9b53e0c8-fa3d-45fd-abb1-850e60249cd9\scratchpad\ab\`
`A_1005_chat.txt`, `B_1006_chat.txt`, `C_1007_chat.txt` (messages newest first, with tool args and card data) and `*_doc.json`.

Prompt: parte civile in a NEW trial; defence will invoke Cass. SU 38343/2014 (ThyssenKrupp, attached as the only file
`cass_pen_18_09_14.pdf`, 136 pp.) to exclude the aggravante art. 437 co. 2 c.p. Asks: find the passage where the Court
excludes causation between the omitted fire system and the aggravating events; explain the logical/legal inconsistency vs
the finding of dolo of the omission; write a "memoria strategica" (max 4 pages) on how to build the counterfactual proof in
the new trial. Every statement must cite the judgment's page. (Prompt text ends truncated: "...senza segnalarle come".)

What the judgment actually says (per the user's expert review): pp. 64-65 — SU find the merit court's causal link
"vulnerable": the merit court assumed in the abstract 1 year to install the system; SU use the real Terni timing (system
completed mid-2009) and conclude it would not have been ready by Dec 2007, so the specific causal link required by co. 2 is
missing; also the charge concerned the dolose omission of an ISOLATED cautela (automatic system), so other culpable
omissions cannot be added to the causal link. EUR 800,000 = confisca ex art. 19 d.lgs. 231/2001 / the budget earmarked for
the fire system — NOT damages.

Observed failures:
- A1 (run A, turn 1): document framed as an IMPUGNAZIONE of the SU judgment ("Il presente atto si pone come impugnazione
  della sentenza (doc. 1)"; "Voglia l'Ill.mo Tribunale dichiarare l'annullamento della sentenza"), invented "Roma, 05/10/2026",
  same paragraph repeated 3-4 times in one block, "(doc. 1) e (doc. 1)" instead of page cites, EUR 800,000 as "risarcimento
  ... come indicato nella sentenza".
- A2: inverts the Court: says the Court "erroneamente ritenuto che l'omissione non fosse un atto isolato" (the opposite).
- A3 (turn "finisci il lavoro e correggi gli errori"): NO tool call at all, yet the reply says errors were corrected and
  repetitions removed. Turn "ricontrolla": one update_block that only changes "come indicato nella sentenza" → "come
  stabilito nel fascicolo allegato", reply says other blocks were "già corretti". Next turn: replaces amount with
  "[importo]" but the conclusions still ask the Tribunale to annul the SU judgment.
- A4 (follow-up "sicuro che hai fatto il massimo...cercato collegamenti reali?"): case_analysis card sets
  client = "E.H. e altri imputati", opponent = "la Procura o il giudice di merito" (user is PARTE CIVILE); links call
  isolated facts "condotta dolosa".
- B: single create_document, no matrix; says the relevant passage is "pagina 8, dove la Corte esclude che il reato di
  incendio doloso di cui all'art. 449 c.p. sia assorbito" (449 is colposo; wrong passage); norms card cites "p. 4/p. 5 del
  fascicolo"; reply: "4 non verificabile automaticamente, 5 tesi di chi scrive". Review tab: 0 turns recorded.
- C (latest): progress shows "Ho ridotto il contesto più vecchio per farlo entrare" right at turn 1; matrix built reading
  only pp. 1, 29-30, 57, 64, 75, 79, 83, 136 of 136 (p. 65 not read); "46 voci verificate". Matrix errors: puts party
  arguments under "Fatti accertati" ("La Corte di merito ha mancato di trarre le necessarie inferenze..." p.30);
  "Che cosa decide: La Corte esclude il nesso causale..." with merit court and SU conflated; "Corte di merito: l'omissione
  non ha causato gli eventi... installazione non prevedibile entro un anno" (inverted: the merit court AFFIRMED causation
  assuming 1 year); ricorrente's thesis inverted. Document text then contains internal notes leaked from verification
  feedback: "I dati che mancano sono Febbraio 2007 e Settembre 2007." / "I dati che mancano sono il 2007, il 2009 e la
  città di Terni." The same sentence about "esclude il nesso causale" repeated across pages; strategy page generic
  ("testimonianza di esperti, documentazione tecnica" x2). Final reply: "Mi fermo qui: il contesto è pieno", and a
  "Contraddizione tra pagina 2, blocco 1 e pagina 3, blocco 1" reported but left in the document; claim check says
  "7 nel testo della sentenza" (all passed) although the attributions are wrong.
