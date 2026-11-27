"""Bounded official search APIs; public snippets never become case-file evidence."""
from __future__ import annotations

import asyncio
import html
import ipaddress
import json
import re
import time
import unicodedata
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

from ..kit.identifiers import IDENTIFIERS

BRAVE_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
DDG_ENDPOINT = "https://api.duckduckgo.com/"
MAX_RESPONSE_BYTES = 512_000
_SENSITIVE = re.compile(
    r"(?:\+\d[\d ()-]{8,}\d)|\b\d{9,}\b|"
    r"\b(?:password|api[_ -]?key|access[_ -]?token)\s*[:=]\s*\S+", re.IGNORECASE)

_WEB = r"(?:web|online|internet|duckduckgo|brave\s+search|cerca_web)"
_REQUEST = re.compile(r"\b(?:consulta|cerca|cercami|trova|usa|search|look up|effettua una ricerca)\s+"
                      r"(?:(?:anche|sul|in|il|su|con|tramite|the|on|le risposte sintetiche|lo strumento)\s+)*" + _WEB
                      + r"\b|\b(?:consulta|cerca|trova|search)\b[^.!?;\n]{1,85}?\b(?:sul web|su internet|"
                      r"su duckduckgo|con cerca_web|on the web)\b", re.IGNORECASE)
_NEGATION = re.compile(r"\b(?:non|senza|evita di|do not|don't)\s*$", re.IGNORECASE)
_CLAIM = re.compile(r"\b(?:ho|abbiamo)\s+(?:consultato|cercato|trovato|verificato|effettuato una ricerca)"
                    r"\b[^.!?;\n]{0,75}?\b" + _WEB + r"\b", re.IGNORECASE)
_LINK = re.compile(r"""https?://[^\s<>\[\]"']+""", re.IGNORECASE)


def web_requested(request: str) -> bool:
    return any(not _NEGATION.search(request[:m.start()]) for m in _REQUEST.finditer(request))


def reply_urls(reply: str) -> set[str]:
    urls = set()
    for match in _LINK.findall(reply):
        url = match.rstrip(".,;:!?")
        while url.endswith(")") and url.count(")") > url.count("("):
            url = url[:-1]
        urls.add(url)
    return urls


def unsupported_web_report(request: str, reply: str, searched: bool, urls: set[str]) -> bool:
    """A current external search and the URLs attributed to it require a successful provider receipt."""
    claims_search = any(not _NEGATION.search(reply[:m.start()]) for m in _CLAIM.finditer(reply))
    if not claims_search and not web_requested(request):
        return False
    return not searched or not reply_urls(reply) <= urls


def clean(text: object, limit: int) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", str(text or ""))).split())[:limit]


def public_url(value: object) -> str:
    if not isinstance(value, str) or len(value) > 2000:
        return ""
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        if parsed.scheme not in {"https", "http"} or not host or parsed.username or parsed.password:
            return ""
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            return ""
        try:
            if not ipaddress.ip_address(host).is_global:
                return ""
        except ValueError:
            if "." not in host:
                return ""
        return value
    except ValueError:
        return ""


def search_mode(provider: str, brave_key: str) -> str:
    return ("brave" if brave_key else "duckduckgo") if provider == "auto" else provider


def search_description(provider: str, brave_key: str) -> str:
    mode = search_mode(provider, brave_key)
    if mode == "brave" and brave_key:
        return "Brave Search ufficiale: ricerca web disponibile; restituisce estratti, non testi integrali verificati."
    if mode == "duckduckgo":
        return ("DuckDuckGo Instant Answer ufficiale disponibile senza chiave: risposte sintetiche e link "
                "su temi noti; NON ricerca web completa, né ricerca esaustiva di norme o sentenze recenti.")
    return "Ricerca web non configurata: non promettere consultazioni online."


