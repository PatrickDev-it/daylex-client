import sqlite3

import pytest

from paperagent_server.casefile.provenance import ClaimStatus, validate_claims
from paperagent_server.kit.evidence import EvidenceSet
from paperagent_server.legal.build import SCHEMA
from paperagent_server.legal.library import Library


@pytest.fixture
def library(tmp_path):
    path = tmp_path / 'legal.sqlite'
    with sqlite3.connect(path) as db:
        db.executescript(SCHEMA)
        db.execute("INSERT INTO acts(id,key,title,urn,kind,number,year,vigenza,source) "
                   "VALUES(1,'L. 24/2017','Fixture','urn:nir:stato:legge:2017-03-08;24','L.','24',2017,'2026-11-05','normattiva-api')")
        db.execute("INSERT INTO articles(act_id,num,label,rubrica,text) VALUES(1,'7','Art. 7','','La struttura risponde delle condotte.')")
        db.execute("INSERT INTO meta VALUES('release_id','fixture')")
    return Library(path)


def test_verified_act_date_is_identity_metadata_not_an_operative_date(library):
    results = validate_claims('Art. 7 della legge 8 marzo 2017, n. 24: la struttura risponde delle condotte.',
                              EvidenceSet(), library=library)
    assert results and all(r.status == ClaimStatus.TRACEABLE for r in results)


@pytest.mark.parametrize('text', [
    'Art. 7 della legge 9 marzo 2017, n. 24: la struttura risponde delle condotte.',
    'Art. 7 della legge 8 marzo 2017, n. 24: il termine scade il 8 marzo 2017.',
    'Art. 7 L. 24/2017: «La struttura risponde dal 8 marzo 2017».',
    'Art. 7 L. 24/2017: il termine scade il 8 marzo 2017.',
])
def test_act_identity_never_authorizes_an_invented_date_deadline_or_quote(library, text):
    assert any(r.status == ClaimStatus.UNSUPPORTED for r in validate_claims(text, EvidenceSet(), library=library))


def test_wrong_identity_date_is_rejected_even_when_it_occurs_in_the_article(library):
    with sqlite3.connect(library.path) as db:
        db.execute("UPDATE articles SET text='La disposizione si applica dal 9 marzo 2017.'")
    result = validate_claims('Art. 7 della legge 9 marzo 2017, n. 24 disciplina la responsabilità.', EvidenceSet(), library=library)
    assert any(r.status == ClaimStatus.UNSUPPORTED for r in result)
