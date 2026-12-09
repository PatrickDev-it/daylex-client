"""An article the source did not give is unknown, never "does not exist"."""

import sqlite3
import urllib.error

import pytest

from daylex_server.legal import build, router
from daylex_server.legal.catalog import Extra
from daylex_server.legal.library import Library


def test_legal_download_sets_content_type_only_for_a_post(monkeypatch):
    seen = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def read(self):
            return b"ok"

    def open_url(request, timeout):
        seen.append(request.get_header("Content-type"))
        return Response()

    monkeypatch.setattr(build.urllib.request, "urlopen", open_url)
    assert build._fetch("https://example.test/collection") == b"ok"
    assert build._fetch("https://example.test/article", data=b"{}") == b"ok"
    assert seen == [None, "application/json"]


def test_a_conflict_from_normattiva_is_a_gap_not_a_missing_article(monkeypatch):
    def conflict(*_args, **_kwargs):
        raise urllib.error.HTTPError("https://example.test", 409, "Conflict", {}, None)

    monkeypatch.setattr(build, "_fetch", conflict)
    monkeypatch.setattr(build.time, "sleep", lambda _: None)
    with pytest.raises(build.Unreachable):
        build._fetch_article("urn:example~art1")


def test_an_explicit_404_is_an_absent_article(monkeypatch):
    def not_found(*_args, **_kwargs):
        raise urllib.error.HTTPError("https://example.test", 404, "Not Found", {}, None)

    monkeypatch.setattr(build, "_fetch", not_found)
    assert build._fetch_article("urn:example~art1bis") is None


def test_a_network_failure_is_a_gap_not_a_missing_article(monkeypatch):
    def fetch(urn: str):
        num = urn.rsplit("~art", 1)[1]
        if num == "2":
            raise build.Unreachable(urn)
        return {"text": f"Art. {num}. (Rubrica) Testo.", "start": ""} if num in ("1", "3") else None

    monkeypatch.setattr(build, "_fetch_article", fetch)
    monkeypatch.setattr(build.time, "sleep", lambda _: None)
    gaps: list[str] = []
    got = [a["num"] for a in build._fetch_extra(Extra("X", "X", "urn:x", "L.", "1", 2000, 3), gaps)]
    assert got == ["1", "3"]
    assert gaps == ["2"]


def test_an_article_the_source_missed_is_asked_again_from_where_it_stopped(monkeypatch):
    asked: list[str] = []

    def fetch(urn: str):
        num = urn.rsplit("~art", 1)[1]
        asked.append(num)
        if num == "2bis" and asked.count(num) == 1:
            raise build.Unreachable(urn)
        return {"text": f"Art. {num}. (Rubrica) Testo.", "start": ""} if num in ("1", "2", "2bis", "3") else None

    monkeypatch.setattr(build, "_fetch_article", fetch)
    monkeypatch.setattr(build.time, "sleep", lambda _: None)
    gaps: list[str] = []
    got = [a["num"] for a in build._fetch_extra(Extra("X", "X", "urn:x", "L.", "1", 2000, 3), gaps)]
    assert got == ["1", "2", "2bis", "3"]
    assert gaps == []
    assert asked.count("2") == 1 and asked.count("2bis") == 2


def test_the_audit_does_not_call_a_gap_inexistent(tmp_path):
    path = tmp_path / "legal.sqlite"
    db = sqlite3.connect(path)
    db.executescript(build.SCHEMA)
    act = db.execute("INSERT INTO acts(key, title, urn, kind, number, year, main, source) "
                     "VALUES('Cost.', 'Costituzione', 'urn', 'Cost.', '', 1947, 1, 'normattiva-api')").lastrowid
    db.execute("INSERT INTO articles(act_id, num, label, rubrica, text) VALUES(?, '1', 'Art. 1', '', 'testo')", (act,))
    db.execute("INSERT INTO gaps VALUES('Cost.', '24')")
    db.commit()
    db.close()

    library = Library(path)
    assert library.unknown("Cost.", "24")
    assert not library.unknown("Cost.", "25")
    assert "non verificata" in (router.audit(library, "", "Come previsto dall'art. 24 Cost., la difesa è un diritto.") or "")
    assert "non verificata" in (router.audit(library, "", "Come previsto dall'art. 25 Cost., nessuno...") or "")


@pytest.mark.parametrize("legacy", [False, True])
def test_missing_article_is_unverified_even_without_a_gaps_table(tmp_path, legacy):
    path = tmp_path / "legal.sqlite"
    db = sqlite3.connect(path)
    db.executescript(build.SCHEMA)
    db.execute("INSERT INTO acts(key, title, urn, kind, number, year, main, source) "
               "VALUES('Cost.', 'Costituzione', 'urn', 'Cost.', '', 1947, 1, 'normattiva-api')")
    if legacy:
        db.execute("DROP TABLE gaps")
    db.commit()
    db.close()

    library = Library(path)
    citation = "L'art. 25 Cost. tutela il diritto."
    assert "non esiste" not in router.verification(library, citation).lower()
    assert "da controllare a mano" in router.verification(library, citation)
    assert "non esiste" not in router.search(library, citation)["summary"].lower()
    refusal = router.audit(library, "", citation)
    assert refusal and "non verificata" in refusal
    assert "non esiste" not in refusal.lower()


def test_missing_ruling_is_unverified_not_declared_nonexistent(tmp_path):
    path = tmp_path / "legal.sqlite"
    db = sqlite3.connect(path)
    db.executescript(build.SCHEMA)
    db.execute("INSERT INTO rulings(ecli, kind, number, year, decided, filed, judge, epigrafe, dispositivo, text) "
               "VALUES('ECLI:IT:COST:2020:1', 'sentenza', 1, 2020, '', '', '', '', '', 'testo')")
    db.commit()
    db.close()

    library = Library(path)
    citation = "Corte cost., sent. n. 25/2020"
    result = router.verification(library, citation)
    assert "non verificata" in result
    assert "NON ESISTE" not in result
    refusal = router.audit(library, "", citation)
    assert refusal and "non verificata" in refusal
