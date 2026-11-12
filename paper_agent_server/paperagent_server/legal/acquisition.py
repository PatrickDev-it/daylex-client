"""Official Normattiva export and CELLAR adapters, checkpointed outside request serving."""

from __future__ import annotations

import hashlib
import io
import json
import re
import time
import urllib.error
import urllib.request
import zipfile
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET

from ..canonical import canonical
from .build import _codici, _split_heading, clean
from .catalog import NUMBER_PATTERN, AcquisitionAct, num_key
from .jobs import Jobs, RetryLater
from .registry import CELLAR, NORMATTIVA_API, admitted
from .temporal import iso
from .temporal import validate as validate_version


def https(url: str) -> str:
    # CELLAR publishes HTTP identifiers; the same official resource has HTTPS transport.
    return url.replace("http://publications.europa.eu/resource/", CELLAR, 1)


def retry_delay(value: str | None) -> float:
    if value:
        if value.isdigit():
            return max(1, float(value))
        try:
            return max(1, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
        except (ValueError, TypeError):
            pass
    return 30


def request(jobs: Jobs, job: str, source: str, step: str, url: str, *,
            payload: dict | None = None, accept: str = "application/json", checkpoint: bool = True) -> tuple[bytes, dict]:
    policy = admitted(source)
    url = https(url)
    policy.check_url(url)
    if checkpoint and (cached := jobs.get(job, step)) is not None:
        return cached

    class Redirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            newurl = https(newurl)
            policy.check_url(newurl)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    headers = {"User-Agent": "Daylex-legal-library/2 (official open-data batch client)",
               "Accept": accept, "Accept-Language": "ita" if source == "eu-cellar" else "it"}
    if payload is not None:
        headers["Content-Type"] = "application/json"
    time.sleep(policy.min_interval_s)
    req = urllib.request.Request(url, data=canonical(payload) if payload is not None else None, headers=headers)
    try:
        try:
            response = urllib.request.build_opener(Redirect()).open(req, timeout=180)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            status = response.code
            if status in (429, 529) or status >= 500:
                raise RetryLater(f"HTTP {status}", retry_delay(response.headers.get("Retry-After")))
            if status not in (200, 202, 300, 303):
                raise ValueError(f"source HTTP {status}: {source}/{step}")
            body = response.read(policy.max_bytes + 1)
            if len(body) > policy.max_bytes:
                raise ValueError("source response exceeds byte limit")
            metadata = {"source": source, "url": url, "request": payload, "status": status,
                        "retrieved_at": datetime.now(UTC).isoformat(),
                        "content_type": response.headers.get("Content-Type"),
                        "etag": response.headers.get("ETag"),
                        "last_modified": response.headers.get("Last-Modified")}
            if location := response.headers.get("x-ipzs-location"):
                policy.check_url(location)
                metadata["location"] = location
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise RetryLater(f"transport failure: {type(exc).__name__}") from exc
    if checkpoint:
        jobs.put(job, step, body, metadata)
    return body, metadata


def normattiva(jobs: Jobs, job: str, source: str, spec: dict) -> dict:
    kind, dated, number = spec["identifier"].rsplit("_", 2)
    payload = {"formato": "AKN", "tipoRicerca": "A", "richiestaExport": "V",
               "parametriRicerca": {"denominazioneAtto": kind, "numeroProvvedimento": int(number),
                                    "annoProvvedimento": int(dated[:4]), "vigenza": spec["as_of"],
                                    "limitaAnniVigenza": False}}
    token_raw, _ = request(jobs, job, source, "request", NORMATTIVA_API + "/ricerca-asincrona/nuova-ricerca",
                           payload=payload)
    token = token_raw.decode().strip()
    if not re.fullmatch(r"[a-f0-9-]{36}", token):
        raise ValueError("invalid export token")
    complete = jobs.get(job, "export-ready")
    if complete is None:
        body, metadata = request(jobs, job, source, "poll",
                                 NORMATTIVA_API + "/ricerca-asincrona/check-status/" + token, checkpoint=False)
        state = json.loads(body)
        if metadata["status"] != 303:
            if state.get("stato") in (0, 1, 2):
                raise RetryLater("official export processing", 30)
            raise ValueError(f"official export failed: state {state.get('stato')}")
        if state.get("totAtti") != 1 or state.get("attiElaborati") != 1:
            raise ValueError("export must contain exactly the requested act")
        jobs.put(job, "export-ready", body, metadata)
        complete = body, metadata
    body, metadata = request(jobs, job, source, "archive", complete[1]["location"], accept="application/zip")
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        names = [n for n in archive.namelist() if n.endswith(".xml")]
        if (len(names) != 1 or not names[0].startswith(spec["identifier"] + "/")
                or "VIGENZA_" + spec["as_of"] not in names[0]):
            raise ValueError("export identity/version differs from requested point-in-time")
        if sum(i.file_size for i in archive.infolist()) > admitted(source).max_bytes:
            raise ValueError("expanded archive exceeds limit")
        if archive.testzip() is not None:
            raise ValueError("export CRC failed")
    sha = hashlib.sha256(body).hexdigest()
    acts = list(_codici(jobs.blob(sha)))
    if not acts or not any(a["key"] == spec["key"] for a, _ in acts):
        raise ValueError("export contains no requested act")
    for act, articles in acts:
        act["source"] = source
        validate_articles(articles)
    return {"acts": acts, "version": spec["as_of"], "temporal_kind": "point_in_time"}


def validate_articles(articles: list[dict]) -> None:
    nums = [a["num"] for a in articles]
    if not nums or len(nums) != len(set(nums)) or any(not a["text"].strip() for a in articles):
        raise ValueError("empty or duplicate article extraction")


def formex_articles(body: bytes) -> list[dict]:
    root = ET.fromstring(body)
    # Walk the enacting terms, but never treat articles quoted inside an amendment as independent units.
    terms = root.find(".//ENACTING.TERMS")
    if terms is None:
        return []
    articles = []

    def text(node):
        return clean(" ".join(node.itertext())) if node is not None else ""

    def walk(node):
        if node.tag == "ARTICLE":
            label = text(node.find("TI.ART"))
            if not re.fullmatch(r"Articolo\s+" + NUMBER_PATTERN, label, re.IGNORECASE):
                raise ValueError("unsupported Formex article heading")
            articles.append({"num": num_key(label), "label": label, "rubrica": text(node.find("STI.ART")),
                             "text": "\n".join(text(c) for c in node if c.tag not in ("TI.ART", "STI.ART"))})
        else:
            for child in node:
                walk(child)

    walk(terms)
    return articles


def xhtml_articles(body: bytes) -> list[dict]:
    root = ET.fromstring(body)
    articles = []
    for node in root.iter():
        if not re.fullmatch(r"art_\d+[a-z]*(?:\.\d+)*", node.get("id", "")):
            continue
        heading = next((c for c in node if c.get("class") == "title-article-norm"), None)
        if heading is None:
            continue
        label = clean(" ".join(heading.itertext()))
        if not re.fullmatch(r"Articolo\s+" + NUMBER_PATTERN, label, re.IGNORECASE):
            raise ValueError("CELLAR document language/heading mismatch")
        title = next((c for c in node if c.get("class") == "eli-title"), None)
        # The amendment markers describe the source's editorial apparatus, not operative words.
        for parent in node.iter():
            for child in list(parent):
                if child.get("class") == "modref":
                    parent.remove(child)
        text = "\n".join(clean(" ".join(c.itertext())) for c in node if c is not heading and c is not title)
        articles.append({"num": num_key(label), "label": label,
                         "rubrica": clean(" ".join(title.itertext())) if title is not None else "", "text": text})
    return articles


def cellar(jobs: Jobs, job: str, source: str, spec: dict) -> dict:
    celex = spec["identifier"]
    notice, _ = request(jobs, job, source, "notice", CELLAR + "celex/" + celex,
                        accept="application/xml;notice=tree")
    work = ET.fromstring(notice).find("WORK")
    if work is None:
        raise ValueError("missing CELLAR work metadata")
    pattern = re.compile(r"http[s]?://publications.europa.eu/resource/celex/(0" + re.escape(celex[1:]) + r"-(\d{8}))$")
    versions = {}
    for link in work:
        if link.tag == "RESOURCE_LEGAL_BASIS_FOR_ACT_CONSOLIDATED":
            values = [v.text or "" for v in link.iter("VALUE")]
            for value in link.iter("VALUE"):
                match = pattern.fullmatch(value.text or "")
                if match and match[2] <= spec["as_of"].replace("-", ""):
                    # The work CELEX URI can lack a language negotiation mapping even when the
                    # Italian manifestation is explicitly present in the publisher's notice.
                    suffix = "/" + celex[1:] + "%2F" + match[2] + ".ITA.fmx4"
                    italian = [v for v in values if v.endswith(suffix)]
                    if len(italian) == 1:
                        versions[match[1]] = italian[0]
    version = max(versions) if versions else celex
    uri = CELLAR + "celex/" + version
    media = "application/xhtml+xml" if versions else "application/xml;type=fmx4"
    step = "manifestation-" + hashlib.sha256((uri + media).encode()).hexdigest()[:12]
    data, metadata = request(jobs, job, source, step, uri,
                             accept=media)
    bodies = [data]
    if metadata["status"] == 300:
        root = ET.fromstring(data)
        links = sorted({a.get("href") for a in root.iter("a") if a.get("href")})
        if not links or len(links) > 30:
            raise ValueError("ambiguous CELLAR manifestation")
        bodies = [request(jobs, job, source, "item-" + hashlib.sha256(link.encode()).hexdigest()[:12],
                          link, accept="application/xml;type=fmx4")[0]
                  for i, link in enumerate(links)]
    parse = xhtml_articles if versions else formex_articles
    candidates = [articles for body in bodies if (articles := parse(body))]
    if len(candidates) != 1:
        raise ValueError("CELLAR must return one Italian enacting text")
    articles = candidates[0]
    validate_articles(articles)
    consolidated = version.startswith("0")
    stamp = version[-8:] if consolidated else ""
    as_of = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}" if stamp else ""
    act = {"key": spec["key"], "title": spec["key"], "urn": "celex:" + version,
           "kind": "Reg. UE" if celex[5] == "R" else "Dir. UE", "number": str(int(celex[6:])),
           "year": int(celex[1:5]), "part": "", "vigenza": as_of or "originale",
           "source": source, "main": 1}
    return {"acts": [(act, articles)], "version": version,
            "temporal_kind": "consolidated" if consolidated else "original",
            "document_date": work.findtext("WORK_DATE_DOCUMENT/VALUE"),
            "validity_certified": False}


