import re, sys
sys.path.insert(0, r"C:\Users\Patrick\Downloads\Daylex\paper_agent_server")
from paperagent_server import playbooks, precedents, critique, analysis

base = r"C:\Users\Patrick\AppData\Local\Temp\claude\c--Users-Patrick-Downloads-Daylex\9b53e0c8-fa3d-45fd-abb1-850e60249cd9\scratchpad\ab\A_1005_chat.txt"
txt = open(base, encoding="utf-8").read()
body = txt.split("=== TURNS ===", 1)[0]
prompts = [m.group(1).strip() for m in re.finditer(r"--- \[user\][^\n]*\n(.*?)\nPROPS:", body, re.S)][::-1]
title = "Memoria strategica per il processo di incendio mortale"
said = []
for i, p in enumerate(prompts):
    t = "" if i == 0 else title
    sel = playbooks.select(p, t)
    conv = "\n".join(said + [p])
    inv = len(precedents._INVOKED.findall(conv))
    ch = len(precedents._CHALLENGED.findall(conv))
    crit = critique.critique_of(p, said)
    print(i, repr(p[:50]), [s.key for s in sel], "invoked", inv, "challenged", ch, "critique", bool(crit),
          "wants_analysis", analysis.wants_analysis(p), "len", len(p))
    print("   select without title:", [s.key for s in playbooks.select(p, "")])
    said.append(p)
