"""Sintesi di un'uscita di probe_g.py: la lettura intera (1 striscia) contro le N strisce, pagina per pagina.
Uso: python3 strisce_sintesi.py real.jsonl"""
import json
import sys
from collections import defaultdict

by_page = defaultdict(dict)
for line in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(line)
    by_page[r["page"]][r["strips"]] = r

modes = sorted({n for runs in by_page.values() for n in runs})
for n in modes:
    runs = [runs[n] for runs in by_page.values() if n in runs]
    said_read = [r for r in runs if set(r["said"]) <= {"read", "empty"}]  # nessuna striscia segnala la pagina
    print(f"{n} strisce: {len(runs)} pagine, chiavi esatte {sum(r['exact'] for r in runs)}/{sum(r['keys'] for r in runs)}, "
          f"alterate {sum(r['altered'] for r in runs)}, mancanti {sum(r['missing'] for r in runs)} "
          f"(su pagine dette read {sum(r['missing'] for r in said_read)}), "
          f"righe intere {sum(r['whole'] for r in runs)}/{sum(r['rows'] for r in runs)}, "
          f"s/pagina {sum(sum(r['seconds']) for r in runs) / len(runs):.1f}")
for n in modes[1:]:
    pairs = [(runs[modes[0]], runs[n]) for runs in by_page.values() if modes[0] in runs and n in runs]
    print(f"{n} strisce contro {modes[0]}: pagine migliori {sum(b['exact'] > a['exact'] for a, b in pairs)}, "
          f"peggiori {sum(b['exact'] < a['exact'] for a, b in pairs)}, uguali {sum(b['exact'] == a['exact'] for a, b in pairs)}")
