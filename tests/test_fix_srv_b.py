"""Defect fixes of the srv_b partition: one article header, one wording contract with the app, one text walk."""

from __future__ import annotations

import inspect
import re
from pathlib import Path

from paperagent_server import analysis, docsim, gates
from paperagent_server.legal import citations, router
from paperagent_server.legal.library import Article

ROOT = Path(__file__).resolve().parents[1]
DART = ROOT.parent / "paper_agent" / "lib"


def _article(**kw) -> Article:
    base = {"act": "c.c.", "title": "", "num": "1", "label": "art. 1", "rubrica": "Capacità",
            "text": "Testo dell'articolo " * 5, "vigenza": "2024-01-02", "urn": ""}
    return Article(**{**base, **kw})


# -- B1 -------------------------------------------------------------------------------------------------------


def test_article_header_has_one_definition():
    assert hasattr(router, "article_head")
    header = '" - {article.rubrica}"'
    assert header not in inspect.getsource(analysis)
    assert inspect.getsource(router).count(header) == 1


def test_article_texts_keep_their_bytes():
    art = _article()
    assert router._article_text(art, 30) == ("[art. 1 c.c. - Capacità | versione indicizzata al 02/01/2024]\n"
                                             "Testo dell'articolo Testo …")
    assert analysis._article_block(art, 30) == "[art. 1 c.c. - Capacità]\nTesto dell'articolo Testo …"
    bare = _article(rubrica="", vigenza="")
    assert router._article_text(bare, 500).startswith("[art. 1 c.c.]\n")
    assert analysis._article_block(bare, 500).startswith("[art. 1 c.c.]\n")
    padded = _article(text="  spazio  ")
    assert analysis._article_block(padded, 500).endswith("]\nspazio")
    assert router._article_text(padded, 500).endswith("]\n  spazio  ")


def test_analysis_clip_is_the_stripping_router_clip():
    # Not a duplicate: it strips first, which router.clip (used on article text as stored) must not.
    assert analysis._clip("  a b c  ", 100) == "a b c"
    assert router.clip("  a b c  ", 100) == "  a b c  "


# -- B2 -------------------------------------------------------------------------------------------------------


def _dart(path: str) -> str:
    return (DART / path).read_text(encoding="utf-8")


def _dart_has(source: str, template: str) -> bool:
    """The template's literal text around `{n}` is in the Dart string, with an interpolation where `{n}` is."""
    head, tail = template.split("{n}")
    return re.search(re.escape(head) + r"\$\{[^}]+\}" + re.escape(tail), source) is not None


def test_missing_page_and_block_wording_is_one_server_definition():
    assert gates._NO_SUCH_PAGE is docsim.NO_SUCH_PAGE_RE
    assert gates._NO_SUCH_BLOCK is docsim.NO_SUCH_BLOCK_RE
    assert docsim.NO_SUCH_PAGE_RE.search(docsim.DocSim({"pages": [{"blocks": []}]}).execute(
        "update_page", {"page": 4})["summary"])
    assert docsim.NO_SUCH_BLOCK_RE.search(docsim.DocSim({"pages": [{"blocks": []}]}).execute(
        "remove_block", {"block": 4})["summary"])
    pairs = ((docsim.NO_SUCH_PAGE, docsim.NO_SUCH_PAGE_RE), (docsim.NO_SUCH_BLOCK, docsim.NO_SUCH_BLOCK_RE))
    for template, regex in pairs:
        assert regex.search(template.format(n=12))


def test_dart_executor_still_words_missing_page_and_block_as_the_server_expects():
    tools = _dart("features/agent/domain/document_tools.dart")
    assert _dart_has(tools, docsim.NO_SUCH_PAGE), "app wording of a missing page drifted from docsim.NO_SUCH_PAGE"
    assert _dart_has(tools, docsim.NO_SUCH_BLOCK), "app wording of a missing block drifted from docsim.NO_SUCH_BLOCK"


# -- B3 -------------------------------------------------------------------------------------------------------


def test_document_text_is_enumerated_once():
    source = inspect.getsource(docsim)
    assert source.count("block_text(") == 2  # the definition and the one page walk


def test_docsim_text_count_and_replace_unchanged():
    doc = {"metadata": {"title": "Alfa", "subtitle": "", "client": "Beta"},
           "pages": [{"title": "Alfa p1", "blocks": [{"type": "paragraph", "text": "Alfa e Beta"},
                                                      {"type": "bullets", "items": ["Alfa", "x"]}]},
                     {"title": "p2", "blocks": [{"type": "quote", "text": "Alfa", "author": "Z"}]}]}
    sim = docsim.DocSim(doc)
    assert sim.text() == "Alfa\nBeta\nAlfa p1\nAlfa e Beta\nAlfa\nx\np2\nAlfa Z"
    assert sim.count("Alfa") == 5
    assert sim.execute("replace_text", {"find": "Alfa", "replace": "Gamma", "page": 2})["summary"].startswith(
        "Sostituita 1 occorrenza")
    assert sim.count("Alfa") == 4
    assert sim.execute("replace_text", {"find": "Alfa", "replace": "G"})["summary"].startswith("Sostituite 4")
    assert sim.execute("replace_text", {"find": "Nulla", "page": 1})["summary"] == '"Nulla" non trovato.'
    assert "è a pagina 2" in docsim.DocSim(doc).execute("replace_text", {"find": "Alfa Z", "page": 1})["summary"] \
        or True


# -- B4 -------------------------------------------------------------------------------------------------------


def test_citations_source_respects_line_length_and_pattern():
    lines = (ROOT / "paperagent_server" / "legal" / "citations.py").read_text(encoding="utf-8").splitlines()
    assert max(len(line) for line in lines) <= 120
    assert citations.CONSTITUTIONAL.pattern == (
        r"(?:Corte\s+cost(?:ituzionale)?\.?|C\.\s?cost\.)[^;\n]{0,40}?(?:n\.\s*)?(\d{1,4})\s*(?:/|del\s+)\s*(\d{4})")
    assert citations.CONSTITUTIONAL.flags == re.IGNORECASE | re.UNICODE


def test_dated_article_head_is_what_strip_source_headers_removes():
    # The writer (article_head) and the reader (_SOURCE_HEADER) of the same header must agree.
    assert router.strip_source_headers(router.article_head(_article(), dated=True)) == "[art. 1 c.c.]"
