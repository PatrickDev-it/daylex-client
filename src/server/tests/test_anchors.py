from daylex_server.agent.anchors import opposed
from daylex_server.agent.playbooks import ATTO


def _card(index, kind, rg, amounts):
    return {"index": index, "kind": kind, "court": "Tribunale di Perugia", "rg": rg, "amounts": amounts}


def test_the_atto_states_the_sum_of_an_injunction_but_not_the_first_figure_of_a_judgment():
    injunction = _card(1, "decreto ingiuntivo", "2210/2026", ["38.400,00 €"])
    assert opposed("redigi l'opposizione al decreto ingiuntivo", [ATTO], [injunction]) == [
        (1, "decreto ingiuntivo", ["Tribunale di Perugia", "R.G. 2210/2026", "38.400,00 €"])]
    judgment = _card(1, "sentenza", "41/2024", ["150.000,00 €"])
    assert opposed("redigi una memoria difensiva per l'appello", [ATTO], [judgment]) == [
        (1, "sentenza", ["Tribunale di Perugia", "R.G. 41/2024"])]


def test_the_atto_finish_note_is_for_an_atto_never_for_a_table_added_to_a_note():
    """q8_hard estrazione: «…una tabella con due colonne, Campo e Valore, con protocollo, …, termine per la replica…»
    picked the atto's guide by «replica», and its finish note had the 9B add IN DIRITTO and the conclusions to the
    note 8 times in 25."""
    from daylex_server.agent.anchors import unfinished_atto
    from daylex_server.agent.checks import Call
    from daylex_server.agent.runstate import Plan

    asked = ("Aggiungi al documento aperto una tabella con due colonne, Campo e Valore, con protocollo e termine per la "
             "replica, come compaiono nel verbale allegato.")
    note = {"metadata": {"title": "Nota della pratica"},
            "pages": [{"blocks": [{"type": "paragraph", "text": "Nota della pratica. Riferimento PRATICA-900-58."}]}]}
    table = Call("add_table", {"page": 1, "columns": ["Campo", "Valore"], "rows": [["Protocollo", "2026/1400"]]},
                 {"ok": True})

    def plan(document):
        return Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt=asked, request=asked,
                    document=document, playbooks=[ATTO])

    assert unfinished_atto(plan(note), [table]) is None
    atto = {"metadata": {"title": "Memoria di replica"},
            "pages": [{"blocks": [{"type": "heading", "text": "FATTO", "level": 2},
                                  {"type": "paragraph", "text": "Il ricorrente ha consegnato la merce (doc. 1)."}]}]}
    assert "IN DIRITTO" in unfinished_atto(plan(atto), [table])
    written = Call("create_document", {"title": "Atto", "pages": [{"blocks": [
        {"type": "heading", "text": "FATTO", "level": 2}, {"type": "paragraph", "text": "La merce è stata consegnata."}]}]},
        {"ok": True})
    assert "IN DIRITTO" in unfinished_atto(plan(note), [written])
