"""Temporal isolation and deterministic obligation boundaries, independent of a model/network."""
import copy
import hashlib
import json
import sqlite3
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from daylex_server import app as api
from daylex_server.casefile import analysis
from daylex_server.legal import router, temporal, terms
from daylex_server.legal.build import SCHEMA
from daylex_server.legal.calendars import civil_days
from daylex_server.legal.library import Library
from daylex_server.legal.obligations import Obligation, evaluate
from daylex_server.legal.registry import NORMATTIVA_API


def observation(text, start, end=None, as_of="2020-01-01"):
    return {"schema": 1, "act": "c.p.c.", "num": "183", "label": "Art. 183", "title": "Fixture",
            "rubrica": "", "urn": "urn:nir:stato:regio.decreto:1940-10-28;1443:1", "text": text,
            "source": "normattiva-api", "endpoint": NORMATTIVA_API + "/atto/dettaglio-atto-urn",
            "as_of": as_of, "valid_from": start, "valid_to": end, "checked_on": "2026-11-04",
            "retrieved_at": "2026-11-04T10:00:00+00:00", "source_sha256": "a" * 64,
            "text_sha256": hashlib.sha256(text.encode()).hexdigest()}


OLD = observation("Il termine della fixture è di trenta giorni.", "2010-01-01", "2021-12-31")
NEW = observation("Il termine della fixture è di dieci giorni.", "2022-01-01", as_of="2026-11-04")


def database(tmp_path, records):
    path = tmp_path / "legal.sqlite"
    with sqlite3.connect(path) as db:
        db.executescript(SCHEMA)
        db.execute("INSERT INTO acts(id,key,title,urn,vigenza,source) VALUES(1,'c.p.c.','Fixture',?,'2026-11-04',?)",
                   (NEW["urn"], "normattiva-api"))
        db.execute("INSERT INTO articles(act_id,num,label,rubrica,text) VALUES(1,'183','Art. 183','',?)", (NEW["text"],))
        db.execute("INSERT INTO meta VALUES('release_id','fixture')")
        temporal.install(db, records)
    return Library(path)


@pytest.fixture
def library(tmp_path):
    return database(tmp_path, [OLD, NEW])


def obligation(reference=OLD):
    fact = {"value": "ipotesi dichiarata nel test", "status": "confirmed", "evidence": "fixture:1"}
    return {"obligation_id": "test", "area": "civile", "sector": "persone",
            **{k: copy.deepcopy(fact) for k in ("prerequisite", "obligated_party", "transition", "exceptions")},
            "applicability": {**fact, "decision": "applies"},
            "trigger": {"kind": "notification", "date": "2020-01-01", "status": "confirmed", "evidence": "fixture:2"},
            "rule": {"id": "declared", "version": "1", "description": "fixture, non legge", "jurisdiction": "IT",
                     "amount": 30, "references": [{"act": "c.p.c.", "num": "183", "as_of": reference["as_of"],
                     "text_sha256": reference["text_sha256"], "paragraph": "1", "quote": reference["text"]}]}}


@pytest.mark.parametrize("stamp,text", [("2021-12-31", OLD["text"]), ("2022-01-01", NEW["text"])])
def test_interval_boundaries_are_inclusive(library, stamp, text):
    result = temporal.resolve(library, "c.p.c.", "183", stamp)
    assert result["status"] == "resolved" and result["evidence"]["text"] == text
    assert result["applicability"] == "unknown"
    assert result["evidence"]["url"].endswith("!vig=" + stamp)


@pytest.mark.parametrize("stamp", ["2009-12-31", "2026-11-05", "2030-01-01"])
def test_no_fallback_to_current_or_unobserved_future(library, stamp):
    result = temporal.resolve(library, "c.p.c.", "183", stamp)
    assert result["status"] == "unknown" and result["evidence"] is None


def test_snapshot_is_not_certified_as_current(library):
    result = temporal.resolve(library, "c.p.c.", "183")
    assert result["status"] == "snapshot" and result["evidence"]["valid_from"] is None