def normattiva_article(jobs: Jobs, job: str, spec: dict) -> dict:
    """One official article observation with source-reported textual validity, never inferred applicability."""
    as_of, number = iso(spec["as_of"]), num_key(spec["num"])
    urn = spec["urn"]
    identity = re.fullmatch(r"urn:nir:stato:[a-z.]+:(\d{4})-(\d{2})-(\d{2});(\d+)(?::[1-9]\d*)?", urn)
    constitution = urn == 'urn:nir:stato:costituzione:1947-12-27'
    if not (identity or constitution) or not re.fullmatch(NUMBER_PATTERN, number):
        raise ValueError("unsupported article identity")
    endpoint = NORMATTIVA_API + "/atto/dettaglio-atto-urn"
    body, metadata = request(jobs, job, "normattiva-api", "article", endpoint,
                             payload={"urn": urn + "~art" + number + "!vig=" + as_of})
    response = json.loads(body)
    data = response.get("data") or {}
    article = data.get("atto") or {}
    if data.get("lista") and spec.get("published_on"):
        published = tuple(map(int, iso(spec["published_on"]).split("-")))
        candidates = [a for a in data["lista"]
                      if tuple(a.get(k) for k in ("annoGU", "meseGU", "giornoGU")) == published]
        article = candidates[0] if len(candidates) == 1 else {}
    if response.get("success") is not True or not article.get("articoloHtml"):
        raise ValueError("missing or ambiguous official article")
    fields = ("annoProvvedimento", "meseProvvedimento", "giornoProvvedimento", "numeroProvvedimento")
    if constitution:
        # This official endpoint returns zero act numbers for the Constitution; its GU identifies it.
        valid_identity = (article.get('tipoProvvedimentoCodice') == 'COS'
                          and tuple(article.get(k) for k in ('annoGU', 'meseGU', 'giornoGU', 'numeroGU'))
                          == (1947, 12, 27, 298))
    else:
        valid_identity = tuple(article.get(f) for f in fields) == tuple(map(int, identity.groups()))
    if not valid_identity:
        raise ValueError("official act identity differs")
    label, rubrica, text = _split_heading(clean(re.sub(r"<[^>]+>", "\n", article["articoloHtml"])))
    if num_key(label) != number:
        raise ValueError("official article number differs")

    def stamp(value: str) -> str:
        return iso(f"{value[:4]}-{value[4:6]}-{value[6:8]}")

    end = article.get("articoloDataFineVigenza")
    r = validate_version({"schema": 1, "act": spec["key"], "num": number, "label": label, "rubrica": rubrica,
                          "title": article["titolo"], "urn": urn, "text": text, "as_of": as_of,
                          "valid_from": stamp(article["articoloDataInizioVigenza"]),
                          "valid_to": stamp(end) if end and end != "99999999" else None,
                          "checked_on": metadata["retrieved_at"][:10], "retrieved_at": metadata["retrieved_at"],
                          "source": "normattiva-api", "endpoint": endpoint,
                          "source_sha256": hashlib.sha256(body).hexdigest(),
                          "text_sha256": hashlib.sha256(text.encode()).hexdigest()})
    return {"acts": [], "versions": [r], "version": as_of, "temporal_kind": "article_interval"}


def acquire(jobs: Jobs, job: str, source: str, spec: dict) -> dict:
    if source == "normattiva-api" and spec.get("mode") == "article":
        result = normattiva_article(jobs, job, spec)
    elif source == "normattiva-export":
        result = normattiva(jobs, job, source, spec)
    elif source == "eu-cellar":
        result = cellar(jobs, job, source, spec)
    else:
        raise ValueError("unsupported acquisition source/mode")
    jobs.put(job, "parsed", canonical(result), {"source": source, "parser": spec["parser"]})
    return {"key": spec["key"], "version": result["version"], "temporal_kind": result["temporal_kind"],
            "articles": sum(len(articles) for _, articles in result["acts"]),
            "versions": len(result.get("versions", []))}


def specification(act: AcquisitionAct, as_of: str) -> dict:
    date.fromisoformat(as_of)
    return {"key": act.key, "identifier": act.identifier, "as_of": as_of, "parser": 1}
