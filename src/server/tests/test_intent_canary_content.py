from daylex_server.client import Reply
from evals.harness import web_receipts
from evals.intent_canary import hearing_row, judgment_checks


def test_a_verdict_summary_must_include_the_outcomes():
    answer = ("Condanna per omicidio colposo plurimo. Dolo eventuale escluso. La pena è stata ridotta. "
              "Confermate le statuizioni civili.")
    assert all(judgment_checks(answer, overview=True).values())
    assert not judgment_checks(answer.replace("è stata ridotta", "non è stata ridotta"), overview=True)["reducedSentence"]
    assert not judgment_checks(answer.replace("Confermate", "Non sono state confermate"), overview=True)["civilAwardUpheld"]
    assert not all(judgment_checks("Si tratta di una sentenza di condanna.", overview=True).values())


def test_hearing_details_have_to_belong_to_the_same_row():
    assert hearing_row([["1 dicembre 2026", "Tribunale di Roma", "Discussione"]])
    assert not hearing_row([["01/12/2026", "Tribunale di Roma", ""], ["", "", "Discussione"]])


def test_web_claims_and_generic_source_status_do_not_prove_a_provider_call():
    reply = Reply(text="Ho consultato il web.", statuses=[{"kind": "consult_sources"}])
    assert web_receipts(reply) == []
    receipt = {"provider": "duckduckgo", "coverage": "instant_answers_only", "urls": []}
    reply.statuses.append({"kind": "consult_sources", "webSources": receipt})
    assert web_receipts(reply) == [receipt]
