"""Pages read with OCR: the lawyer is told to check them, the model is told to report them as read (rfc/002)."""

from daylex_server.agent.context import SYSTEM_PROMPT
from daylex_server.casefile import fascicolo
from daylex_server.casefile.fascicolo import Extracted, Store

OCR_FOR_THE_LAWYER = "1 pagine lette con OCR (cifre e nomi da verificare)"


def _scanned(monkeypatch, tmp_path) -> dict:
    page = "Fattura n. 123 del 4 marzo 2024, importo 1.250,00 euro, Rossi Mario."
    read = [{"page": 1, "method": "ocr", "status": "read", "chars": len(page), "confidence": None, "reason": ""}]
    monkeypatch.setattr(fascicolo, "extract_file",
                        lambda *_: Extracted([page], scanned=1, notes=["pagina 2 non letta"], quality=read))
    return Store(str(tmp_path)).add("s", "fattura.pdf", "application/pdf", b"%PDF scanned", added=0)


def test_the_app_still_gets_the_ocr_warning_as_it_was(monkeypatch, tmp_path):
    card = _scanned(monkeypatch, tmp_path)
    assert card["notes"] == [OCR_FOR_THE_LAWYER, "pagina 2 non letta"]


def test_the_model_reads_the_ocr_note_calm_and_apart_from_the_warnings(monkeypatch, tmp_path):
    line = _scanned(monkeypatch, tmp_path)["line"]
    assert "da verificare" not in line
    assert "nota: 1 pagine lette con OCR: riporta cifre e nomi come sono" in line
    assert "ATTENZIONE: pagina 2 non letta" in line


def test_the_prompt_asks_for_a_flag_only_when_the_case_file_contradicts_itself():
    assert "sembrano incoerenti, segnalalo" not in SYSTEM_PROMPT
    assert "solo quando due punti del fascicolo si contraddicono" in SYSTEM_PROMPT
