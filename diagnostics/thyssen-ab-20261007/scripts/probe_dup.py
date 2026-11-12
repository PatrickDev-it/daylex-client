"""Read-only probe: would critique.duplicate_block refuse the run-A edits of page 1 block 1? (-B, no bytecode)"""
import json
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, r"C:\Users\Patrick\Downloads\Daylex\paper_agent_server")

from paperagent_server import critique  # noqa: E402
from paperagent_server.textmatch import fold  # noqa: E402

doc = json.load(open(sys.argv[1], encoding="utf-8"))
b1 = doc["pages"][0]["blocks"][0]["text"]
for j, other in enumerate(doc["pages"][0]["blocks"][1:], 2):
    mine = critique._shingles(fold(b1).split())
    theirs = critique._shingles(fold(other.get("text", "")).split())
    if theirs:
        print(f"p1 b1 vs p1 b{j}: jaccard={len(mine & theirs) / len(mine | theirs):.2f} contained={fold(other['text']) in fold(b1)}")
