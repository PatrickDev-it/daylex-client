"""How long a case file the model still reads exactly: synthetic case files of a given length, questions whose answer
is one exact value, asked of the model server alone (rfc/064 §1). The length is the only variable within a run; the
model, the adapter and the cache type are the server's, so two runs on two servers compare the same questions.

    python -m evals.long_context ask URL OUT.jsonl --lengths 8000 32000 ... [--files 4] [--label L]
    python -m evals.long_context summary OUT.jsonl [OTHER.jsonl ...]

A case file is a run of documents (invoices, injunctions, hearing minutes, leases, writs, certified mails), each
with a protocol number, a date, a party, a court, an amount and, for some, the protocol of another document it
recalls, written into prose among paragraphs that carry no fact. Near-identical protocol numbers, the same party in
several documents and the same court in many are the distractors. Ten questions a file, at spread depths:
- five amounts by protocol number;
- two dates by party and kind;
- two amounts through the document another recalls;
- one count of the documents of a kind before a court.

Each question goes after the whole file in its own request, so the server reuses the file's prefix and the first
request of a file times its whole prefill. Synthetic text only. Standard library and evals.stats only."""

from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import time
import urllib.request
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

from evals.stats import mcnemar_p

KINDS = ("fattura", "decreto ingiuntivo", "verbale di udienza", "contratto di locazione", "atto di precetto", "PEC")
COURTS = ("Verona", "Padova", "Bergamo", "Lecce", "Perugia", "Ancona", "Trento", "Cagliari", "Salerno", "Pescara")
GIVEN = ("Lucia", "Marco", "Elena", "Davide", "Chiara", "Paolo", "Sara", "Luca", "Giulia", "Andrea", "Marta",
         "Stefano", "Irene", "Fabio", "Laura", "Matteo")
FAMILY = ("Ferrandi", "Bonvicini", "Carletti", "Morosini", "Valtorta", "Spadoni", "Ricciardelli", "Zanardo",
          "Pellegatti", "Orsenigo", "Tamburrini", "Lavagnoli")
FACT = {
    "fattura": "Con la fattura prot. {protocol} del {date}, emessa nei confronti di {party} e soggetta alla "
               "competenza del Tribunale di {court}, si richiede il pagamento di € {amount}.",
    "decreto ingiuntivo": "Il Tribunale di {court}, con decreto ingiuntivo prot. {protocol} del {date}, ingiunge a "
                          "{party} di pagare la somma di € {amount}, oltre interessi e spese.",
    "verbale di udienza": "Nel verbale di udienza prot. {protocol} del {date}, davanti al Tribunale di {court}, la "
                          "difesa di {party} quantifica il danno in € {amount}.",
    "contratto di locazione": "Il contratto di locazione prot. {protocol} del {date}, stipulato da {party}, fissa "
                              "il canone annuo in € {amount}; per ogni controversia è competente il Tribunale di "
                              "{court}.",
    "atto di precetto": "Con atto di precetto prot. {protocol} del {date}, notificato a {party}, si intima il "
                        "pagamento di € {amount} entro dieci giorni; è competente il Tribunale di {court}.",
    "PEC": "La PEC prot. {protocol} del {date}, inviata da {party} alla cancelleria del Tribunale di {court}, "
           "riconosce un debito residuo di € {amount}.",
}
RECALL = "Il documento richiama espressamente il prot. {protocol}."
FILLER = (
    "Le parti si danno reciprocamente atto che quanto premesso costituisce parte integrante del presente atto.",
    "La documentazione allegata è stata esaminata nel suo complesso e non presenta lacune rilevanti.",
    "Si rinvia, per quanto non espressamente previsto, alle disposizioni generali in materia.",
    "Il difensore insiste per l'accoglimento delle conclusioni già rassegnate nei precedenti scritti.",
    "Resta salva ogni ulteriore azione a tutela delle ragioni della parte istante.",
    "La comunicazione è stata trasmessa nei termini e con le modalità previste.",
    "Nessuna delle parti ha sollevato eccezioni preliminari sulla regolarità del contraddittorio.",
    "La cancelleria provvederà agli adempimenti di rito secondo l'ordine cronologico di deposito.",
    "Il giudice si riserva di provvedere all'esito della discussione orale.",
    "Si dà atto che le copie prodotte sono conformi agli originali depositati.",
    "Le spese seguono la soccombenza e sono liquidate come da separato prospetto.",
    "La parte dichiara di aver preso visione dell'informativa e di non avere osservazioni.",
    "Il termine per il deposito di memorie integrative viene fissato d'intesa tra i difensori.",
    "Si richiamano integralmente le deduzioni istruttorie formulate in atti.",
    "La presente vale anche quale formale messa in mora a ogni effetto di legge.",
    "Il consulente tecnico ha depositato la relazione nel termine assegnato.",
)
ASK = ("Il testo qui sopra è un fascicolo di documenti. Rispondi alla domanda con il solo valore richiesto, scritto "
       "come nel documento, senza spiegazioni.\n\nDomanda: ")
