"""The long-context bench (evals.long_context): every question is answered by the file it asks about, exactly once,
and a reply is scored by its value alone."""

import re

from evals import long_context as lc
from evals.stats import mcnemar_p


def count(text: str) -> int:
    return len(text) // 4


def test_every_answer_is_in_the_file_and_only_where_the_question_points():
    text, questions = lc.case_file(7, 20_000, count)
    assert abs(count(text) - 20_000) <= 1000
    protocols = re.findall(r"prot\. (PRT-\d{5}) del", text)
    assert len(protocols) == len(set(protocols))
    by_protocol = {p: block for block in text.split("\n\nDocumento ")
                   for p in re.findall(r"prot\. (PRT-\d{5}) del", block)}

    def of_kind(block: str, kind: str) -> bool:
        return block.split(". ", 1)[1].lower().startswith(kind.lower())

    assert [q.kind for q in questions] == ["amount"] * 5 + ["date"] * 2 + ["recall"] * 2 + ["count"]
    for q in questions:
        if q.kind == "amount":
            assert f"€ {q.answer}" in by_protocol[re.search(r"PRT-\d{5}", q.text)[0]]
        elif q.kind == "recall":
            recalled = re.search(r"richiama espressamente il prot\. (PRT-\d{5})",
                                 by_protocol[re.search(r"PRT-\d{5}", q.text)[0]])[1]
            assert f"€ {q.answer}" in by_protocol[recalled]
        elif q.kind == "date":
            kind, party = re.search(r"di tipo (.+) che riguarda (.+)\?", q.text).groups()
            blocks = [b for b in by_protocol.values() if party in b and of_kind(b, kind)]
            assert len(blocks) == 1 and q.answer in blocks[0]
        else:
            kind, court = re.search(r"di tipo (.+) riguardano il Tribunale di (\w+)\?", q.text).groups()
            assert int(q.answer) == sum(of_kind(b, kind) and f"Tribunale di {court}" in b for b in by_protocol.values())
        assert 0 <= q.depth <= 1


def test_the_same_seed_makes_the_same_file():
    assert lc.case_file(3, 8_000, count) == lc.case_file(3, 8_000, count)
    assert lc.case_file(3, 8_000, count)[0] != lc.case_file(4, 8_000, count)[0]


def test_a_reply_is_scored_by_its_value():
    amount = lc.Question("a", "amount", "", "12.345,67", 0.5)
    assert lc.correct(amount, "€ 12.345,67")
    assert lc.correct(amount, "L'importo è 12345,67 euro.")
    assert not lc.correct(amount, "€ 12.354,67")
    assert not lc.correct(amount, "Non è indicato.")
    date = lc.Question("d", "date", "", "04/11/2023", 0.5)
    assert lc.correct(date, "04/11/2023") and not lc.correct(date, "11/04/2023")
    total = lc.Question("c", "count", "", "3", 0.5)
    assert lc.correct(total, "3") and lc.correct(total, "Sono tre.") and not lc.correct(total, "4")


def test_a_wrong_value_is_traced_to_where_it_came_from():
    text, questions = lc.case_file(7, 8_000, count)
    recall = next(q for q in questions if q.kind == "recall")
    asking = re.search(r"PRT-\d{5}", recall.text)[0]
    own = re.search(r"€ ([\d.]+,\d{2})", next(b for b in text.split("\n\n") if f"prot. {asking} del" in b))[1]
    other = next(q.answer for q in questions if q.kind == "amount" and q.answer not in (own, recall.answer))
    assert lc.origin(recall, f"€ {own}", text) == "first hop"
    assert lc.origin(recall, other.replace(".", ""), text) == "other document"
    assert lc.origin(recall, "€ 1,00", text) == "invented"
    assert lc.origin(recall, "Non è indicato.", text) == "none"


def test_the_exact_mcnemar_p():
    assert mcnemar_p(0, 0) == 1.0
    assert mcnemar_p(5, 0) == 0.0625
    assert mcnemar_p(3, 3) == 1.0
