"""Whether a page's text layer is worth reading or should go to OCR: a conservative diagnostic, and no flag is not a
certificate of accuracy."""

import re
import unicodedata

__all__ = ["issue"]


def issue(text: str) -> str:
    """The first problem the text has: "sparse_text" (under 40 visible characters), "corrupt_encoding" (over 2%
    replacement, private-use or control characters), "fragmented_text" (over 80% one-letter words); "" for none."""
    visible = re.sub(r"\s", "", text)
    if len(visible) < 40:
        return "sparse_text"
    invalid = sum(c == "�" or unicodedata.category(c) in {"Co", "Cc", "Cs"} for c in visible)
    if invalid / len(visible) > .02:
        return "corrupt_encoding"
    tokens = re.findall(r"\w+", text)
    if len(tokens) > 60 and sum(len(t) == 1 for t in tokens) / len(tokens) > .8:
        return "fragmented_text"
    return ""
