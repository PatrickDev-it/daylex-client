import json, re, shutil, sys, tempfile
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, r"C:\Users\Patrick\Downloads\Daylex\paper_agent_server")
from paperagent_server import critique, fascicolo, matrix, support
from paperagent_server.checks import Call, text_of
AB = Path(__file__).parent; S = AB.parent
PROMPT = json.loads((S / "prompt.json").read_text(encoding="utf-8"))
t = (S / "c_matrix.txt").read_text(encoding="utf-8"); m = json.JSONDecoder().raw_decode(t[t.index("{"):])[0]
calls = [json.loads(l[7:]) for l in (AB / "C_1007_chat.txt").read_text(encoding="utf-8").splitlines()
         if l.startswith("PROPS: ") and '"resultKind": "tool_call"' in l][::-1]
created = critique.apply(None, [Call(c["resultData"]["tool"], c["resultData"]["args"], {"ok": True})
                                for c in calls if c["resultData"]["tool"] == "create_document"])
print("GAPS_NOTE:\n", support.gaps_note(support.ratio_gaps(m, text_of(created)), "Cass. SU n. 38343/2014",
                                       support.standard_gap(m, text_of(created))))
print("FIRST DRAFT has 'un anno':", "un anno" in text_of(created))
root = Path(tempfile.mkdtemp(prefix="vrc_", dir=S))
try:
    st = fascicolo.Store(str(root)); st.add("c", "cass_pen_18_09_14.pdf", "application/pdf", Path(sys.argv[1]).read_bytes())
    for new in ({"cass_pen_18_09_14.pdf"}, set()):
        for b in (7000, 4250, 3500):
            _, ps = st.context("c", PROMPT, new, b, {1: "Cass. SU n. 38343/2014"})
            print(bool(new), b, re.findall(r"pdf, p\. (\d+)", ps))
finally:
    shutil.rmtree(root, ignore_errors=True)
