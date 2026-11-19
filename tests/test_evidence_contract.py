"""Evidence identity must retain source context, independently of literal text matching."""
import asyncio
import hashlib
import json
from types import SimpleNamespace

import pytest

from paperagent_server.agent.runstate import Plan, RunState, read_in_sources
from paperagent_server.agent.source_review import review_claims
from paperagent_server.casefile.provenance import consultation_evidence, page_evidence
from paperagent_server.kit.evidence import Evidence, Origin


def test_equal_text_in_different_sources_has_distinct_identity():
    first = Evidence.of(Origin.CASE_DOCUMENT, "Il saldo è contestato.", name="prima.pdf", voice="parte")
    renamed = Evidence.of(Origin.CASE_DOCUMENT, first.text, name="seconda.pdf", voice="parte")
    court = Evidence.of(Origin.CASE_DOCUMENT, first.text, name="prima.pdf", voice="giudice")
    assert len({first.source_id, renamed.source_id, court.source_id}) == 3
    assert first.version == renamed.version == court.version


def test_evidence_is_bound_to_case_and_original_bytes():
    args = {"name": "atto.pdf", "page": 2, "source_sha256": "a" * 64}
    first = Evidence.of(Origin.CASE_DOCUMENT, "Testo", scope="case-a", **args)
    second = Evidence.of(Origin.CASE_DOCUMENT, "Testo", scope="case-b", **args)
    changed = Evidence.of(Origin.CASE_DOCUMENT, "Testo", scope="case-a", **{**args, "source_sha256": "b" * 64})
    assert len({first.source_id, second.source_id, changed.source_id}) == 3
    record = first.record()
    assert record["schema_version"] == 2
    assert record["text_sha256"] == hashlib.sha256(b"Testo").hexdigest()
    assert record["original_sha256"] == "a" * 64
    assert record["source_span"] is None  # no fabricated offsets in an original PDF
    assert record["text_span"] == {"start": 0, "end": 5, "unit": "unicode_code_point"}
    assert record["scope_bound"] is True
    assert "case-a" not in json.dumps(record)
    assert first.source_id.rsplit(":", 1)[-1] == first.version


def test_ingress_preserves_case_hash_and_unknowns():
    args = {"scope": "case-a", "source_ids": {"atto.pdf": "a" * 64}}
    page = page_evidence([(1, "atto.pdf", 2, "Testo")], **args)[0]
    tool = consultation_evidence("[ATTO.pdf, p. 2]\nTesto", {1: "atto.pdf"}, frozenset(), {},
                                 attachment=True, **args)[0]
    assert tool.source_id != page.source_id  # a consultation fragment does not prove full-page coverage
    assert tool.unit_kind == 'provided_text' and page.unit_kind == 'extracted_page'
    record = page.record()
    assert record["original_sha256"] == "a" * 64
    assert record["effective_on"] is None
    unknown = Evidence.of(Origin.REQUEST, "😀 domanda").record()
    assert unknown["original_sha256"] is None
    assert unknown["text_span"]["end"] == len("😀 domanda")
    assert unknown["scope_bound"] is False


@pytest.mark.parametrize("digest", ["short", "z" * 64])
def test_invalid_original_hash_is_rejected(digest):
    with pytest.raises(ValueError, match="SHA-256"):
        Evidence.of(Origin.CASE_DOCUMENT, "Testo", source_sha256=digest)


def test_production_review_preserves_the_bound_page_identity():
    plan = Plan(session_id="case-a", history=[], messages=[], prompt_tokens=0, trimmed=[],
                doc_names={1: "atto.pdf"}, source_ids={"atto.pdf": "a" * 64}, prompt="Domanda")
    state = RunState(messages=[])
    pages = [(1, "atto.pdf", 1, "Importo dichiarato: euro 1200.")]
    source = state.cache_provenance_pages(plan, pages)[0]
    store = SimpleNamespace(cited_pages=lambda session, text: pages)
    results = asyncio.run(review_claims("L'importo è di 1200 euro [atto.pdf, p. 1].", plan, state, store, None))
    assert results[0].source_ids == (source.source_id,)
    assert source.record()["original_sha256"] == "a" * 64
    assert all(e.scope == "case-a" for e in read_in_sources(plan, state).items)


def test_the_day_the_server_gives_is_not_an_invented_date():
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt="Siamo nel termine?",
                today="15/11/2026")
    store = SimpleNamespace(cited_pages=lambda session, text: [])
    said = ("Il deposito entro il 15 novembre 2026 è sicuro. Il deposito entro il 2 dicembre 2026 è sicuro.")
    results = asyncio.run(review_claims(said, plan, RunState(messages=[]), store, None))
    problems = " ".join(r.reason for r in results)
    assert "15/11/2026" not in problems and "02/12/2026" in problems
