"""Record unchanged invariant hook decisions for public laboratory fixtures only."""
import dataclasses
import json
import sys
from pathlib import Path
R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from paperagent_server import hooks
import uvicorn

original = hooks._reply_provenance


async def observed(phases, run, completion):
    emitted = []
    try:
        async for event in original(phases, run, completion):
            if isinstance(event, hooks.FollowUp):
                emitted.append(event.note)
            yield event
    finally:
        with (R / 'results/invariant-decisions.jsonl').open('a') as stream:
            stream.write(json.dumps({'session': run.plan.session_id, 'request': run.plan.request,
                'completion': completion.text, 'notes': emitted, 'audit': run.state.evidence_audit,
                'initial_sources': run.plan.sources, 'consulted_sources': [dataclasses.asdict(e) for e in run.state.consulted]},
                ensure_ascii=False) + '\n')


hooks.POST_REPLY_HOOKS[:] = [dataclasses.replace(h, check=observed) if h.name == 'reply_provenance' else h
                            for h in hooks.POST_REPLY_HOOKS]
uvicorn.run('paperagent_server.app:app', host='127.0.0.1', port=8788, access_log=False)
