"""The eval suites send one key's runs no faster than the server admits them (agent/capacity.py).

Measured 2026-11-27: run_evals ran four scenarios at once on one token against three runs per holder; crea_cronologia
waited out the client's whole busy window for a slot the other scenarios kept retaking, and scored 1/7 without
running.
"""

from __future__ import annotations

from daylex_server.agent.capacity import Capacity
from evals import continuity, long_chat, run_evals


def test_the_eval_suites_send_no_more_runs_at_once_than_one_key_is_admitted() -> None:
    per_holder = Capacity().per_holder
    assert run_evals.arguments([]).concurrency <= per_holder
    assert long_chat.PARALLEL <= per_holder and continuity.PARALLEL <= per_holder