CHARS_PER_TOKEN = 3.6  # this Italian prose on Qwen3.5's vocabulary; the server's own count trims the file to length
AMOUNT = re.compile(r"\d[\d.]*,\d{2}")  # with or without the thousands' dots, compared without them
DATE = re.compile(r"\b\d{2}/\d{2}/\d{4}\b")
INTEGER = re.compile(r"\b\d+\b")
NUMBERS = {"uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8}


@dataclass(frozen=True)
class Document:
    kind: str
    protocol: str
    date: str
    party: str
    court: str
    amount: str
    recalls: str = ""

    def text(self, rng: random.Random) -> str:
        fact = FACT[self.kind].format(**asdict(self))
        recall = RECALL.format(protocol=self.recalls) if self.recalls else ""
        before = " ".join(rng.sample(FILLER, rng.randint(2, 5)))
        after = " ".join(rng.sample(FILLER, rng.randint(2, 6)))
        return f"{self.kind.capitalize()}\n{before} {fact} {recall} {after}".replace("  ", " ")


@dataclass(frozen=True)
class Question:
    qid: str
    kind: str  # amount, date, recall, count
    text: str
    answer: str
    depth: float  # where in the file the answering document sits, 0 to 1 (count: the mean of its documents)


def _amount(rng: random.Random) -> str:
    euros = rng.randint(150, 480_000)
    return f"{euros:,}".replace(",", ".") + f",{rng.randint(0, 99):02d}"


def documents(rng: random.Random, count: int) -> list[Document]:
    """`count` documents with unique protocols, and a near twin (two digits swapped) for some of them."""
    numbers: list[str] = []
    seen: set[str] = set()
    while len(numbers) < count:
        n = f"{rng.randint(10_000, 99_999)}"
        twin = n[:2] + n[3] + n[2] + n[4:]
        for candidate in (n, twin) if rng.random() < 0.3 and twin != n else (n,):
            if candidate not in seen and len(numbers) < count:
                seen.add(candidate)
                numbers.append(candidate)
    rng.shuffle(numbers)
    parties = [f"{rng.choice(GIVEN)} {rng.choice(FAMILY)}" for _ in range(max(4, count // 4))]
    docs = [Document(kind=rng.choice(KINDS), protocol=f"PRT-{n}", party=rng.choice(parties), court=rng.choice(COURTS),
                     date=f"{rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/{rng.randint(2019, 2025)}",
                     amount=_amount(rng)) for n in numbers]
    for i in rng.sample(range(count), count // 5):
        target = rng.randrange(count)
        if target != i:
            docs[i] = Document(**{**asdict(docs[i]), "recalls": docs[target].protocol})
    return docs


def questions(docs: list[Document], rng: random.Random) -> list[Question]:
    n = len(docs)
    at = {d.protocol: i for i, d in enumerate(docs)}
    out: list[Question] = []
    for k, depth in enumerate((0.05, 0.25, 0.5, 0.75, 0.95)):
        d = docs[min(n - 1, int(depth * n))]
        out.append(Question(f"amount{k}", "amount", f"Qual è l'importo indicato nel documento prot. {d.protocol}?",
                            d.amount, at[d.protocol] / n))
    unique = [d for d in docs if sum(o.party == d.party and o.kind == d.kind for o in docs) == 1]
    for k, d in enumerate(rng.sample(unique, min(2, len(unique)))):
        out.append(Question(f"date{k}", "date", f"In che data è datato il documento di tipo {d.kind} che riguarda "
                            f"{d.party}?", d.date, at[d.protocol] / n))
    recalling = [d for d in docs if d.recalls]
    for k, d in enumerate(rng.sample(recalling, min(2, len(recalling)))):
        target = docs[at[d.recalls]]
        out.append(Question(f"recall{k}", "recall", f"Il documento prot. {d.protocol} richiama un altro documento: "
                            "quale importo indica il documento richiamato?", target.amount, at[target.protocol] / n))
    groups: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, d in enumerate(docs):
        groups[(d.kind, d.court)].append(i)
    countable = sorted(g for g, members in groups.items() if 2 <= len(members) <= 6)
    if countable:
        kind, court = rng.choice(countable)
        members = groups[(kind, court)]
        out.append(Question("count0", "count", f"Quanti documenti di tipo {kind} riguardano il Tribunale di "
                            f"{court}? Rispondi con un numero.", str(len(members)), statistics.mean(members) / n))
    return out


def case_file(seed: int, tokens: int, count_tokens) -> tuple[str, list[Question]]:
    """A file of about `tokens` tokens by the server's count (`count_tokens`: text -> tokens) and its questions."""
    rng = random.Random(seed)
    per_doc = 120  # a first guess, corrected by the server's count
    for _ in range(4):
        count = max(6, round(tokens / per_doc))
        docs = documents(random.Random(seed), count)
        text_rng = random.Random(seed + 1)
        text = "\n\n".join(f"Documento {i + 1}. {d.text(text_rng)}" for i, d in enumerate(docs))
        measured = count_tokens(text)
        if abs(measured - tokens) <= 0.02 * tokens:
            break
        per_doc = measured / count
    return text, questions(docs, rng)


def value(kind: str, text: str) -> str | None:
    """The first value of a question's kind in `text`, as the file writes it (an amount without its dots)."""
    if kind in ("amount", "recall"):
        found = AMOUNT.findall(text)
        return found[0].replace(".", "") if found else None
    if kind == "date":
        found = DATE.findall(text)
        return found[0] if found else None
    words = re.findall(r"[a-z]+", text.lower())
    numbers = INTEGER.findall(text) or [str(NUMBERS[w]) for w in words if w in NUMBERS]
    return numbers[0] if numbers else None


def correct(question: Question, reply: str) -> bool:
    return value(question.kind, reply) == value(question.kind, question.answer) is not None


def origin(question: Question, reply: str, text: str) -> str:
    """Where a wrong amount or date came from: `none` (the reply gives none), `invented` (no document of the file
    holds it), `first hop` (a recall answered with the asking document's own amount) or `other document`."""
    given = value(question.kind, reply)
    if given is None:
        return "none"
    pattern = DATE if question.kind == "date" else AMOUNT
    holding = [b for b in text.split("\n\n") if given in {v.replace(".", "") if pattern is AMOUNT else v
                                                         for v in pattern.findall(b)}]
    if not holding:
        return "invented"
    asking = re.search(r"PRT-\d{5}", question.text)
    if question.kind == "recall" and asking and any(f"prot. {asking[0]} del" in b for b in holding):
        return "first hop"
    return "other document"


def _post(url: str, path: str, body: dict, timeout: float = 3600) -> dict:
    request = urllib.request.Request(f"{url}{path}", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def _counter(url: str):
    def count_tokens(text: str) -> int:
        return len(_post(url, "/tokenize", {"content": text})["tokens"])
    return count_tokens


def ask(url: str, out: Path, lengths: list[int], files: int, label: str, think: bool = False) -> None:
    """With `think` the model reasons before it answers (production asks without: kit.llm.NO_THINKING); the reply
    scored is the answer after the reasoning."""
    count_tokens = _counter(url)
    with out.open("a", encoding="utf-8") as sink:
        for tokens in lengths:
            for f in range(files):
                text, qs = case_file(1000 * tokens + f, tokens, count_tokens)
                for q in qs:
                    body = {"messages": [{"role": "user", "content": f"{text}\n\n{ASK}{q.text}"}],
                            "max_tokens": 48, "temperature": 0, "cache_prompt": True,
                            "chat_template_kwargs": {"enable_thinking": think}}
                    if think:  # Qwen's sampling for reasoning (greedy decoding loops), fixed by the seed
                        body |= {"max_tokens": 4096, "temperature": 0.6, "top_p": 0.95, "top_k": 20, "seed": 74}
                    started = time.monotonic()
                    try:
                        answer = _post(url, "/v1/chat/completions", body)
                        reply = answer["choices"][0]["message"].get("content") or ""
                        timings, error = answer.get("timings", {}), ""
                    except Exception as exc:  # noqa: BLE001 - a refused request is a result too
                        reply, timings, error = "", {}, f"{type(exc).__name__}: {exc}"[:300]
                    row = {"label": label, "length": tokens, "file": f, **asdict(q), "reply": reply.strip()[:200],
                           "ok": not error and correct(q, reply), "error": error,
                           "seconds": round(time.monotonic() - started, 2), "prompt_n": timings.get("prompt_n"),
                           "cache_n": timings.get("cache_n"), "prompt_ms": timings.get("prompt_ms"),
                           "predicted_n": timings.get("predicted_n"),
                           "predicted_per_second": timings.get("predicted_per_second")}
                    sink.write(json.dumps(row, ensure_ascii=False) + "\n")
                    sink.flush()
                print(f"{label} {tokens} file {f}: done", flush=True)


def summary(paths: list[Path]) -> None:
    runs = [[json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()] for p in paths]
    for path, rows in zip(paths, runs, strict=True):
        print(f"== {path.name} ({rows[0]['label'] if rows else '-'})")
        print(f"{'length':>8} {'right':>7} {'amount':>7} {'date':>5} {'recall':>6} {'count':>5} {'deep':>5}"
              f" {'prefill s':>9} {'decode t/s':>10} {'answer s':>8} {'errors':>6}")
        for length in sorted({r["length"] for r in rows}):
            mine = [r for r in rows if r["length"] == length]

            def share(kind: str, mine: list[dict] = mine) -> str:
                part = [r["ok"] for r in mine if r["kind"] == kind]
                return f"{sum(part)}/{len(part)}"

            deep = [r["ok"] for r in mine if r["depth"] >= 0.5]
            prefill = statistics.median([r["prompt_ms"] / 1000 for r in mine
                                         if r["qid"] == "amount0" and r["prompt_ms"]] or [0])
            decode = statistics.median([r["predicted_per_second"] for r in mine if r["predicted_per_second"]] or [0])
            answer = statistics.median([r["seconds"] for r in mine if r["qid"] != "amount0"] or [0])
            print(f"{length:>8} {sum(r['ok'] for r in mine):>3}/{len(mine):<3} {share('amount'):>7} {share('date'):>5}"
                  f" {share('recall'):>6} {share('count'):>5} {sum(deep):>2}/{len(deep):<2}"
                  f" {prefill:>9.1f} {decode:>10.1f} {answer:>8.1f} {sum(bool(r['error']) for r in mine):>6}")
    if len(runs) > 1:
        def key(r: dict) -> tuple:
            return r["length"], r["file"], r["qid"]
        base = {key(r): r["ok"] for r in runs[0]}
        for path, rows in zip(paths[1:], runs[1:], strict=True):
            other = {key(r): r["ok"] for r in rows}
            shared = base.keys() & other.keys()
            b = sum(base[k] and not other[k] for k in shared)
            c = sum(other[k] and not base[k] for k in shared)
            print(f"{paths[0].name} only: {b}   {path.name} only: {c}   of {len(shared)}"
                  f"   McNemar p={mcnemar_p(b, c):.2g}")


def origins(url: str, paths: list[Path]) -> None:
    """Rebuilds each file (the same seed, the tokenizer of the server at `url`) and counts, by length, where the
    wrong amounts and dates of each run came from."""
    count_tokens, files = _counter(url), {}
    for path in paths:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        tally: dict[int, Counter] = defaultdict(Counter)
        for r in rows:
            if r["ok"] or r["error"] or r["kind"] == "count":
                continue
            seed = (r["length"], r["file"])
            if seed not in files:
                files[seed] = case_file(1000 * r["length"] + r["file"], r["length"], count_tokens)[0]
            q = Question(r["qid"], r["kind"], r["text"], r["answer"], r["depth"])
            tally[r["length"]][origin(q, r["reply"], files[seed])] += 1
        print(f"== {path.name}: where the wrong amounts and dates came from")
        for length in sorted(tally):
            print(f"{length:>8}  " + "  ".join(f"{k} {n}" for k, n in sorted(tally[length].items())))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("ask", help="ask a model server the questions of files of each length")
    a.add_argument("url")
    a.add_argument("out", type=Path)
    a.add_argument("--lengths", type=int, nargs="+", required=True, help="the files' lengths, in the server's tokens")
    a.add_argument("--files", type=int, default=4, help="files per length (seeds), ten questions each")
    a.add_argument("--label", default="")
    a.add_argument("--think", action="store_true", help="let the model reason before it answers")
    s = sub.add_parser("summary", help="right answers by length and kind; with several runs, McNemar against the first")
    s.add_argument("runs", type=Path, nargs="+")
    o = sub.add_parser("origin", help="where each run's wrong values came from (rebuilds the files: needs a server)")
    o.add_argument("url")
    o.add_argument("runs", type=Path, nargs="+")
    args = p.parse_args()
    if args.command == "ask":
        ask(args.url.rstrip("/"), args.out, args.lengths, args.files, args.label or args.out.stem, args.think)
    elif args.command == "origin":
        origins(args.url.rstrip("/"), args.runs)
    else:
        summary(args.runs)


if __name__ == "__main__":
    main()