def test_conflicting_official_observations_do_not_silently_choose_latest(tmp_path):
    other = observation("Una fixture discordante con la prima.", "2010-01-01")
    library = database(tmp_path, [OLD, other])
    assert temporal.resolve(library, "c.p.c.", "183", "2020-01-01")["status"] == "conflict"
    assert not temporal.search(library, "fixture termine", "2020-01-01")


def test_repeal_is_not_automatic_non_applicability(tmp_path):
    r = observation("ARTICOLO ABROGATO dalla disposizione di prova.", "2010-01-01")
    result = temporal.resolve(database(tmp_path, [r]), "c.p.c.", "183", "2020-01-01")
    assert result["status"] == "repealed" and result["applicability"] == "unknown"


@pytest.mark.parametrize("query", ["art. 183 c.p.c. vigente al 01/01/2020", "art. 183 c.p.c. testo al 2020-01-01"])
def test_rag_uses_only_requested_version(library, query):
    result = router.search(library, query)
    assert OLD["text"] in result["summary"] and NEW["text"] not in result["summary"]
    shown = router.sources_for(library, query, "art. 183 c.p.c.", [("c.p.c.", "183")])
    assert OLD["text"] in shown and NEW["text"] not in shown


def test_historical_fts_matches_the_historical_text(library):
    assert temporal.search(library, "trenta giorni", "2020-01-01")[0]["evidence"]["text"] == OLD["text"]


def test_norms_card_cannot_reintroduce_the_current_version(library):
    norms = analysis.cited_norms(library, "art. 183 c.p.c.", {}, as_of="2020-01-01")
    assert norms[0].article.text == OLD["text"]
    assert norms[0].article.url.endswith("!vig=2020-01-01")
    assert not analysis.cited_norms(library, "art. 183 c.p.c.", {}, as_of="1900-01-01")


def test_provenance_gate_checks_the_historical_version_and_accepts_exact_gap_notice(library):
    from daylex_server.casefile.provenance import ClaimStatus, validate_claims
    from daylex_server.kit.evidence import EvidenceSet
    correct = f'Art. 183 c.p.c.: «{OLD["text"]}»'
    wrong = f'Art. 183 c.p.c.: «{NEW["text"]}»'
    assert all(r.status != ClaimStatus.UNSUPPORTED for r in
               validate_claims(correct, EvidenceSet(()), library=library, as_of="2020-01-01"))
    assert any(r.status == ClaimStatus.UNSUPPORTED for r in
               validate_claims(wrong, EvidenceSet(()), library=library, as_of="2020-01-01"))
    notice = temporal.unavailable_statement("c.p.c.", "183", "1900-01-01")
    assert all(r.status != ClaimStatus.UNSUPPORTED for r in
               validate_claims(notice, EvidenceSet(()), library=library, as_of="1900-01-01"))
    assert any(r.status == ClaimStatus.UNSUPPORTED for r in
               validate_claims(notice + ' Art. 183 c.p.c. impone dieci giorni.', EvidenceSet(()),
                               library=library, as_of="1900-01-01"))


def test_repealed_act_marker_from_normattiva_is_recognized(tmp_path):
    r = observation("PROVVEDIMENTO ABROGATO DAL D.LGS. di prova.", "2010-01-01")
    assert temporal.resolve(database(tmp_path, [r]), "c.p.c.", "183", "2020-01-01")["status"] == "repealed"


@pytest.mark.parametrize("query", ["vigente al 2020", "vigente al 31/02/2020", "testo storico",
                                  "vigente al 2020-01-01 e vigente al 2022-01-01"])
def test_ambiguous_or_invalid_time_does_not_become_current(library, query):
    result = router.search(library, "art. 183 c.p.c. " + query)
    assert not result["ok"] and NEW["text"] not in result["summary"]


def test_case_event_is_not_a_request_for_textual_validity():
    assert temporal.requested_date("Notificato il 01/01/2020, depositato il 02/01/2020") is None


