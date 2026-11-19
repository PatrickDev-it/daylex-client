"""Admission, reuse and transport policy for legal sources; unknown means denied."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from urllib.parse import urlsplit

NORMATTIVA_API = "https://api.normattiva.it/t/normattiva.api/bff-opendata/v1/api/v1"
CODICI_URL = (f"{NORMATTIVA_API}/collections/download/collection-preconfezionata"
              "?nome=Codici&formato=AKN&formatoRichiesta=V")
CORTE_URL = "https://dati.cortecostituzionale.it/opendata/distribuzione/pronunce/P_json2001_oggi.zip"
NORMATTIVA_SITE = "https://www.normattiva.it/uri-res/N2Ls?"
CORTE_SITE = "https://www.cortecostituzionale.it/actionSchedaPronuncia.do?param_ecli="
CELLAR = "https://publications.europa.eu/resource/"
RAW_SOURCES = {"codici.akn.zip": "normattiva-codici", "extras.json": "normattiva-api",
               "corte.json.zip": "corte-costituzionale"}
RAW_FILES = tuple(RAW_SOURCES)


@dataclass(frozen=True)
class Source:
    key: str
    publisher: str
    prefixes: tuple[str, ...]
    terms: str
    licence: str
    attribution: str
    temporal_policy: str
    index: bool = True
    training: str = "not_qualified"
    redistribute: str = "conditional_on_attribution_and_licence"
    provider_quota: int | None = None
    # Operational bounds, NOT a statement of the provider's allowed quota.
    min_interval_s: float = 1.0
    max_bytes: int = 150 * 1024 * 1024
    checked_on: str = "2026-11-04"

    def check_url(self, url: str) -> None:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.username or parsed.password or parsed.fragment
                or not any(url.startswith(prefix) for prefix in self.prefixes)):
            raise ValueError(f"source endpoint not admitted: {self.key}")


_NORM = {"publisher": "Normattiva / IPZS", "prefixes": (NORMATTIVA_API + "/",),
         "terms": "https://dati.normattiva.it/Dati-disponibili", "licence": "CC-BY-4.0",
         "attribution": "Normattiva – Istituto Poligrafico e Zecca dello Stato",
         "temporal_policy": "explicit point-in-time request; verify returned version; fetched_at is not validity"}
SOURCES = (
    Source("normattiva-codici", **_NORM), Source("normattiva-api", **_NORM),
    Source("normattiva-export", **_NORM),
    Source("corte-costituzionale", "Corte costituzionale", ("https://dati.cortecostituzionale.it/opendata/",),
           "https://dati.cortecostituzionale.it/Scarica_i_dati/Scarica_i_dati", "CC-BY-SA-3.0",
           "Corte costituzionale – Open Data", "decision and filing dates; no legislative validity",
           redistribute="attribution_sharealike_changes_disclosed"),
    Source("eu-cellar", "Publications Office of the European Union", (CELLAR,),
           "https://eur-lex.europa.eu/content/legal-notice/legal-notice.html?locale=en",
           "CC-BY-4.0 consolidated texts; CC0-1.0 metadata; legal documents reuse with exceptions",
           "European Union, EUR-Lex / Publications Office; Italian text; extraction by Daylex",
           "latest available consolidated date <= requested date, else original explicitly labelled"),
)


def admitted(key: str) -> Source:
    source = next((s for s in SOURCES if s.key == key and s.index), None)
    if source is None:
        raise ValueError(f"source not admitted: {key}")
    return source


def record() -> list[dict]:
    return [asdict(s) for s in SOURCES]


def article_url(urn: str, number: str) -> str:
    if urn.startswith("celex:"):
        return "https://eur-lex.europa.eu/legal-content/IT/TXT/?uri=CELEX:" + urn[6:] + "#art_" + number
    return f"{NORMATTIVA_SITE}{urn}~art{number}" if urn.startswith("urn:nir:") else ""
