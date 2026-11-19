"""Lab-only trace for the three public synthetic smoke questions. Never installed in production."""
import dataclasses
import json
from pathlib import Path
from paperagent_server import hooks
from paperagent_server.app import app  # noqa: F401
OUT=Path('/srv/paperagent/experiments/retrieval-20261105/results/api-claim-diagnostics.jsonl')
original=hooks.review_claims
async def traced(text,plan,state,store,library):
    results=await original(text,plan,state,store,library)
    if plan.session_id.startswith('rfc034-final-'):
        with OUT.open('a') as stream:
            stream.write(json.dumps({'session':plan.session_id,'text':text,
                                    'claims':[dataclasses.asdict(r) for r in results]},ensure_ascii=False)+'\n')
    return results
hooks.review_claims=traced
