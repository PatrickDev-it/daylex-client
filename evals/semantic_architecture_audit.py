"""Reproducible boundary probes against current code; no production policy or customer data changes."""
from __future__ import annotations

import argparse
import ast
import asyncio
import hashlib
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

from paperagent_server.agent import hooks, semantic_audit
from paperagent_server.agent.checks import Call
from paperagent_server.agent.gates import MAX_REVIEWS, REVIEWS, GateCall, first_refusal
from paperagent_server.agent.runstate import Plan, Run, RunMetrics, RunState, Session
from paperagent_server.casefile import analysis
from paperagent_server.casefile.fascicolo import Store
from paperagent_server.casefile.provenance import classify_claim
from paperagent_server.kit.evidence import Evidence, Origin
from paperagent_server.kit.llm import Completion
from paperagent_server.legal.library import Library

ROOT = Path(__file__).resolve().parents[1]


def inventory(app: Path | None = None) -> list[dict]:
    """The server's Python, and the app's Dart when its folder is named: the app is another area."""
    rows = []
    # Named from a fixed base, whatever the folders are called on this machine: paperagent_server/..., app/lib/...
    for base, folder in [(ROOT, ROOT / "paperagent_server"), *([(app.parent, app / "lib")] if app else [])]:
        for path in sorted(folder.rglob("*")):
            if not path.is_file() or path.suffix not in {".py", ".dart"}:
                continue
            content = path.read_text(encoding="utf-8-sig")
            row = {"file": path.relative_to(base).as_posix(), "lines": len(content.splitlines()),
                   "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "review": "static-inventory"}
            if path.suffix == ".py":
                tree = ast.parse(content)
                row["imports"] = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
                row["symbols"] = [{"name": n.name, "start": n.lineno, "end": n.end_lineno}
                                  for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
                row["calls"] = [{"name": ast.unparse(n.func), "line": n.lineno}
                                for n in ast.walk(tree) if isinstance(n, ast.Call)]
            rows.append(row)
    return rows


def run_of(plan: Plan, state: RunState | None = None) -> Run:
    return Run(plan, state or RunState(messages=[]), RunMetrics(), Session("audit"))


class _Judge:
    """Deliberately invalid literal quote, but a syntactically valid model verdict."""
    async def structured(self, *args, **kwargs):
        yield {"type": "json", "data": {"results": [{"index": 0, "label": "entailed",
                                                       "evidence_quote": "QUESTO PASSAGGIO NON ESISTE"}]}}


async def probe() -> dict:
    observations = {}
    with tempfile.TemporaryDirectory(prefix="daylex-semantic-audit-") as directory:
        store = Store(directory)
        store.add("audit", "fattura.txt", "text/plain", b"La fattura risulta insoluta.")
        plan = Plan(session_id="audit", history=[], messages=[], prompt_tokens=0, trimmed=[],
                    prompt="Leggi la fattura.", evidence="La fattura risulta insoluta.",
                    doc_names={1: "fattura.txt"})
        state = RunState(messages=[])
        library = Library(str(Path(directory) / "missing.sqlite"))
        args = {"title": "Nota", "pages": [{"blocks": [{"type": "paragraph",
                 "text": "La fattura risulta insoluta [fattura.txt, p. 999]."}]}]}
        call = GateCall(plan, state, "create_document", args, [], library, store)
        first = await first_refusal(call)
        state.spent[REVIEWS] = MAX_REVIEWS
        after = await first_refusal(call)
        observations["write_after_review_budget"] = {"first": first.kind if first else None,
                                                   "exhausted": after.kind if after else None}

        phases = SimpleNamespace(store=store, library=library,
                                 admission=SimpleNamespace(settings=SimpleNamespace(semantic_audit_mode="off")))
        run = run_of(plan)
        completion = Completion(text="La fattura risulta insoluta [fattura.txt, p. 999].", finish_reason="stop")
        first_events = [event async for event in hooks.follow_up(phases, run, completion)]
        second_events = [event async for event in hooks.follow_up(phases, run, completion)]
        observations["chat_repeated_invalid_reference"] = {
            "firstFollowUps": sum(isinstance(e, hooks.FollowUp) for e in first_events),
            "secondFollowUps": sum(isinstance(e, hooks.FollowUp) for e in second_events),
            "consumedHooks": sorted(run.state.followed_up)}

        examples = ["Il venditore è inadempiente.", "Il preliminare è di compravendita.",
                    "Il pagamento è avvenuto.", "Il danno è risarcibile.",
                    "Ai sensi dell'art. 1385 c.c., è possibile recedere."]
        observations["claim_selection"] = [{"text": t, "origin": classify_claim(t),
                                            "sampled": bool(semantic_audit.sample(t, run_of(plan))[0])} for t in examples]
        long_claim = "La fattura è stata descritta " + ("con riferimento al rapporto commerciale " * 12) + \
            "ma il pagamento non è mai avvenuto."
        sampled, _ = semantic_audit.sample(long_claim, run_of(plan))
        observations["whole_sentence_truncation"] = {"originalChars": len(long_claim),
            "sampleChars": len(sampled[0]), "decisiveTailVisible": "non è mai avvenuto" in sampled[0]}
        consulted = Evidence.of(Origin.CASE_DOCUMENT, "La relazione finale è a pagina diciassette.",
                               document=1, name="perizia.pdf", page=17)
        late_state = RunState(messages=[], consulted=[consulted])
        _, material = semantic_audit.sample("La perizia è definitiva.", run_of(plan, late_state))
        observations["late_consultation_visible_to_judge"] = consulted.text in material
        old_text, new_text = "La fattura è saldata.", "La fattura non è saldata."
        write_state = RunState(messages=[], calls=[
            Call("create_document", {"pages": [{"blocks": [{"type": "paragraph", "text": old_text}]}]}, {"ok": True}),
            Call("replace_text", {"find": old_text, "replace": new_text}, {"ok": True})])
        acts, _ = semantic_audit.sample("Documento preparato.", run_of(plan, write_state))
        observations["audit_current_document"] = {"claims": acts, "obsoleteClaimSampled": old_text in acts}
        quote_run = run_of(plan)
        _ = [event async for event in semantic_audit.observe(_Judge(), quote_run, "La fattura risulta insoluta.")]
        observations["invalid_quote_counting"] = quote_run.metrics.semantic_audit

        pages = [(1, "contratto.txt", 1, "La penale si applica solo se il ritardo supera sessanta giorni."),
                 (2, "lettera.txt", 1, "Il ritardo documentato è di dieci giorni.")]
        data = {"parti": {"assistito": "Persona inventata", "controparte": "Società inventata"},
            "collegamenti": [{"id": "C1", "grado": 1, "titolo": "Penale dovuta", "elementi": [
                {"tipo": "fatto", "doc": n, "pagina": p, "testo": t} for n, _, p, t in pages],
                "ragionamento": "La condizione della penale è soddisfatta e la penale è dovuta.", "effetto": "favorevole"}],
            "strategie": [{"parte": "assistito", "tipo": "attacco", "titolo": "Richiedere il pagamento",
                "mossa": "Chiedere il pagamento di 987.654 € entro il 31/12/2099.", "collegamenti": ["C1"],
                "contromossa": "Nessuna contestazione fondata."}], "norme": []}
        accepted = analysis.validate_analysis(data, pages, "Analizza gli allegati.", None)
        observations["structured_analysis"] = {"linksKept": len(accepted["links"]),
            "reasoning": accepted["links"][0]["reasoning"] if accepted["links"] else "",
            "strategiesKept": accepted["strategies"], "parties": accepted["parties"]}
    return observations


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, help="the client's Flutter app folder, to inventory its Dart too")
    files = inventory(parser.parse_args().app)
    observations = asyncio.run(probe())
    output = ROOT / "evals/out/semantic-architecture-audit.json"
    output.write_text(json.dumps({"files": files, "observations": observations}, ensure_ascii=False, indent=2),
                      encoding="utf-8")
    print(json.dumps({"files": len(files), "lines": sum(row["lines"] for row in files),
                      "pythonFiles": sum(row["file"].endswith(".py") for row in files),
                      "observations": observations}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
