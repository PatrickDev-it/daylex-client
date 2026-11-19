"""The word lists and the word stems every search and language check shares: the Italian function words a
search skips, the English words the logit bias pushes down, and the stem a request word is searched by. A list
here is the one copy; a check that needs fewer words takes a named subset, checked to be one by the tests."""

from __future__ import annotations

import re

ITALIAN_STOPWORDS = frozenset("""a ad al alla alle agli ai all anche avere che chi ci con cosa come cui da dal dalla
dalle dei del della delle dello degli di dopo e è ed entro era essere fa gli ha hanno i il in la le lo loro ma mi ne
nel nella nelle negli non o ogni per perché piu più può puo prima qual quale quali quando quanto quella quello questa
questo se secondo senza si sia sono su sua sue suo sul sulla tra un una uno verso""".split())
# What a request says around what it looks for: "dimmi", "cerca", "nel caso".
REQUEST_WORDS = frozenset("caso casi fare deve devono dire dimmi spiega spiegami cerca trova".split())
# The function words that tell an Italian reply (italian.not_italian): common, and none an English word.
ITALIAN_MARKERS = frozenset("il lo la le gli di del della dei delle che e è un una per con non si da al alla nel "
                            "nella sono come ma anche più questo questa ai dal sul".split())

# Pushed down by the logit bias (language.py), as the tokenizer spells them after a space.
ENGLISH_WORDS = frozenset("""the and of is are was were be been being have has had you your yours we our they their
them this that these those with for from to on at by it its will would should could can may might must shall not
which what who whom when where how why here there about into than then also only just but or if an as all any each
other some such more most very please thank thanks sorry hello yes following document page below above however
therefore because while after before between under over without within according regarding updated added changed
created replaced done let my i'm i've i'll here's there's it's don't doesn't can't won't summary note table section
letter client lawyer court""".split())
# The English words that tell an English reply: frequent, and none an Italian word.
ENGLISH_MARKERS = frozenset("the and of is are was were be have has you your we our they this that with for from to "
                            "on at by it will would should can not which what here there please thank".split())
# Italian words an English list would catch: never biased, whatever the corpus says.
ITALIAN_IN_ENGLISH = frozenset({"i", "me", "do", "a", "in", "come", "se", "no", "e", "o", "da", "per", "non", "ma",
                                "con"})

# Verbs the user writes, nouns the documents use.
VERB_NOUNS = {"opporsi": "opposizione", "opporre": "opposizione", "impugnare": "impugnazione",
              "ricorrere": "ricorso", "recedere": "recesso", "risolvere": "risoluzione",
              "licenziare": "licenziamento", "pagare": "pagamento", "notificare": "notificazione",
              "sfrattare": "sfratto", "risarcire": "risarcimento", "annullare": "annullamento",
              "sospendere": "sospensione"}


def stem(word: str) -> str:
    """The word cut to what its forms share: "ingiuntivo" -> "ingiun" (also "ingiunge", "ingiunzione"),
    "risarcimento" -> "risarcim"; a short word stays whole."""
    if len(word) > 9:
        return word[:max(6, len(word) - 4)]
    if len(word) > 7:
        return word[:-2]
    return word[:-1] if len(word) > 5 else word


MAX_QUERY_CHARS = 1000


def fts_query(text: str, skip: frozenset[str] = ITALIAN_STOPWORDS, synonyms: dict[str, str] | None = None,
              max_chars: int = MAX_QUERY_CHARS) -> str:
    """An FTS5 query for the text: its words but `skip`, each turned into its `synonyms` noun, as stem prefixes
    joined by OR. Cut by whole terms: a cut inside a quoted term is an FTS5 syntax error, not a shorter query."""
    words = []
    for word in re.findall(r"[a-zà-ÿ']{3,}", text.lower().replace("'", " ")):
        if word in skip:
            continue
        word = (synonyms or {}).get(word, word)
        cut = stem(word)
        words.append(f'"{cut}"*' if cut != word else f'"{word}"')
    terms, size = [], 0
    for term in dict.fromkeys(words):
        size += len(term) + 4
        if size > max_chars:
            break
        terms.append(term)
    return " OR ".join(terms)


# "NOTE RISERVATE DEL CLIENTE (solo per lo studio): ..." opens a section that runs until the next header in
# capitals or the paragraph that asks for the work. A section about the plan or the strategy is the studio's own
# reasoning - made of the law the atto cites anyway - so it is kept out of the public facts but yields no markers.
PRIVATE_HEAD = re.compile(r"riservat|confidenzial|solo per (?:lo studio|noi|l'avvocato)|uso interno|"
                           r"non (?:divulg|comunic|rivel)", re.IGNORECASE)
PLAN_HEAD = re.compile(r"piano|strateg", re.IGNORECASE)

# Words too common to tell a confidential fact from a public one.
COMMON_WORDS = frozenset("""
che per non del della dello delle dei degli dal dalla dai dalle nel nella nei nelle sul sulla sui sulle una uno gli
con tra fra suo sua suoi sue loro poi già più era erano sia due tre anche ancora perché quando dove come cosa cose
molto poco tutto tutti tutte sempre mai solo invece però quindi mentre dopo prima senza sono essere stato stata stati
state avere aveva avevano hanno abbiamo questo questa questi queste quello quella quelli quelle nostro nostra nostri
nostre vostro cliente clienti anno anni mese mesi giorno giorni tempo parte parti fatto fatti caso modo vuole vogliono
vorrebbe potrebbe dovrebbe pensa pensano ritiene sembra società causa altro altra altri altre ogni nessun nessuno
alcun alcuno alcuna stesso stessa qui ora oggi bene male vero vera fare fatta detto detta già circa
dell nell sull dall all coll quell dagli dalle agli alle allo alla negli sugli email mail pec telefono euro
""".split())


# Words every request about law has: searched, they match every article.
_LEGAL_WORDS = frozenset("norma norme articolo articoli legge codice prevede previsto".split())


def legal_query(text: str) -> str:
    """The FTS query for the norms and the rulings."""
    return fts_query(text, ITALIAN_STOPWORDS | REQUEST_WORDS | _LEGAL_WORDS, VERB_NOUNS)