@pytest.mark.parametrize('query', [
    'Alla data 2020-01-01, quale testo risulta disponibile per art. 183 c.p.c.?',
    'Alla data 2020-01-01, puoi confermare il testo vigente di art. 183 c.p.c.?',
])
def test_date_prefixed_question_explicitly_about_legal_text_keeps_historical_scope(library, query):
    assert temporal.requested_date(query) == '2020-01-01'
    answer = router.search(library, query)
    assert OLD['text'] in answer['summary'] and NEW['text'] not in answer['summary']


@pytest.mark.parametrize('query', [
    'Alla data 2020-01-01 è stato notificato il ricorso. Quale termine si applica?',
    'Alla data 2020-01-01 è stato redatto il testo del contratto.',
    'Quale normativa si applica? Alla data 2020-01-01 è stato depositato il ricorso.',
])
def test_date_prefixed_case_fact_is_not_legal_text_version(query):
    assert temporal.requested_date(query) is None


@pytest.mark.parametrize('query', [
    'Alla data 2020-01-01 quale fonte è disponibile per art. 183 c.p.c.?',
    'Alla data 2020-01-01 quale fonte normativa risulta disponibile?',
])
def test_date_prefixed_request_for_normative_source_uses_historical_text(library, query):
    assert temporal.requested_date(query) == '2020-01-01'
    answer = router.search(library, query + ' art. 183 c.p.c.')
    assert OLD['text'] in answer['summary'] and NEW['text'] not in answer['summary']


def test_source_of_a_case_fact_does_not_become_a_normative_date():
    assert temporal.requested_date('Alla data 2020-01-01 quale fonte è disponibile per provare il pagamento?') is None


def test_abbreviated_article_question_is_legal_even_with_an_open_document():
    assert router.legal_intent('Alla data 2020-01-01 quale fonte è disponibile per art. 183 c.p.c.?')
    assert router.legal_intent('Cosa dice art. 183 c.p.c.?')
    assert not router.legal_intent('Quale fonte è disponibile per ricostruire il pagamento?')


@pytest.mark.parametrize('stamp', ['2020-01-01', '01/01/2020', '1 gennaio 2020'])
def test_verified_version_date_is_metadata_not_an_operative_provision(library, stamp):
    from daylex_server.casefile.provenance import ClaimStatus, validate_claims
    from daylex_server.kit.evidence import EvidenceSet

    text = f'Art. 183 c.p.c. vigente al {stamp}: il termine della fixture è di trenta giorni.'
    assert temporal.requested_date(text) == '2020-01-01'
    results = validate_claims(text, EvidenceSet(()), library=library, as_of='2020-01-01')
    assert results and all(r.status == ClaimStatus.TRACEABLE and r.source_ids for r in results)


@pytest.mark.parametrize('suffix', [
    'vigente al 02/01/2020: il termine è di trenta giorni.',
    'vigente al 31/02/2020: il termine è di trenta giorni.',
    'vigente al 01/01/2020: la scadenza è il 02/01/2020.',
    'vigente al 01/01/2020: «Il termine vigente al 01/01/2020 è di trenta giorni.»',
])
def test_version_metadata_never_excuses_wrong_dates_or_fabricated_quotes(library, suffix):
    from daylex_server.casefile.provenance import ClaimStatus, validate_claims
    from daylex_server.kit.evidence import EvidenceSet

    results = validate_claims('Art. 183 c.p.c. ' + suffix, EvidenceSet(()),
                              library=library, as_of='2020-01-01')
    assert any(r.status == ClaimStatus.UNSUPPORTED for r in results)


def test_snapshot_does_not_certify_an_asserted_version_date(library):
    from daylex_server.casefile.provenance import ClaimStatus, validate_claims
    from daylex_server.kit.evidence import EvidenceSet

    results = validate_claims('Art. 183 c.p.c. vigente al 01/01/2020: il termine è di dieci giorni.',
                             EvidenceSet(()), library=library)
    assert any(r.status == ClaimStatus.UNSUPPORTED for r in results)


@pytest.mark.parametrize("start,days,expected", [(date(2014, 7, 31), 40, date(2014, 10, 27)),
    (date(2015, 7, 31), 40, date(2015, 10, 12)), (date(2027, 10, 1), 1, date(2027, 10, 5))])
