"""The style of rfc/055: set_style, set_header_footer and format_block, offered only to an app that declares it
styles its documents (`documentStyle`). An app before rfc/055 is offered the tools it always was, in the same order, so
its runs share the prompt cache they had; a call to a style tool in its run is refused before it reaches the app."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from test_runs import DOC, ScriptedModel, _run, _settings

from daylex_server import client, tools
from daylex_server.agent.admission import Admission
from daylex_server.agent.checks import text_of, walk_text
from daylex_server.agent.context import SYSTEM_PROMPT, _strip
from daylex_server.agent.gates import GateCall, Kind, first_refusal
from daylex_server.agent.runstate import Plan, RunState
from daylex_server.casefile.fascicolo import Store
from daylex_server.docsim import DocSim
from daylex_server.legal.library import Library
from daylex_server.protocol import RunRequest

STYLE_TOOLS = {"set_style", "set_header_footer", "format_block"}
ALL = frozenset(tools.APP_FEATURES)


def _names(offered: list[dict]) -> list[str]:
    return [t["function"]["name"] for t in offered]


def test_an_app_before_rfc055_is_offered_what_it_was_and_a_styling_app_the_style_tools_after_it() -> None:
    before = tools.offered(False)
    assert before is tools.LLM_TOOLS and not STYLE_TOOLS & set(_names(before))
    styling = tools.offered(False, None, ALL)
    assert styling[:len(before)] == before, "the tools of every app are a shared prefix"
    assert set(_names(styling)) - set(_names(before)) == STYLE_TOOLS
    assert tools.offered(True, None, ALL) is tools.READ_LLM_TOOLS
    assert all(name in tools.capability_catalog() for name in STYLE_TOOLS)


def test_the_request_says_whether_its_app_styles_its_documents() -> None:
    old = client.body("s", "metti in grassetto il titolo")
    new = client.body("s", "metti in grassetto il titolo", app=tools.APP_FEATURES)
    assert tools.app_features(old) == frozenset() and "documentStyle" not in old
    assert tools.app_features(new) == ALL
    assert RunRequest.model_validate(new).documentStyle == 1
    assert RunRequest.model_validate(old).documentStyle == 0


def test_a_request_is_counted_with_the_tools_its_run_is_offered(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    admission = Admission(settings, ScriptedModel([]), Library(settings.legal_db), Store(settings.fascicoli_dir),  # type: ignore[arg-type]
                          today=lambda: "06/10/2026")
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": "Metti in grassetto il titolo."}]
    before, styling = (asyncio.run(admission.count(messages, app)) for app in (frozenset(), ALL))
    extra = len(json.dumps(tools.offered(False, None, ALL))) - len(json.dumps(tools.LLM_TOOLS))
    assert styling > before + extra // 4, "a styling app's run carries its style tools"
    assert asyncio.run(admission.count(messages, frozenset())) == before, "an app before rfc/055 keeps its budget"


def test_a_style_call_reaches_a_styling_app(tmp_path: Path) -> None:
    call = ("format_block", {"page": 1, "block": 2, "style": {"bold": True}})
    events, log, model = _run(tmp_path, "Metti in grassetto l'importo.", [("tools", [call])], DOC,
                              features=tuple(tools.APP_FEATURES))
    assert STYLE_TOOLS <= model.tools[0]
    sent = [e for e in events if e["type"] == "tool_call"]
    assert [(e["name"], e["arguments"]) for e in sent] == [call]
    assert not log.get("refused")


def test_a_style_call_in_the_run_of_an_app_before_rfc055_is_refused_before_the_app_sees_it(tmp_path: Path) -> None:
    call = ("format_block", {"page": 1, "block": 2, "style": {"bold": True}})
    events, log, model = _run(tmp_path, "Metti in grassetto l'importo.", [("tools", [call])], DOC)
    assert not STYLE_TOOLS & model.tools[0]
    assert not [e for e in events if e["type"] == "tool_call"]
    assert log["refused"] == {Kind.UNKNOWN_TOOL: 1}


def test_a_style_is_not_text_the_checks_read() -> None:
    block = {"type": "paragraph", "text": "Il credito è di 18.450,00 €.", "style": {"color": "#334155", "size": 12}}
    theme = {"brandName": "Studio Neri", "styles": {"body": {"font": "times", "size": 13}},
             "header": {"left": "{studio}", "style": {"size": 9}}}
    assert text_of(block) == "Il credito è di 18.450,00 €."
    assert "334155" not in text_of(theme) and "13" not in text_of(theme)
    assert "{studio}" in text_of(theme), "a header's texts are the document's"
    upper = walk_text({"pages": [{"blocks": [block]}]}, lambda v: v.upper() if isinstance(v, str) else v)
    assert upper["pages"][0]["blocks"][0]["style"] == block["style"]


def test_the_model_reads_an_image_with_its_style_and_a_logo_without_its_bytes() -> None:
    image = {"id": "i", "type": "image", "data": "iVBORw0KGgo=", "caption": "Planimetria", "height": 120,
             "style": {"align": "center"}}
    logo = {"data": "iVBORw0KGgo=", "height": 30, "align": "left"}
    stripped = _strip({"theme": {"firstHeader": {"center": "Studio", "logo": logo}}, "blocks": [image]})
    assert stripped["blocks"] == [{"type": "image", "caption": "Planimetria", "height": 120,
                                   "style": {"align": "center"}}]
    assert stripped["theme"]["firstHeader"]["logo"] == {"height": 30, "align": "left"}


def test_the_prompt_offers_no_layout_that_draws_a_look_of_its_own() -> None:
    assert "premium" not in SYSTEM_PROMPT
    assert "- Layout: cover (frontespizio), standard, twoColumn." in SYSTEM_PROMPT


def _schema(tool: str, *path: str) -> dict:
    node = next(t for t in tools.APP_TOOLS if t["name"] == tool)["parameters"]
    for key in path:
        node = node["properties"][key]
    return node


def test_a_style_and_the_page_take_their_fields_in_the_order_the_lawyer_names_them() -> None:
    # llama-server's grammar writes declared properties only in their declared order: with the fields declared, the
    # model asked for "centrato e in grassetto" wrote align and could no longer write bold.
    for (tool, key), fields in ((("format_block", "style"), tools.STYLE_FIELDS),
                                (("set_style", "page"), tools.PAGE_FIELDS)):
        described = _schema(tool, key)
        assert "properties" not in described, (tool, key)
        text = described["description"]
        assert all(f"{name}:" in text or f"{name}," in text for name in fields), (tool, key)
        assert all("|".join(spec["enum"]) in text for spec in fields.values() if "enum" in spec), (tool, key)
    assert all(side in _schema("set_style", "page")["description"] for side in tools.MARGIN_SIDES)
    sim = DocSim(DOC)
    for name, arguments in (("format_block", {"page": 1, "block": 2, "style": {"align": "right", "italic": True}}),
                            ("set_style", {"page": {"footer": 1, "margins": {"right": 2, "left": 3},
                                                    "orientation": "landscape"}})):
        assert sim.execute(name, arguments)["ok"], (name, arguments)
    assert sim.doc["theme"]["page"] == {"orientation": "landscape", "margins": {"right": 2.0, "left": 3.0},
                                        "footer": 1.0}
    refused = sim.execute("set_style", {"page": {"margins": {"laterali": 3}}})
    assert not refused["ok"] and "top, right, bottom, left" in refused["summary"]


def test_a_header_or_footer_call_that_would_not_show_what_was_asked_is_refused() -> None:
    """run_evals carta_intestata (fix10): the letterhead sent to `header` with reset (the app reset it and dropped the
    text), the first page reset, and «pag. {pagina} di 3» for «pag. 1 di 3»: no letterhead, and a total that is
    wrong as soon as the document has another page."""
    asked = ("Metti la carta intestata dello studio solo sulla prima pagina: Studio Legale Bianchi, Via Larga 8, "
             "20122 Milano, PEC giulia.bianchi@milano.pecavvocati.it, tel. 02 7654321. In fondo a ogni pagina, a "
             "destra, il numero di pagina nel formato «pag. 1 di 3».")
    letterhead = "Studio Legale Bianchi\nVia Larga 8, 20122 Milano"

    def gate(args: dict, request: str = asked) -> str | None:
        plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt=request,
                    request=request, document=DOC)
        state = RunState(messages=[], calls=[])
        refused = asyncio.run(first_refusal(GateCall(plan, state, "set_header_footer", args, [], None, None)))  # type: ignore[arg-type]
        assert refused is None or refused.kind == Kind.REGION
        return None if refused is None else refused.message

    reset = gate({"region": "firstHeader", "center": letterhead, "reset": True})
    assert reset is not None and "senza reset" in reset
    assert "senza remove" in gate({"region": "footer", "right": "{pagina}", "remove": True})  # type: ignore[operator]
    assert gate({"region": "firstHeader", "reset": True}) is None
    assert gate({"region": "firstFooter", "remove": True}) is None
    total = gate({"region": "footer", "right": "pag. {pagina} di 3", "left": ""})
    assert total is not None and '"pag. {pagina} di {pagine}"' in total
    everywhere = gate({"region": "header", "center": letterhead})
    assert everywhere is not None and "region firstHeader" in everywhere
    for args in ({"region": "firstHeader", "center": letterhead, "line": True},
                 {"region": "footer", "right": "pag. {pagina} di {pagine}", "left": ""},
                 {"region": "header", "left": "", "center": "", "right": ""}):
        assert gate(args) is None, args
    # The nearest region a «solo sulla prima pagina» names is the one it restricts; told what the other pages show,
    # the request wants both regions.
    both = "Carta intestata solo sulla prima pagina e il numero di pagina in fondo a ogni pagina."
    assert gate({"region": "footer", "right": "{pagina}"}, both) is None
    assert gate({"region": "header", "center": letterhead}, both) is not None
    others = "La carta intestata solo sulla prima pagina; nelle altre pagine il nome dello studio in alto."
    assert gate({"region": "header", "left": "Studio Legale Bianchi"}, others) is None
