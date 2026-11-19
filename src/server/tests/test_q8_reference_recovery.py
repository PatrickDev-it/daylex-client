"""Recovery safety checks; Linux only, no model execution or production mutations."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if sys.platform != 'win32':
    from deploy import q8_recover_reference as recovery


@unittest.skipIf(sys.platform == 'win32', 'Server-only flock controller')
class RecoverySafetyTests(unittest.TestCase):
    def test_maintenance_selection_excludes_only_experiment_dependencies(self):
        # Same override selection as installed needrestart, without restarting anything.
        program = 'our %nrconf = (override_rc => {});\n' + recovery.PROTECTION_TEXT + '''
for my $rc (@ARGV) {
    my $restart = 1;
    for my $re (sort keys %{$nrconf{override_rc}}) {
        next unless $rc =~ /$re/;
        $restart = $nrconf{override_rc}->{$re}; last;
    }
    print "$rc=$restart\\n";
}
'''
        services = ['paperagent-q8-guard.service', 'paperagent-priority.service',
                    'paperagent-q8-reference-recovery.service', 'paperagent-q8-api.service',
                    'paperagent-api.service', 'cron.service']
        result = subprocess.run(['perl', '-e', program, *services], capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.splitlines(),
                         [name + '=' + str(int(i >= 4)) for i, name in enumerate(services)])

    def test_changed_frozen_artifact_refused(self):
        with patch.object(recovery.pipeline, 'hash_file', return_value='changed'), \
                self.assertRaisesRegex(RuntimeError, 'Frozen artifact changed'):
            recovery.verify_frozen()

    def test_duplicate_recovery_refused_before_archive(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(recovery, 'ARCHIVE', Path(directory)), \
                self.assertRaisesRegex(RuntimeError, 'already prepared'):
            recovery.archive_interrupted()

    def test_cleanup_even_when_restore_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            protection = Path(directory) / 'owned.conf'
            protection.write_text(recovery.PROTECTION_TEXT)
            with patch.object(recovery, 'PROTECTION', protection), \
                    patch.object(recovery.lab, 'restore', side_effect=RuntimeError('restore failed')), \
                    self.assertRaisesRegex(RuntimeError, 'restore failed'):
                recovery.restore()
            self.assertFalse(protection.exists())

    def test_foreign_protection_not_deleted(self):
        with tempfile.TemporaryDirectory() as directory:
            protection = Path(directory) / 'foreign.conf'
            protection.write_text('foreign')
            with patch.object(recovery, 'PROTECTION', protection), \
                    self.assertRaisesRegex(RuntimeError, 'changed externally'):
                recovery.remove_protection()
            self.assertEqual(protection.read_text(), 'foreign')

    def test_archival_preserves_all_failed_and_successful_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ref = root / 'q8-reference'
            ref.mkdir()
            rows = [{'id': str(i), 'passed': i >= 38,
                     **({'exception': 'ConnectError: unavailable'} if i < 38 else {})} for i in range(96)]
            original = '\n'.join(map(json.dumps, rows))
            (ref / 'results.jsonl').write_text(original)
            for name in ('comparison.json', 'progress.json', 'restored.json', 'resources.csv',
                         'evaluation-q8-reference.log', 'paperagent-q8-api.log', 'paperagent-q8-model.log'):
                (root / name).write_text('unchanged')
            archive = root / 'archive'
            with patch.object(recovery, 'ROOT', root), patch.object(recovery, 'ARCHIVE', archive), \
                    patch.object(recovery.lab, 'record') as record:
                recovery.archive_interrupted()
            self.assertFalse(ref.exists())
            self.assertEqual((archive / 'q8-reference/results.jsonl').read_text(), original)
            self.assertEqual((archive / 'comparison.json').read_text(), 'unchanged')
            record.assert_called_once()


if __name__ == '__main__':
    unittest.main()