def test_versioned_calendar_including_2026_new_holiday(start, days, expected):
    assert civil_days(start, days, suspended=True)[0] == expected


def test_unsupported_calendar_never_guesses_saturday_regime():
    with pytest.raises(ValueError):
        civil_days(date(2005, 1, 1), 10, suspended=True)
    with pytest.raises(ValueError):
        civil_days(date(2009, 7, 10), 10, suspended=False, back=True)


@pytest.mark.parametrize("start,days,suspended,expected", [
    (date(2026, 4, 15), 70, False, date(2026, 2, 4)),  # a Wednesday: it stays
    (date(2026, 3, 18), 10, False, date(2026, 3, 6)),  # the Sunday 08/03 moves back over the Saturday, to the Friday
    (date(2026, 9, 10), 20, False, date(2026, 8, 21)),
    (date(2026, 9, 10), 20, True, date(2026, 7, 21))])  # August is not counted
def test_a_term_counted_backwards_ends_on_the_working_day_before(start, days, suspended, expected):
    end, how = civil_days(start, days, suspended=suspended, back=True)
    assert end == expected and how["policy"] == "civil_it_backward_days_v1"
    assert how["roll_days"] == (2 if expected == date(2026, 3, 6) else 0)


@pytest.mark.parametrize("suffix", [" Termine ridotto a dieci giorni.", " Notificato anche il 10/07/2026."])
def test_conflicting_trigger_or_judicial_override_disables_default(suffix):
    assert terms.computed_deadline("Opposizione a decreto ingiuntivo notificato il 01/07/2026." + suffix) is None


def test_declared_rule_is_traceable_but_not_legal_certification(library):
    request = Obligation.model_validate(obligation())
    result = evaluate(library, request)
    assert result["status"] == "calculated_conditional" and result["due_date"] == "2020-01-31"
    assert not result["fulfilled"] and not result["legal_qualification"]
    assert not result["citations"][0]["entailment_verified"]
    assert result == evaluate(library, request)


@pytest.mark.parametrize("stamp,unit,amount,expected", [("2020-01-31", "months", 1, "2020-02-29"),
    ("2020-02-29", "years", 1, "2021-02-28"), ("2020-12-31", "days", 1, "2021-01-01")])
def test_explicit_elapsed_calendar_does_not_invent_business_day_roll(library, stamp, unit, amount, expected):
    data = obligation()
    data["trigger"]["date"] = stamp
    data["rule"].update(unit=unit, amount=amount)
    assert evaluate(library, Obligation.model_validate(data))["due_date"] == expected


def test_missing_civil_suspension_policy_blocks(library):
    data = obligation()
    data["rule"]["calendar"] = "civil_it"
    assert evaluate(library, Obligation.model_validate(data))["due_date"] is None


@pytest.mark.parametrize("field", ["prerequisite", "obligated_party", "applicability", "transition", "exceptions", "trigger"])
@pytest.mark.parametrize("state", ["unknown", "disputed"])
def test_unknown_or_disputed_input_blocks_the_deadline(library, field, state):
    data = obligation()
    data[field]["status"] = state
    result = evaluate(library, Obligation.model_validate(data))
    assert result["due_date"] is None and result["status"] == "blocked"


@pytest.mark.parametrize("mutation", ["hash", "quote", "as_of", "applicability"])
def test_source_or_applicability_failure_blocks(library, mutation):
    data = obligation()
    ref = data["rule"]["references"][0]
    if mutation == "hash":
        ref["text_sha256"] = "b" * 64
    elif mutation == "quote":
        ref["quote"] = "Citazione inventata dalla fixture."
    elif mutation == "as_of":
        ref["as_of"] = "2000-01-01"
    else:
        data["applicability"]["decision"] = "not_applies"
    assert evaluate(library, Obligation.model_validate(data))["due_date"] is None


