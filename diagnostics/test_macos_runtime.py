"""Regressions for universal Mach-O inspection, using the real shipping guard."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASH = 'C:/Program Files/Git/bin/bash.exe' if os.name == 'nt' else shutil.which('bash')


class RuntimeTests(unittest.TestCase):
    def check(self, output, expected, inspect_status=0):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            # Place the fixture beside the stub; no shell interpolation of its contents.
            (root / 'output').write_text(output, encoding='utf-8', newline='\n')
            stub = root / 'otool'
            stub.write_text('#!/usr/bin/env bash\ncat "$(dirname "$0")/output"\n'
                            f'exit {inspect_status}\n', encoding='utf-8', newline='\n')
            stub.chmod(0o755)
            run = subprocess.run([BASH, 'paper_agent/tool/check_macos_runtime.sh', 'app with spaces/node'],
                                 cwd=ROOT, env={**os.environ, 'PATH': str(root) + os.pathsep + os.environ['PATH']},
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, expected, run.stdout + run.stderr)

    def test_universal_headers_are_not_libraries(self):
        self.check('app with spaces/node (architecture x86_64):\n'
                   '\t/usr/lib/libSystem.B.dylib (compatibility version 1.0.0, current version 1.0.0)\n'
                   'app with spaces/node (architecture arm64):\n'
                   '\t/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation (compatibility version 1.0.0)\n', 0)

    def test_external_library_on_second_architecture_is_refused(self):
        self.check('node (architecture x86_64):\n\t/usr/lib/libSystem.B.dylib (compatibility version 1.0.0)\n'
                   'node (architecture arm64):\n\t/opt/homebrew/lib/libnode.dylib (compatibility version 1.0.0)\n', 1)

    def test_inspection_failure_is_not_success(self):
        self.check('', 1, inspect_status=1)

    def test_empty_dependency_list_is_not_success(self):
        self.check('node (architecture arm64):\n', 1)


if __name__ == '__main__':
    unittest.main()
