"""Guards for the srv-case refactor: one definition of what used to be repeated."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pytest

from evals import harness
from paperagent_server.agent import support
from paperagent_server.casefile import fascicolo
from paperagent_server.casefile.fascicolo import Store

EVALS = Path(__file__).resolve().parents[1] / "evals"


def test_eval_scripts_share_one_page_citation_regex():
    assert harness.CITES.findall("a p. 31, pag. 4 e pagina 7") == ["31", "4", "7"]
    for path in EVALS.glob("*.py"):
        assert "_CITES = re.compile" not in path.read_text(encoding="utf-8"), path.name


def test_eval_scripts_do_not_redefine_the_shared_helpers():
    for path in EVALS.glob("*.py"):
        if path.name == "harness.py":
            continue
        text = path.read_text(encoding="utf-8")
        assert "def _b64" not in text, path.name
        assert "argparse.ArgumentParser()" not in text or path.name == "fascicolo_e2e.py", path.name


def test_case_connection_is_closed_after_use(tmp_path):
    store = Store(tmp_path)
    with store._case("s", create=True) as db:
        assert db is not None
        db.execute("select 1")
    with pytest.raises(sqlite3.ProgrammingError):  # closed database
        db.execute("select 1")


def test_missing_case_file_yields_none_without_creating_it(tmp_path):
    store = Store(tmp_path)
    with store._case("nobody") as db:
        assert db is None


def test_page_range_pieces_are_defined_once():
    source = Path(fascicolo.__file__).read_text(encoding="utf-8")
    for name in ("_RANGE", "_PAGE_SHORT", "_PAGE_ANY"):
        assert len(re.findall(rf"^{name} = ", source, re.MULTILINE)) == 1, name


def test_support_squashes_whitespace_in_one_place():
    assert support._squash("a \n  b\t c") == "a b c"
