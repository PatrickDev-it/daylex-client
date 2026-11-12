"""Source admission and restart/publication boundaries, with no network dependency."""

import os
import sqlite3
import subprocess
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from test_legal_verify import snapshot

from paperagent_server.canonical import canonical
from paperagent_server.legal import acquisition, build, pipeline
from paperagent_server.legal.acquisition import formex_articles, retry_delay, xhtml_articles
from paperagent_server.legal.catalog import num_key
from paperagent_server.legal.jobs import Jobs, RetryLater, digest
from paperagent_server.legal.library import Library
from paperagent_server.legal.registry import admitted
from paperagent_server.legal.verify import verify


def test_unknown_source_cannot_be_promoted_to_a_verified_snapshot(tmp_path):
    path, raw = snapshot(tmp_path, datetime.now(UTC))
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO acts(key,source) VALUES('untrusted','random-blog')")
        db.execute("UPDATE meta SET value=? WHERE key='counts'", ('{"acts":1,"articles":0,"rulings":0}',))
    with pytest.raises(ValueError, match="source.*admitted"):
        verify(path, raw)


def test_runtime_reader_also_rejects_an_unadmitted_authority(tmp_path):
    path, _ = snapshot(tmp_path, datetime.now(UTC))
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO acts(key,source) VALUES('untrusted','random-blog')")
    with pytest.raises(ValueError, match="source.*admitted"):
        Library(path).has_act('untrusted')


@pytest.mark.parametrize("url", ["http://publications.europa.eu/resource/celex/x",
    "https://publications.europa.eu.evil.test/resource/x", "https://user@publications.europa.eu/resource/x",
    "https://127.0.0.1/resource/x", "https://publications.europa.eu/resource/x#fragment"])
def test_endpoint_admission_is_exact_and_https_only(url):
    with pytest.raises(ValueError):
        admitted("eu-cellar").check_url(url)


def test_training_is_not_authorized_by_indexing_admission():
    source = admitted("normattiva-export")
    assert source.index and source.training == "not_qualified" and source.provider_quota is None


@pytest.mark.parametrize("entry", ["LEGGE_20000101_1/atto_ORIGINALE_V0.xml",
                                  "LEGGE_20000101_2/atto_VIGENZA_2026-11-04_V0.xml"])
def test_export_of_another_version_or_act_cannot_be_admitted(tmp_path, monkeypatch, entry):
    archive = tmp_path / "received.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(entry, '<not-used/>')
    def response(_jobs, _job, _source, step, _url, **_kwargs):
        if step == "request":
            return b"00000000-0000-0000-0000-000000000000", {}
        if step == "poll":
            return b'{"totAtti":1,"attiElaborati":1}', {"status": 303, "location": "https://example.test"}
        return archive.read_bytes(), {}
    monkeypatch.setattr(acquisition, "request", response)
    jobs = Jobs(tmp_path / "state")
    try:
        with jobs.writer():
            job = jobs.enqueue("normattiva-export", {})
            with pytest.raises(ValueError, match="identity/version"):
                acquisition.normattiva(jobs, job, "normattiva-export", {
                    "key": "L. 1/2000", "identifier": "LEGGE_20000101_1", "as_of": "2026-11-04"})
    finally:
        jobs.close()


@pytest.mark.parametrize("label,wanted", [("Art. 14.1.", "14.1"), ("Art. 4-quinquies.2.", "4quinquies.2"),
    ("Art. 69-vicies-semel.", "69viciessemel"), ("Art. 4-undecies.", "4undecies"), ("Art. 2.bis", "2bis")])
def test_distinct_official_article_identifiers_never_collapse(label, wanted):
    assert num_key(label) == wanted
    assert num_key(label) != num_key(label.split('-')[0]) or '-' not in label


