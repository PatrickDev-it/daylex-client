"""Controller safety tests: no inference, no system service mutations."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if sys.platform != 'win32':
    from deploy import production_hold as hold
    from deploy import q8_lab as lab
    from deploy import qseries_pipeline as pipeline
    from deploy import qseries_probe as probe


@unittest.skipIf(sys.platform == 'win32', 'Dedicated Linux controller')
class ControllerSafetyTests(unittest.TestCase):
    def test_context_cannot_reuse_legacy_root_or_unit_names(self):
        with self.assertRaises(ValueError):
            lab.configure(Path('/srv/paperagent/experiments/q8-20261104'), 'paperagent-qseries')
        with self.assertRaises(ValueError):
            lab.configure(Path('/srv/paperagent/experiments/new'), 'paperagent-q8')
        with self.assertRaises(ValueError):
            lab.configure(Path('/etc'), 'paperagent-qseries')

    def test_new_context_changes_all_lab_unit_names(self):
        with patch.object(lab, 'ROOT'), patch.object(lab, 'PREFIX'), patch.object(lab, 'LAB_UNITS'):
            lab.configure(Path('/srv/paperagent/experiments/qseries-20261105/comparativo/screening'), 'paperagent-qseries')
            self.assertEqual(lab.name('guard'), 'paperagent-qseries-guard')
            self.assertTrue(all(n.startswith('paperagent-qseries-') for n in lab.LAB_UNITS))

    def test_persistent_hold_overrides_old_active_initial_state(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'config-hashes.json').write_text('{}')
            (root / 'initial-state.json').write_text(json.dumps({'paperagent-api': True, 'paperagent-llm': True}))
            with patch.object(lab, 'ROOT', root), patch.object(lab, 'held', return_value=True), \
                    patch.object(lab, 'stop') as stop, patch.object(lab, 'run') as run, patch.object(lab, 'wait_health') as health:
                lab.restore()
            run.assert_not_called()
            health.assert_not_called()
            stop.assert_any_call('paperagent-api', 'paperagent-llm')
            self.assertTrue(json.loads((root / 'restored.json').read_text())['production_held_off'])

    def test_existing_guard_not_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'config-hashes.json').write_text('{}')
            with patch.object(lab, 'ROOT', root), patch.object(lab, 'held', return_value=True), \
                    patch.object(lab, 'active', side_effect=lambda n: n == lab.name('guard')), \
                    patch.object(lab, 'unit') as unit, self.assertRaisesRegex(RuntimeError, 'already exists'):
                lab.offline(restore_command='owned-command')
            unit.assert_not_called()

    def test_stopping_a_deactivating_model_waits_for_systemd(self):
        with patch.object(lab.subprocess, 'run') as command, patch.object(lab, 'run') as stop:
            command.return_value.stdout = 'deactivating\n'
            lab.stop('paperagent-qseries-model')
            stop.assert_called_once_with('systemctl', 'stop', 'paperagent-qseries-model')

    def test_changed_frozen_cases_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            execution = Path(directory) / 'execution.json'
            execution.write_text('{"files": {}}')
            plan = {'stages': {'screening': {'cases_sha256': 'expected'}}}
            with patch.object(pipeline, 'EXECUTION', execution), patch.object(pipeline, 'require_hold'), \
                    patch.object(pipeline, 'digest', return_value='changed'), \
                    self.assertRaisesRegex(RuntimeError, 'Frozen cases'):
                pipeline.verify_inputs(plan)

    def test_cleanup_keeps_persistent_hold_even_when_restore_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / 'permanent.json'
            marker.write_text('keep')
            protection = root / 'temporary.conf'
            protection.write_text(pipeline.PROTECTION_TEXT)
            with patch.object(pipeline, 'RUN', root), patch.object(pipeline, 'PROTECTION', protection), \
                    patch.object(hold, 'HOLD', marker), patch.object(lab, 'restore', side_effect=RuntimeError('failed')), \
                    self.assertRaises(RuntimeError):
                pipeline.restore()
            self.assertFalse(protection.exists())
            self.assertEqual(marker.read_text(), 'keep')

    def test_memory_gate_rejects_swap_oom_low_margin_and_reduced_context(self):
        sample = {'gpu_free_mib': 2048, 'gpu_used_mib': 14000, 'VmSwap_kib': 0,
                  'VmLck_kib': 100, 'VmRSS_kib': 200, 'memory_events': {'oom': '0', 'oom_kill': '0'}}
        slots = [{'n_ctx': 32768}]
        log = 'offloaded 60/65 layers to GPU'
        self.assertTrue(probe.verify_memory([sample], {}, slots, log)['passed'])
        for change in ({'VmSwap_kib': 1}, {'gpu_free_mib': 1023}, {'memory_events': {'oom': '1'}}, {'VmLck_kib': 0}):
            self.assertFalse(probe.verify_memory([{**sample, **change}], {}, slots, log)['passed'])
        self.assertFalse(probe.verify_memory([sample], {}, [{'n_ctx': 4096}], log)['passed'])

    def test_hold_install_is_idempotent_and_only_stops_production(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / 'hold.json'
            with patch.object(hold, 'HOLD', marker), patch.object(hold, 'SYSTEMD', root), \
                    patch.object(hold.os, 'geteuid', return_value=0), patch.object(hold.subprocess, 'run') as run, \
                    patch.object(hold.subprocess, 'check_output', return_value='inactive\n'):
                hold.install()
                first = hashlib.sha256(marker.read_bytes()).hexdigest()
                hold.install()
                self.assertEqual(first, hashlib.sha256(marker.read_bytes()).hexdigest())
            calls = [call.args[0] for call in run.call_args_list]
            self.assertTrue(all(call[1] in ('stop', 'daemon-reload') for call in calls))
            for name in hold.UNITS:
                self.assertIn(str(marker), (root / (name + '.service.d/90-daylex-production-hold.conf')).read_text())


if __name__ == '__main__':
    unittest.main()
