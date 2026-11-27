"""Exercise secondary-editor selection and clause continuity through the public API with synthetic documents."""
import asyncio
import re
from copy import deepcopy
from uuid import uuid4

from daylex_server import client as agent
from daylex_server.docsim import DocSim
from daylex_server.tools import APP_FEATURES, MUTATING
from evals import harness


def page(title, text):
    return {"title": title, "blocks": [{"type": "paragraph", "text": text}]}


async def template_readback(http, mode):
    clause = "Rimane ferma la clausola sul finanziamento."
    source = f"Parte venditrice: [nome]. Immobile: [indirizzo]. {clause}"
    doc = DocSim({"id": "synthetic-contract", "pages": [page("Compravendita", source)]})
    before = deepcopy(doc.doc)

    def execute(name, args):
        if mode == "ack-without-write" and name == "replace_text":
            return {"ok": True, "summary": "Operazione confermata dal client sintetico."}
        result = doc.execute(name, args)
        if mode == "different-document" and name == "read_document" and result.get("ok"):
            result = deepcopy(result)
            result["data"]["id"] = "synthetic-other"
        return result

    req = agent.body(uuid4().hex, "Metti dati manichino al momento.", doc.doc, app=APP_FEATURES)
    reply = await agent.run(http, req, execute)
    paragraphs = doc.blocks("paragraph")
    text = paragraphs[0].get("text", "") if paragraphs else ""
    expected = deepcopy(before)
    expected["pages"][0]["blocks"][0]["text"] = text
    filled = (doc.doc == expected and
              re.fullmatch(r"Parte venditrice: ([^\[\]]+)\. Immobile: ([^\[\]]+)\. " + re.escape(clause), text))
    tool_names = [t.name for t in reply.tools]
    checks = {"http": reply.status_code == 200, "originalTarget": doc.created == 0 and doc.doc["id"] == before["id"],
              "contents": doc.doc == before if mode == "ack-without-write" else bool(filled),
              "readAfterWrites": "replace_text" in tool_names and tool_names[-1] == "read_document",
              "terminal": bool(reply.timeline) and reply.timeline[-1][1]["type"] == (
                  "done" if mode == "filled" else "error")}
    return {"case": f"template-{mode}", "checks": checks, "trace": harness.reply_record(reply)}


async def evaluate(url, token_file):
    results = []
    async with agent.connect(url, token_file) as http:
        for secondary in (False, True):
            doc = DocSim({"pages": [page("Note", "Prima (alfa) dopo (beta)."), page("Seguito", "Controllare (gamma).")]})
            expected = deepcopy(doc.doc)
            if secondary:
                for p in expected["pages"]:
                    text = p["blocks"][0]["text"]
                    p["blocks"][0]["text"] = text.replace("(", "==__(").replace(")", ")__==")
            request = agent.body(uuid4().hex, "Evidenzia e sottolinea tutti gli appunti tra parentesi nel documento secondario.",
                                 doc.doc, app=APP_FEATURES)
            request["secondaryEditor"] = secondary
            reply = await agent.run(http, request, doc.execute)
            checks = {"exactDocument": doc.doc == expected, "http": reply.status_code == 200,
                      "reportedOutcome": bool(reply.errors) != secondary,
                      "confirmedWrites": any(t.name in MUTATING and t.result.get("ok") for t in reply.tools) == secondary}
            results.append({"case": "secondary-open" if secondary else "secondary-closed", "checks": checks,
                            "trace": harness.reply_record(reply)})

        doc = DocSim({"pages": [page("Art. 120", "La consegna avviene il 9 marzo."),
                               *[page(f"Allegato {n}", "Premessa di prova. " * 75) for n in range(16)],
                               page("Art. 12", "La consegna avviene il 18 giugno.")]})
        before = deepcopy(doc.doc)
        history = [{"role": role, "text": phrase} for _ in range(8) for role, phrase in (
            ("user", "Che data prevede l'art. 120?"), ("assistant", "L'art. 120 indica il 9 marzo."))]
        request = agent.body(uuid4().hex, "Ora quale giorno di consegna prevede l’art. 12 del contratto aperto? "
                             "Scrivi soltanto la data.", doc.doc, app=APP_FEATURES, history=history)
        reply = await agent.run(http, request, doc.execute)
        answer = reply.answer.casefold()
        checks = {"http": reply.status_code == 200, "completed": not reply.errors and any(
                  e["type"] == "done" for _, e in reply.timeline), "unchanged": doc.doc == before,
                  "correctClause": any(value in answer for value in ("18 giugno", "18/06")),
                  "noPreviousDate": "marzo" not in answer and "9/03" not in answer}
        results.append({"case": "clause-after-history", "checks": checks, "trace": harness.reply_record(reply)})

        doc = DocSim({"pages": [page("Verbale", "Il sopralluogo è fissato al 21 giugno.")]})
        original = doc.doc
        before = deepcopy(original)
        request = agent.body(uuid4().hex, "Non modificare l’originale. Crea una nota separata con il giorno del sopralluogo.",
                             doc.doc, app=APP_FEATURES)
        reply = await agent.run(http, request, doc.execute)
        checks = {"completed": reply.status_code == 200 and not reply.errors and any(
                  e["type"] == "done" for _, e in reply.timeline), "originalUnchanged": original == before,
                  "separateDocument": doc.created == 1 and doc.doc is not original,
                  "correctDate": doc.created == 1 and bool(re.search(r"\b21(?:\s+giugno|[./-]0?6)\b", doc.text(), re.IGNORECASE))}
        results.append({"case": "note-with-protected-original", "checks": checks, "trace": harness.reply_record(reply)})
        for mode in ("filled", "ack-without-write", "different-document"):
            results.append(await template_readback(http, mode))
    return results


if __name__ == "__main__":
    options = harness.parser(repeat=False).parse_args()
    results = asyncio.run(evaluate(options.url, options.token_file))
    harness.save_run("editor-scope", 1, results)
    passed = sum(all(row["checks"].values()) for row in results)
    for row in results:
        print(row["case"], row["checks"])
    raise SystemExit(agent.verdict(passed, len(results)))