def test_numbered_body_hidden_in_official_akn_heading_is_preserved():
    xml = ('<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act><body>'
           '<article><num>Art. 97.</num><heading><ins>(( (Attività).\n 1. Testo operativo. ))</ins></heading>'
           '</article></body></act></akomaNtoso>')
    article = build._articles_by_part(ET.fromstring(xml))[""][0]
    assert article["text"] == "1. Testo operativo."
    assert article["rubrica"] == "Attività"


def test_formex_does_not_index_articles_quoted_inside_an_amendment():
    xml = b'<ACT><ENACTING.TERMS><ARTICLE><TI.ART>Articolo 5</TI.ART><PARAG>Modifica: <ARTICLE>' \
          b'<TI.ART>Articolo 9</TI.ART><PARAG>Testo citato</PARAG></ARTICLE></PARAG></ARTICLE></ENACTING.TERMS></ACT>'
    articles = formex_articles(xml)
    assert [a["num"] for a in articles] == ["5"]
    assert "Testo citato" in articles[0]["text"]


def test_xhtml_preserves_inserted_articles_and_removes_editorial_markers():
    xml = ('<html xmlns="http://www.w3.org/1999/xhtml"><div id="art_4a">'
           '<p class="title-article-norm">Articolo 4 bis</p><div class="eli-title">Obblighi</div>'
           '<p class="modref">▼M1</p><div class="norm">1. Testo.</div></div></html>').encode()
    article, = xhtml_articles(xml)
    assert article == {"num": "4bis", "label": "Articolo 4 bis", "rubrica": "Obblighi", "text": "1. Testo."}


def test_checkpoint_survives_process_exit_and_is_not_downloaded_twice(tmp_path):
    script = """
import os,sys
from pathlib import Path
from paperagent_server.legal.jobs import Jobs
j=Jobs(Path(sys.argv[1]))
with j.writer():
 i=j.enqueue('normattiva-export', {'as_of':'2026-11-04'})
 def crash(j,i,s,spec):
  j.put(i,'response',b'original',{'source':s})
  os._exit(23)
 j.run_once(crash)
"""
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path)], check=False)
    assert result.returncode == 23
    jobs = Jobs(tmp_path)
    try:
        with jobs.writer():
            job = jobs.enqueue("normattiva-export", {"as_of": "2026-11-04"})
            assert jobs.rows()[0]["status"] == "pending"
            assert jobs.get(job, "response")[0] == b"original"
            calls = []
            def resume(j, i, source, spec):
                calls.append(i)
                assert j.get(i, "response")[0] == b"original"
                return {"done": True}
            assert jobs.run_once(resume) == 1
            assert jobs.run_once(resume) == 0
            assert calls == [job]
    finally:
        jobs.close()


def test_single_writer_and_explicit_lock_requirement(tmp_path):
    first, second = Jobs(tmp_path), Jobs(tmp_path)
    try:
        with pytest.raises(RuntimeError, match="lock"):
            first.enqueue("normattiva-export", {})
        with first.writer(), pytest.raises(OSError), second.writer():
            pytest.fail("two writers admitted")
        with second.writer():
            second.enqueue("normattiva-export", {})
    finally:
        first.close()
        second.close()


def test_retry_is_durable_and_does_not_hammer_a_rate_limited_provider(tmp_path):
    jobs = Jobs(tmp_path)
    try:
        with jobs.writer():
            jobs.enqueue("normattiva-export", {})
            def limited(*_):
                raise RetryLater("HTTP 429", 120)
            jobs.run_once(limited)
            assert jobs.rows()[0]["status"] == "pending"
            assert jobs.run_once(lambda *_: pytest.fail("retry too early")) == 0
            assert retry_delay("120") == 120
    finally:
        jobs.close()


def test_corrupted_checkpoint_blocks_resume(tmp_path):
    jobs = Jobs(tmp_path)
    try:
        with jobs.writer():
            job = jobs.enqueue("normattiva-export", {})
            sha = jobs.put(job, "response", b"original", {})
            jobs.blob(sha).write_bytes(b"changed")
            with pytest.raises(ValueError, match="hash mismatch"):
                jobs.get(job, "response")
    finally:
        jobs.close()


