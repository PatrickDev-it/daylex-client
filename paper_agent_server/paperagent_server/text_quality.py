"""Conservative text-layer diagnostics; absence of a flag is not an accuracy certificate."""
import re
import unicodedata


def issue(text: str) -> str:
    visible = re.sub(r"\s", "", text)
    if len(visible) < 40:
        return "sparse_text"
    invalid = sum(c == "\ufffd" or unicodedata.category(c) in {"Co", "Cc", "Cs"} for c in visible)
    if invalid / len(visible) > .02:
        return "corrupt_encoding"
    tokens = re.findall(r"\w+", text)
    if len(tokens) > 60 and sum(len(t) == 1 for t in tokens) / len(tokens) > .8:
        return "fragmented_text"
    return ""
