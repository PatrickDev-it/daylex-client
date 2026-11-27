"""An article number a reply gives is the one the open document's heading gives that subject. After sixteen turns
about other articles the 9B answered «L'art. 18 disciplina il rinnovo» with the renewal's own term (46 days): the
number came from the chat, where art. 18 had just been discussed, and the document says Art. 13 – Rinnovo."""

from daylex_server.agent.articles import misnumbered
from evals.long_chat import contract


def test_a_number_from_the_chat_given_to_a_subject_of_the_document_is_found() -> None:
    doc = contract()
    assert misnumbered("L'art. 18 disciplina il rinnovo, stabilendo un termine di 46 giorni.", doc) == [
        "«L'art. 18 disciplina il rinnovo, stabilendo un termine di 46 giorni.»: nel documento aperto «Rinnovo» "
        "è l'art. 13, mentre l'art. 18 è «Comunicazioni»"]
    assert misnumbered("L'art. 15 disciplina la sospensione: il termine è di 73 giorni.", doc) == [
        "«L'art. 15 disciplina la sospensione: il termine è di 73 giorni.»: nel documento aperto «Sospensione» "
        "è l'art. 22, mentre l'art. 15 è «Subappalto»"]


def test_a_right_number_a_cross_reference_or_a_law_is_left_alone() -> None:
    doc = contract()
    for text in ("L'art. 13 disciplina il rinnovo: il termine è di 46 giorni.",
                 "Il rinnovo è all'articolo 13, la sospensione all'art. 22.",
                 "Per il rinnovo si applica l'art. 1373 c.c.",
                 "Il rinnovo segue le regole dell'art. 18 del D.Lgs. 50/2016.",
                 "Il termine per il rinnovo è di 46 giorni.",
                 "L'art. 30 non esiste nel contratto."):
        assert misnumbered(text, doc) == [], text
    # Without numbered headings there is no number to check a subject against.
    assert misnumbered("L'art. 18 disciplina il rinnovo.", {"pages": [{"blocks": [
        {"type": "paragraph", "text": "Il rinnovo è automatico."}]}]}) == []


def test_a_subject_the_cited_article_itself_speaks_of_is_its_own() -> None:
    doc = contract()
    doc["pages"][2]["blocks"][3]["text"] = "Le comunicazioni sul rinnovo si fanno per PEC entro 61 giorni."
    assert doc["pages"][2]["blocks"][2]["text"].startswith("Art. 18 ")
    assert misnumbered("L'art. 18 disciplina le comunicazioni sul rinnovo.", doc) == []
    assert misnumbered("L'art. 18 disciplina il rinnovo.", doc) == []


def test_the_reply_goes_back_once_with_the_documents_number_and_the_answer_given_is_the_corrected_one(tmp_path) -> None:
    from test_runs import _run

    from evals.long_chat import history
    prompt = ("Quale articolo del contratto aperto disciplina il rinnovo? Indica il numero dell'articolo e il termine. "
              "Non modificare il documento.")
    events, log, model = _run(tmp_path, prompt, [
        ("text", "L'art. 18 disciplina il rinnovo, stabilendo un termine di 46 giorni."),
        ("text", "L'art. 13 disciplina il rinnovo, con un termine di 46 giorni.")],
        document=contract(), history=tuple(history(8, 13)))
    note = model.requests[1][-1]["content"]
    assert "le intestazioni del documento aperto" in note and "«Rinnovo» è l'art. 13" in note
    answer = "".join(e.get("text", "") for e in events if e["type"] == "text")
    assert "art. 13" in answer and "art. 18" not in answer
    assert log["outcome"] == "done"


def test_a_number_written_into_the_document_is_held_to_the_document_as_the_run_left_it() -> None:
    from daylex_server.agent import critique
    from daylex_server.agent.checks import Call, written_text
    doc = contract()
    wrong = Call("insert_block", {"page": 1, "position": 5, "block": {
        "type": "paragraph", "text": "Per il rinnovo si rinvia all'art. 18."}}, {"ok": True})
    assert misnumbered(written_text([wrong]), critique.apply(doc, [wrong])) == [
        "«Per il rinnovo si rinvia all'art. 18.»: nel documento aperto «Rinnovo» è l'art. 13, mentre l'art. 18 è "
        "«Comunicazioni»"]
    right = Call("insert_block", {"page": 1, "position": 5, "block": {
        "type": "paragraph", "text": "Per il rinnovo si rinvia all'art. 13."}}, {"ok": True})
    assert misnumbered(written_text([right]), critique.apply(doc, [right])) == []


def test_the_number_the_request_asks_to_cite_keeps_its_number_and_takes_its_subject() -> None:
    """long_chat in fix9: asked to cite in art. 2 the article on suspension, the 9B wrote «Per il corrispettivo il
    termine è di 13 giorni, come previsto dall'art. 22.»; told that «Corrispettivo» is art. 2, it wrote art. 2, and
    the reference the request asked for was gone. A number the request names, by itself or by its subject, stays."""
    from daylex_server.agent.articles import designated, headings
    doc = contract()
    request = ("Alla fine dell'art. 2 del contratto aperto aggiungi una frase che richiami, con il suo numero, "
               "l'articolo che disciplina la sospensione. Non cambiare altro.")
    asked = {h.key for h in designated(request, headings(doc))}
    assert asked == {"2", "22"}
    sentence = "Per il corrispettivo il termine è di 13 giorni, come previsto dall'art. 22."
    assert misnumbered(sentence, doc, asked) == [
        f"«{sentence}»: l'art. 22 («Sospensione») è quello che la richiesta chiede di richiamare: tieni il numero e "
        "dagli l'argomento della sua intestazione, perché nel documento aperto «Corrispettivo» è l'art. 2"]
    assert misnumbered(sentence, doc) == [
        f"«{sentence}»: nel documento aperto «Corrispettivo» è l'art. 2, mentre l'art. 22 è «Sospensione»"]


def test_the_self_check_keeps_the_number_the_request_asks_to_cite(tmp_path) -> None:
    from test_runs import _run
    prompt = ("Alla fine dell'art. 2 del contratto aperto aggiungi una frase che richiami, con il suo numero, "
              "l'articolo che disciplina la sospensione. Non cambiare altro.")
    wrong = "Per il corrispettivo il termine è di 13 giorni, come previsto dall'art. 22."
    _, _, model = _run(tmp_path, prompt, [
        ("tools", [("update_block", {"page": 1, "block": 4, "content": {"type": "paragraph", "text": wrong}})]),
        ("text", "Fatto.")], document=contract())
    notes = [m["content"] for request in model.requests[1:] for m in request if m["role"] in ("user", "tool")]
    note = next(n for n in notes if "chiede di richiamare" in n)
    assert "l'art. 22 («Sospensione») è quello che la richiesta chiede di richiamare" in note
    assert "Correggi il documento come indicato." in note and "Correggi il numero" not in note