def base_corpus(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir(parents=True)
    xml = ('<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act><body><article>'
           '<num>Art. 1.</num><heading>Rubrica</heading><paragraph>Testo iniziale.</paragraph>'
           '</article></body></act></akomaNtoso>')
    with zipfile.ZipFile(raw / "codici.akn.zip", "w") as archive:
        archive.writestr('LEGGE_20000101_1/atto_VIGENZA_2026-11-04.xml', xml)
    with zipfile.ZipFile(raw / "corte.json.zip", "w"):
        pass
    (raw / "extras.json").write_text('{}')
    path = tmp_path / "legal.sqlite"
    build.build(raw, path)
    return path, raw


def test_parser_failure_keeps_the_active_index_unchanged(tmp_path):
    path, raw = base_corpus(tmp_path)
    before = path.read_bytes()
    (raw / "codici.akn.zip").write_bytes(b"truncated zip")
    with pytest.raises(zipfile.BadZipFile):
        build.build(raw, path)
    assert path.read_bytes() == before


def test_generation_commit_idempotence_rollback_and_corruption(tmp_path, monkeypatch):
    base, raw = base_corpus(tmp_path / "base")
    jobs = Jobs(tmp_path / "state")
    target = tmp_path / "active.sqlite"
    target.write_bytes(base.read_bytes())
    try:
        with jobs.writer():
            job = jobs.enqueue("normattiva-export", {"key": "L. 2/2000"})
            with pytest.raises(ValueError, match="unfinished"):
                pipeline.stage(jobs, {job}, base, raw)
            def acquired(j, i, source, spec):
                data = {"acts": [({"key": spec["key"], "title": "Test", "urn": "urn:nir:test",
                    "kind": "L.", "number": "2", "year": 2000, "part": "", "vigenza": "2026-11-04",
                    "source": source, "main": 1}, [{"num": "1", "label": "Art. 1", "rubrica": "",
                    "text": "Nuovo testo."}])]}
                j.put(i, 'parsed', canonical(data), {"source": source})
                return {"key": spec["key"], "version": "2026-11-04"}
            jobs.run_once(acquired)
            candidate = pipeline.stage(jobs, {job}, base, raw)
            assert pipeline.stage(jobs, {job}, base, raw) == candidate
            before = digest(target)
            real_replace = os.replace
            def fail_commit(src, dst):
                if Path(dst) == target:
                    raise OSError("injected publication crash")
                return real_replace(src, dst)
            monkeypatch.setattr(os, 'replace', fail_commit)
            with pytest.raises(OSError, match="injected"):
                pipeline.publish(jobs, candidate, target)
            assert digest(target) == before
            monkeypatch.setattr(os, 'replace', real_replace)
            result = pipeline.publish(jobs, candidate, target)
            assert result["changed"] and digest(Path(result["previous"])) == before
            assert not pipeline.publish(jobs, candidate, target)["changed"]
            original = jobs.root / "generations" / digest(base) / "legal.sqlite"
            assert pipeline.publish(jobs, original, target)["changed"]
            assert digest(target) == digest(base)
            assert candidate.exists() and (candidate.parent / "raw" / "extras.json").exists()
            pipeline.publish(jobs, candidate, target)
            next_job = jobs.enqueue("normattiva-export", {"key": "L. 3/2000"})
            jobs.run_once(acquired)
            increment = pipeline.stage(jobs, {next_job}, candidate, candidate.parent / "raw")
            library = Library(increment)
            assert library.has_act("L. 2/2000") and library.has_act("L. 3/2000")
            library._db().close()
            active = digest(target)
            (candidate.parent / "raw" / "extras.json").write_text('{"corrupt":true}')
            with pytest.raises(ValueError, match="hash mismatch"):
                pipeline.publish(jobs, candidate, target)
            assert digest(target) == active
    finally:
        jobs.close()
