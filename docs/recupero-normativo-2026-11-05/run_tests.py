import sys
from pathlib import Path
sys.path[1:1]=[str(p) for p in Path('/opt/paperagent/api/venv/lib').glob('python*/site-packages')]
import pytest
raise SystemExit(pytest.main(['-q',*sys.argv[1:]]))
