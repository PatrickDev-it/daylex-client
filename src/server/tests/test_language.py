"""The language bias builder reads both vocabulary kinds back to bytes, and tells a list built from a vocabulary
from one built for another."""

from daylex_server.kit.italian import BANNED, ENGLISH
from daylex_server.language import _bytes_to_unicode, misfits, token_bytes


def test_both_vocabulary_kinds_read_back_to_the_bytes_they_write():
    alphabet = _bytes_to_unicode()
    assert token_bytes("Ġthe", alphabet) == b" the"
    # A SentencePiece piece is not byte-level text: read as one, it was skipped, and Gemma's list came out empty.
    assert token_bytes("▁della", alphabet) is None
    assert token_bytes("▁della", None) == b" della"
    assert token_bytes("▁già", None) == " già".encode()
    assert token_bytes("<0xE4>", None) == b"\xe4"


def test_a_list_fits_only_the_vocabulary_it_was_built_from():
    built_from = [b" the", b"\xe4", b" della", b"\xd0"]
    table = {"vocab": 4, "bias": [[0, ENGLISH], [1, BANNED], [3, BANNED]]}
    assert misfits(table, built_from) == 0
    same_size_other_tokenizer = [b" la", b" contratto", b"\xe4", b" the"]
    assert misfits(table, same_size_other_tokenizer) == 3
    assert misfits(table, [*built_from, b"x"]) == 3