@pytest.mark.parametrize("kind", ["draft", "reminder", "receipt"])
def test_declared_artifact_is_not_proof_of_filing_or_notification(library, kind):
    data = obligation()
    data["completion"] = {"kind": kind, "reference": "receipt:1", "sha256": "a" * 64}
    result = evaluate(library, Obligation.model_validate(data))
    assert not result["fulfilled"]


def test_api_validates_and_uses_the_same_engine(library):
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.caller] = lambda: "test"
    app.state.runs = SimpleNamespace(library=library)
    client = TestClient(app)
    assert client.post("/v1/legal/resolve", json={"act": "c.p.c.", "num": "183", "as_of": "2020-02-31"}).status_code == 422
    assert client.post("/v1/legal/resolve", json={"act": "c.p.c.", "num": "183", "as_of": "2020-01-01"}).json()["status"] == "resolved"
    assert client.post("/v1/legal/obligations/evaluate", json=obligation()).json()["due_date"] == "2020-01-31"
    assert client.get("/v1/legal/schema").json()["obligation"] == Obligation.model_json_schema()
    app.dependency_overrides.clear()
    assert client.get("/v1/legal/schema").status_code == 401
    assert client.post("/v1/legal/resolve", json={"act": "c.p.c.", "num": "183"}).status_code == 401
    assert client.post("/v1/legal/obligations/evaluate", json=obligation()).status_code == 401


def test_index_validation_rejects_forged_or_untracked_observation(tmp_path):
    library = database(tmp_path, [OLD])
    with sqlite3.connect(library.path) as db:
        with pytest.raises(ValueError, match="original absent"):
            temporal.verify_versions(db, {})
        resources = {"raw": {"source": "normattiva-api", "sha256": "a" * 64, "role": "document"}}
        assert temporal.verify_versions(db, resources) == 1
        db.execute("UPDATE legal_versions SET text='corrupted'")
        db.commit()
        with pytest.raises(ValueError, match="differs"):
            temporal.verify_versions(db, resources)


def test_serialized_observation_rejects_inverted_interval():
    r = copy.deepcopy(OLD)
    r["valid_to"] = "2009-01-01"
    with pytest.raises(ValueError):
        temporal.validate(r)
    assert json.loads(json.dumps(OLD)) == OLD


def test_incremental_release_preserves_earlier_versions_and_originals(tmp_path):
    from test_legal_registry_jobs import base_corpus

    from daylex_server.legal import pipeline
    from daylex_server.legal.jobs import Jobs, canonical
    from daylex_server.legal.verify import verify

    base, raw = base_corpus(tmp_path / "base")
    jobs = Jobs(tmp_path / "state")
    try:
        with jobs.writer():
            def acquired(j, key, source, spec):
                r = copy.deepcopy(OLD if spec["version"] == "old" else NEW)
                blob = spec["version"].encode()
                r["source_sha256"] = j.put(key, "article", blob, {"source": source})
                j.put(key, "parsed", canonical({"acts": [], "versions": [r]}), {"source": source})
                return {"version": spec["version"]}
            first = jobs.enqueue("normattiva-api", {"version": "old"})
            jobs.run_once(acquired)
            initial = pipeline.stage(jobs, {first}, base, raw)
            second = jobs.enqueue("normattiva-api", {"version": "new"})
            jobs.run_once(acquired)
            updated = pipeline.stage(jobs, {second}, initial, initial.parent / "raw")
            lib = Library(updated)
            assert temporal.resolve(lib, "c.p.c.", "183", "2020-01-01")["evidence"]["text"] == OLD["text"]
            assert temporal.resolve(lib, "c.p.c.", "183", "2026-11-04")["evidence"]["text"] == NEW["text"]
            assert verify(updated, updated.parent / "raw")["temporal_versions"] == 2
            lib._db().close()
            with sqlite3.connect(updated) as db:
                db.execute("DROP TABLE legal_versions")
            with pytest.raises(ValueError, match="temporal schema"):
                verify(updated)
    finally:
        jobs.close()


