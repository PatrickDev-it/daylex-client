"""Local-only console fixture: synthetic users/requests; does not load or call any model."""
import dataclasses
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'paper_agent_server'))
from paperagent_server import access, app as api
from paperagent_server.config import Settings, read_env_file
from paperagent_server.operations import OperationsStore

root = Path(tempfile.mkdtemp(prefix='daylex-console-preview-'))
deploy = Path(__file__).resolve().parents[1] / 'paper_agent_server/deploy'
env = {**read_env_file(deploy / 'common.env'), **read_env_file(deploy / 'api.env'), 'API_TOKEN': 'test-host-' * 5}
app = api.create_app()
app.router.lifespan_context = __import__('contextlib').asynccontextmanager(lambda app: idle())

async def idle():
    yield

app.state.settings = dataclasses.replace(Settings.from_env(env), admin_token='preview-only-' * 4, capture_prompts=True)
app.state.operations = OperationsStore(root / 'ops.sqlite')
for i, (name, area, seconds) in enumerate([('Studio Dimostrativo Alfa','chat',12.5),('Studio Dimostrativo Beta','review',27.3)]):
    key = access.digest(f'demo-{i}')
    app.state.operations.authorize(key,name,str(i)*43,required=True)
    app.state.operations.presence(key,area,'windows' if i==0 else 'macos','0.1.0+13',True)
    for j in range(3):
        ident=app.state.operations.begin(key,name,area,'POST','/v1/agent/runs')
        app.state.operations.prompt(ident,'Esempio sintetico: quali elementi contiene un contratto?',capture=True)
        app.state.operations.finish(ident,200,seconds+j,'done')

if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app,host='127.0.0.1',port=8769,access_log=False)
