"""The fascicolo eval's dates are counted from today: a fixed 2024 deadline went past, and the model then rightly
refused the atto the eval asks for (rfc/001, 5 of 126 facts lost to the calendar)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from unittest.mock import patch

from evals.fascicolo_e2e import Timeline, conversation
from paperagent_server.legal.terms import ROME, computed_deadline


def test_the_opposition_term_of_the_eval_is_still_open_today() -> None:
    t = Timeline.now()
    assert t.deadline > datetime.now(ROME).date()
    assert t.reported - t.discovered <= timedelta(days=8)  # the report the eval calls timely stays timely


def test_the_eval_expects_the_deadline_the_server_computes_from_its_relata() -> None:
    t = Timeline.now()
    with patch("evals.fascicolo_e2e.case_files", return_value=([], b"")):
        first = conversation(t)[0]
    relata = f"RELATA DI NOTIFICA: notificato a Beta S.p.A. a mezzo PEC il {t.notified:%d/%m/%Y}."
    due = computed_deadline(first.prompt, relata)
    assert due == t.deadline
    assert re.search(first.expect[2], f"entro il {due:%d/%m/%Y}", re.IGNORECASE)
