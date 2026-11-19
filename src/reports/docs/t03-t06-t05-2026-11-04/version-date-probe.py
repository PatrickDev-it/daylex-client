"""Compare the saved pre-change provenance gate with the current one on the same corpus."""
import importlib
import json
from pathlib import Path
import sys
import types
import zipfile

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / 'paper_agent_server'))
from paperagent_server.legal.library import Library

bundle = Path(__file__).resolve().parent
with zipfile.ZipFile(bundle / 'source-before.zip') as archive:
    name = next(n for n in archive.namelist() if n.endswith('/provenance.py'))
    module = types.ModuleType('paperagent_server._provenance_before')
    module.__package__ = 'paperagent_server'
    sys.modules[module.__name__] = module
    exec(compile(archive.read(name), 'saved/provenance.py', 'exec'), module.__dict__)
library = Library(root / 'paperagent-backup/t03-state/generations' /
                  '03e7ae31b200075a174522d7d1081bb4e4b1087b87f641024c63fa7b48fe1b0c/legal.sqlite')
text = ("Secondo l'art. 1 L. 742/1969 vigente al 31/07/2014, "
        'i termini erano sospesi dal 1 agosto al 15 settembre.')
result = {'claim': text, 'as_of': '2014-07-31', 'release_id': library.release_id()}
for label, implementation in [('before', module), ('after', importlib.import_module('paperagent_server.provenance'))]:
    claims = implementation.validate_claims(text, implementation.EvidenceSet(()), library=library,
                                             as_of=result['as_of'])
    result[label] = [{'status': c.status.value, 'reason': c.reason} for c in claims]
assert any(c['status'] == 'unsupported' for c in result['before'])
assert all(c['status'] == 'traceable' for c in result['after'])
(bundle / 'version-date-before-after.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(result, ensure_ascii=False))
