"""Analyze the app and every package under packages/ with the same qualified SDK locally and in CI; never suppress
diagnostics."""
import os
import subprocess
from flutter_toolchain import ROOT, ensure_sdk

sdk = ensure_sdk()
flutter = sdk / 'bin' / ('flutter.bat' if os.name == 'nt' else 'flutter')
folders = [ROOT / 'app', *sorted(p.parent for p in (ROOT / 'packages').glob('*/pubspec.yaml'))]
failed = [f for f in folders
          if subprocess.run([str(flutter), 'analyze', '--no-pub', '--fatal-warnings', '--fatal-infos'], cwd=f).returncode]
raise SystemExit(f'analysis failed in: {", ".join(f.name for f in failed)}' if failed else 0)
