"""The language bias: built once per model by a command deploy/bootstrap.sh runs, loaded by the server, which never
imports the builder (2026-11-11: the builder pulled the system prompt into the runtime's import graph and closed a
nine-module cycle through llm.py)."""

from __future__ import annotations

import ast
import json
import re
import shlex
from pathlib import Path

from paperagent_server import language, language_bias

PACKAGE = Path(__file__).resolve().parents[1] / "paperagent_server"
ROOT = PACKAGE.parent


def test_bootstrap_runs_the_builder_by_its_module_name_with_arguments_it_accepts() -> None:
    # In process (2026-11-12): the earlier version started a new interpreter for --help and failed once in ~25 full
    # runs with no message kept; the command bootstrap.sh really runs is the stronger check anyway.
    script = (ROOT / "deploy" / "bootstrap.sh").read_text("utf-8").replace("\\\n", " ")
    command = re.search(r"-m paperagent_server\.language_bias (.+?)\)", script)
    assert command is not None, "bootstrap.sh no longer runs python -m paperagent_server.language_bias"
    argv = shlex.split(command.group(1))
    assert {"--gguf", "--db", "--llm-url", "--out"} <= set(argv[::2])
    language_bias.arguments().parse_args(argv)
    tree = ast.parse((PACKAGE / "language_bias.py").read_text("utf-8"))
    assert any(isinstance(n, ast.If) and "__main__" in ast.unparse(n.test) for n in tree.body)


def test_no_server_module_imports_the_builder_and_the_runtime_imports_no_prompt() -> None:
    importers = []
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("language_bias"):
                importers.append(path.name)
    assert importers == []
    imported = {n.module for n in ast.walk(ast.parse((PACKAGE / "language.py").read_text("utf-8")))
                if isinstance(n, ast.ImportFrom)}
    assert imported <= {"__future__", "pathlib", "lexicon"}


def test_tokens_are_banned_by_script_and_pushed_down_only_as_spaced_english_words() -> None:
    alphabet = language_bias._bytes_to_unicode()
    spell = {b: c for c, b in alphabet.items()}
    piece = lambda text: "".join(spell[b] for b in text.encode())  # the tokenizer's spelling
    assert language_bias.token_bytes(piece(" the"), alphabet) == b" the"
    assert language_bias.token_bytes("<tool call>", alphabet) is None  # a literal space: an added token
    assert language.foreign("的".encode()) and language.foreign("，".encode()) and not language.foreign("è".encode())
    assert language_bias.english(b" the") and not language_bias.english(b"the") and not language_bias.english(b" il")


def test_the_server_loads_the_built_list_or_nothing(tmp_path: Path) -> None:
    built = tmp_path / "lang_bias.json"
    built.write_text(json.dumps({"bias": [[7, language_bias.BANNED]]}), "utf-8")
    assert language.load(str(built)) == [[7, -100.0]]
    assert language.load(str(tmp_path / "missing.json")) == []