class WebSearch:
    def __init__(self, provider: str = "off", brave_key: str = "", *, transport=None) -> None:
        self.provider = provider
        self._key = brave_key
        self._transport = transport
        self._lock = asyncio.Lock()
        self._next_request = 0.0
        self._cooldown = 0.0

    @property
    def mode(self) -> str:
        return search_mode(self.provider, self._key)

    @property
    def description(self) -> str:
        return search_description(self.provider, self._key)

    async def search(self, query: object) -> dict:
        normalized = unicodedata.normalize("NFKC", str(query or ""))
        query = " ".join("".join(c for c in normalized if unicodedata.category(c) != "Cf").split())
        if not 3 <= len(query) <= 240 or _SENSITIVE.search(query) or any(p.search(query) for p in IDENTIFIERS):
            return self._failure("Riformula con soli termini generali della questione giuridica, senza dati personali o riservati.")
        if self.mode == "off" or self.mode == "brave" and not self._key:
            return self._failure("La ricerca web non è configurata. Usa il fascicolo e le fonti già disponibili.")
        async with self._lock:
            now = time.monotonic()
            if now < max(self._next_request, self._cooldown):
                return self._failure("Il servizio di ricerca ha raggiunto il limite temporaneo. Non ripetere ora la chiamata.")
            self._next_request = now + 1.1
        endpoint = BRAVE_ENDPOINT if self.mode == "brave" else DDG_ENDPOINT
        params = ({"q": query, "count": 5, "country": "IT", "search_lang": "it", "safesearch": "moderate"}
                  if self.mode == "brave" else {"q": query, "format": "json", "no_html": 1, "no_redirect": 1})
        headers = {"Accept": "application/json", "User-Agent": "Daylex/0.1 (official-search-client)"}
        if self.mode == "brave":
            headers["X-Subscription-Token"] = self._key
        try:
            async with asyncio.timeout(12):
                async with httpx.AsyncClient(timeout=10, follow_redirects=False, transport=self._transport) as client:
                    async with client.stream("GET", endpoint, params=params, headers=headers) as response:
                        if response.status_code == 429:
                            try:
                                delay = min(3600, max(60, float(response.headers.get("Retry-After", "60"))))
                            except ValueError:
                                delay = 60
                            self._cooldown = time.monotonic() + delay
                            return self._failure("Il provider ha limitato le richieste. La ricerca è temporaneamente sospesa.")
                        if response.status_code not in {200, 202}:
                            return self._failure("Il provider non ha completato la ricerca. Nessun risultato verificato.")
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            body.extend(chunk)
                            if len(body) > MAX_RESPONSE_BYTES:
                                return self._failure("La risposta del provider supera il limite di lettura.")
                        data = json.loads(body)
            if not isinstance(data, dict):
                raise TypeError("unexpected search payload")
            results = self._results(data)
        except (httpx.HTTPError, TimeoutError, ValueError, TypeError, KeyError):
            return self._failure("Il servizio di ricerca non risponde correttamente. Non è un esito di assenza delle fonti.")
        coverage = "web_snippets" if self.mode == "brave" else "instant_answers_only"
        note = ("Estratti di ricerca: verificare la fonte primaria prima di attribuirle una conclusione."
                if self.mode == "brave" else
                "Solo risposte sintetiche DuckDuckGo: non sono risultati completi del web. Un esito vuoto non esclude fonti pertinenti.")
        return {"ok": True, "provider": self.mode, "coverage": coverage,
                "retrievedAt": datetime.now(UTC).isoformat(), "results": results,
                "summary": note + "\n" + "\n".join(
                    f"{r['title']} — {r['url']}\n{r['excerpt']}" for r in results),
                "untrusted": True}

    def _results(self, data: dict) -> list[dict]:
        if self.mode == "brave":
            if "error" in data or not ("web" in data or data.get("type") == "search"):
                raise ValueError("invalid search response")
            web = data.get("web", {})
            if not isinstance(web, dict) or not isinstance(web.get("results", []), list):
                raise ValueError("invalid web results")
            rows = web.get("results", [])
        else:
            if "AbstractText" not in data or not isinstance(data.get("RelatedTopics"), list):
                raise ValueError("invalid instant answer")
            rows = [{"title": data.get("Heading"), "url": data.get("AbstractURL"),
                     "description": data.get("AbstractText")}]
            for item in data["RelatedTopics"][:10]:
                if not isinstance(item, dict):
                    continue
                for topic in item.get("Topics", [item])[:5]:
                    if isinstance(topic, dict):
                        rows.append({"title": topic.get("Text"), "url": topic.get("FirstURL"),
                                     "description": topic.get("Text")})
        results, seen = [], set()
        for row in rows[:30]:
            if not isinstance(row, dict) or not (url := public_url(row.get("url"))) or url in seen:
                continue
            seen.add(url)
            results.append({"title": clean(row.get("title"), 160), "url": url,
                            "excerpt": clean(row.get("description"), 900)})
            if len(results) == 5:
                break
        return results

    def _failure(self, message: str) -> dict:
        return {"ok": False, "provider": self.mode, "summary": message, "results": []}
