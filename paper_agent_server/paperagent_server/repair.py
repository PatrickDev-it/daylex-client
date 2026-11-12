"""A correction remains subordinate to the immutable current user task."""
from __future__ import annotations

import json
from typing import Any

from .references import citation_map
from .runstate import Plan

_MARKER = "Controllo interno sul candidato precedente, non un nuovo incarico. "


def replace_candidate(messages: list[dict[str, Any]], plan: Plan, candidate: str, issue: str) -> None:
    """Keep one rejected draft, without removing intervening tool calls or their receipts."""
    if (len(messages) >= 2 and messages[-1].get("role") == "user"
            and str(messages[-1].get("content", "")).startswith(_MARKER)
            and messages[-2].get("role") == "assistant" and not messages[-2].get("tool_calls")):
        del messages[-2:]
    messages.extend([{"role": "assistant", "content": candidate},
                     {"role": "user", "content": repair_message(plan, issue)}])


def repair_message(plan: Plan, issue: str) -> str:
    context = {"richiesta_corrente": plan.request or plan.prompt,
               "riferimenti_disponibili": list(plan.doc_names.values()), "problemi": issue}
    return (
        _MARKER +
        "Rispondi integralmente alla richiesta corrente qui sotto, correggendo solo i problemi segnalati. "
        "Non sostituire la risposta con il resoconto del controllo o con scuse. "
        "Una correzione della chat non richiede modifiche all'atto. "
        "Per ogni citazione ripeti [S1, p. N] con la chiave della fonte corretta; mai la sola pagina.\n"
        + citation_map(plan.doc_names) + "\n"
        + json.dumps(context, ensure_ascii=False)
    )