@pytest.mark.parametrize("fault", ["number", "act", "interval", "ambiguous", "none"])
def test_official_adapter_checks_identity_and_interval(monkeypatch, fault):
    from daylex_server.legal import acquisition
    article = {"titolo": "Fixture", "articoloHtml": "<h2>Art. 183</h2><p>Testo della fixture.</p>",
               "annoProvvedimento": 1940, "meseProvvedimento": 10, "giornoProvvedimento": 28,
               "numeroProvvedimento": 1443, "articoloDataInizioVigenza": "20100101",
               "articoloDataFineVigenza": "99999999"}
    if fault == "number":
        article["articoloHtml"] = "<h2>Art. 184</h2><p>Testo della fixture.</p>"
    elif fault == "act":
        article["numeroProvvedimento"] = 1444
    elif fault == "interval":
        article["articoloDataInizioVigenza"] = "20250101"
    response = {"success": True, "data": {"atto": article}}
    if fault == "ambiguous":
        response["data"] = {"lista": [article, article]}
    monkeypatch.setattr(acquisition, "request", lambda *args, **kwargs:
                        (json.dumps(response).encode(), {"retrieved_at": "2026-11-04T10:00:00+00:00"}))
    spec = {"key": "c.p.c.", "urn": OLD["urn"], "num": "183", "as_of": "2020-01-01"}
    if fault == "none":
        assert acquisition.normattiva_article(None, "test", spec)["versions"][0]["valid_from"] == "2010-01-01"
    else:
        with pytest.raises(ValueError):
            acquisition.normattiva_article(None, "test", spec)


@pytest.mark.parametrize('wrong', [False, True])
def test_constitution_identity_uses_its_official_publication_not_zero_act_numbers(monkeypatch, wrong):
    from daylex_server.legal import acquisition
    article = {'titolo': 'COSTITUZIONE.', 'tipoProvvedimentoCodice': 'COS',
               'annoGU': 1947, 'meseGU': 12, 'giornoGU': 28 if wrong else 27, 'numeroGU': 298,
               'articoloHtml': '<h2>Art. 38</h2><p>Testo costituzionale di prova.</p>',
               'articoloDataInizioVigenza': '19480101', 'articoloDataFineVigenza': '99999999'}
    monkeypatch.setattr(acquisition, 'request', lambda *args, **kwargs:
                        (json.dumps({'success': True, 'data': {'atto': article}}).encode(),
                         {'retrieved_at': '2026-11-05T10:00:00+00:00'}))
    spec = {'key': 'Cost.', 'urn': 'urn:nir:stato:costituzione:1947-12-27',
            'num': '38', 'as_of': '2020-01-01'}
    if wrong:
        with pytest.raises(ValueError, match='identity'):
            acquisition.normattiva_article(None, 'test', spec)
    else:
        assert acquisition.normattiva_article(None, 'test', spec)['versions'][0]['valid_from'] == '1948-01-01'


@pytest.mark.parametrize('head', ['versione indicizzata al 04/11/2026', 'vigenza 04/11/2026', 'versione al 2026-11-04'])
def test_the_version_the_server_served_is_metadata_in_the_words_of_its_own_head(library, head):
    """q8 fix5: the 9B copied "versione indicizzata al 05/03/2026" from the head of the article the server gave it,
    and the date was refused as a fact of the case."""
    from daylex_server.casefile.provenance import ClaimStatus, validate_claims
    from daylex_server.kit.evidence import EvidenceSet

    results = validate_claims(f'Art. 183 c.p.c. ({head}): il termine della fixture è di dieci giorni.',
                              EvidenceSet(()), library=library)
    assert results and all(r.status == ClaimStatus.TRACEABLE for r in results)


def test_a_version_date_the_server_did_not_verify_is_refused_naming_the_one_it_did(library):
    from daylex_server.casefile.provenance import ClaimStatus, validate_claims
    from daylex_server.kit.evidence import EvidenceSet

    [result] = validate_claims('Art. 183 c.p.c. (testo vigente al 2022-11-01): il termine è di dieci giorni.',
                               EvidenceSet(()), library=library)
    assert result.status == ClaimStatus.UNSUPPORTED and '04/11/2026' in result.reason
