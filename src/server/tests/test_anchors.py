from paperagent_server.agent.anchors import opposed
from paperagent_server.agent.playbooks import ATTO


def _card(index, kind, rg, amounts):
    return {"index": index, "kind": kind, "court": "Tribunale di Perugia", "rg": rg, "amounts": amounts}


def test_the_atto_states_the_sum_of_an_injunction_but_not_the_first_figure_of_a_judgment():
    injunction = _card(1, "decreto ingiuntivo", "2210/2026", ["38.400,00 €"])
    assert opposed("redigi l'opposizione al decreto ingiuntivo", [ATTO], [injunction]) == [
        (1, "decreto ingiuntivo", ["Tribunale di Perugia", "R.G. 2210/2026", "38.400,00 €"])]
    judgment = _card(1, "sentenza", "41/2024", ["150.000,00 €"])
    assert opposed("redigi una memoria difensiva per l'appello", [ATTO], [judgment]) == [
        (1, "sentenza", ["Tribunale di Perugia", "R.G. 41/2024"])]
