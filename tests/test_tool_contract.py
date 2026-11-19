"""The tool contract: one registry, one model of the app's executor, and the shared cases that pin it to the app.

contract/tool_cases.json is the app's test/fixtures/tool_cases.json, written by its own test (tool_contract_test.dart)
against the real executor and copied here, where docsim, the twin the critique and the evals rely on, must pass it;
scripts/gen_dart.py --check holds the two copies equal.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from paperagent_server import tools
from paperagent_server.agent import critique
from paperagent_server.agent.checks import Call
from paperagent_server.agent.renumber import renumbered, shift_blocks
from paperagent_server.docsim import DocSim

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads((ROOT / "contract" / "tool_cases.json").read_text(encoding="utf-8"))


def outline(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """The document as the contract compares it: no ids, dates or images (as the Dart test)."""
    if doc is None:
        return None

    def strip(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: strip(v) for k, v in value.items() if k not in ("id", "data")}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value

    meta = doc.get("metadata") or {}
    return {"metadata": {k: meta.get(k) for k in ("title", "subtitle", "client", "author", "status")},
            "theme": doc.get("theme"), "pages": strip(doc.get("pages"))}


@pytest.mark.parametrize("case", CONTRACT["cases"], ids=[c["name"] for c in CONTRACT["cases"]])
def test_docsim_does_what_the_app_does(case: dict[str, Any]) -> None:
    document = CONTRACT["documents"].get(case["document"]) if case["document"] else None
    sim = DocSim(document)
    before = copy.deepcopy(outline(sim.doc))
    result = sim.execute(case["call"]["name"], case["call"]["arguments"])
    assert {k: v for k, v in result.items() if k in ("ok", "summary", "focusPage")} == case["result"]
    after = outline(sim.doc)
    assert (None if after == before else after) == case.get("after")


def test_every_document_tool_has_a_case() -> None:
    covered = {c["call"]["name"] for c in CONTRACT["cases"]}
    missing = {t.name for t in tools.TOOLS if t.runs_on == "app"} - covered - set(tools.WHATSAPP_TOOLS) - {"export_pdf"}
    assert not missing


def test_whatsapp_tools_are_client_only_and_do_not_edit_documents() -> None:
    assert tools.WHATSAPP_TOOLS == {"whatsapp_status", "whatsapp_find_contact", "whatsapp_send_message"}
    assert all(tools.BY_NAME[name].runs_on == "app" and tools.BY_NAME[name].edits is None
               for name in tools.WHATSAPP_TOOLS)


def test_derived_sets_nest() -> None:
    assert tools.WRITES_CONTENT <= tools.WRITES_TEXT <= tools.MUTATING
    assert tools.EDITS_OPEN == tools.MUTATING - {"create_document"}
    assert tools.INSERTS_BLOCK | tools.REMOVES_BLOCK <= tools.RENUMBERS_BLOCKS
    assert not tools.MUTATING & tools.SERVER_TOOLS
    assert tools.ATTACHMENT_TOOLS <= tools.SERVER_TOOLS | tools.SERIES_TOOLS
    # A series runs on the server as calls of an app tool, recorded as those calls: it never reaches the app as itself.
    assert not tools.SERIES_TOOLS & (tools.SERVER_TOOLS | tools.MUTATING | {t["name"] for t in tools.APP_TOOLS})


# Bug 10: an insert earlier in the same message shifts the block a later update_block names, whatever tool inserted.
@pytest.mark.parametrize("insert", sorted(tools.INSERTS_BLOCK))
def test_every_insert_shifts_later_blocks(insert: str) -> None:
    earlier = [(insert, {"page": 2, "position": 1})]
    shifted = shift_blocks("update_block", {"page": 2, "block": 2, "content": {}}, earlier)
    assert shifted is not None and shifted[0]["block"] == 3
    assert renumbered(insert, {"page": 2, "position": 1}) is not None


def test_a_removal_shifts_later_blocks_up() -> None:
    shifted = shift_blocks("update_block", {"page": 2, "block": 3}, [("remove_block", {"page": 2, "block": 1})])
    assert shifted is not None and shifted[0]["block"] == 2


# Bug 9: the critique replays a run's calls by the app's rules, images and one-page letters included.
def test_the_critique_replays_calls_as_the_app_applies_them() -> None:
    letter = CONTRACT["documents"]["lettera"]
    calls = [
        Call("add_image", {"page": 1, "attachment": "firma.png", "position": 1}, {"ok": True}),
        Call("update_block", {"page": 3, "block": 3, "content": {"type": "paragraph", "text": "Cordiali saluti."}},
             {"ok": True}),
        Call("remove_block", {"page": 1, "block": 9}, {"ok": False}),  # refused by the app: changes nothing
    ]
    located = critique.located(critique.apply(letter, calls))
    # The image (no text) became block 1, so block 3 was the old block 2; the wrong page 3 was the letter's only one.
    assert located == [(1, 2, "Egregio signor Bianchi,"), (1, 3, "Cordiali saluti."), (1, 4, "Distinti saluti.")]
