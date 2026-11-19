"""Q5 scope and destructive-boundary checks; no production files or services touched."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path

if sys.platform != 'win32':
    from deploy import qseries_scope as scope


@unittest.skipIf(sys.platform == 'win32', 'Dedicated Linux scope controller')
class ScopeTests(unittest.TestCase):
    def test_subset_cannot_change_case_runtime_or_verifier_rules(self):
        plan = {'models': [{'variant': name, 'path': name} for name in scope.ALLOWED + scope.EXCLUDED],
                'runtime': {'args': ['fixed']}, 'stages': {'cases': 'fixed-hash'}, 'verifier': 'fixed'}
        original = copy.deepcopy(plan)
        reduced = scope.subset(plan)
        self.assertEqual(plan, original)
        self.assertEqual(tuple(r['variant'] for r in reduced.pop('models')), scope.ALLOWED)
        original.pop('models')
        self.assertEqual(reduced, original)

    def test_unknown_or_reordered_inventory_refused(self):
        with self.assertRaisesRegex(ValueError, 'inventory'):
            scope.subset({'models': [{'variant': name} for name in reversed(scope.ALLOWED + scope.EXCLUDED)]})

    def test_deletion_refuses_symlink_outside_directory_and_wrong_size(self):
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            directory = parent / 'approved'
            directory.mkdir()
            model = directory / 'weights.gguf'
            model.write_bytes(b'weights')
            self.assertEqual(scope.checked_file(model, directory, 7)['bytes'], 7)
            with self.assertRaisesRegex(ValueError, 'identity'):
                scope.checked_file(model, directory, 8)
            with self.assertRaisesRegex(ValueError, 'path'):
                scope.checked_file(model, parent, 7)
            link = directory / 'redirected.gguf'
            link.symlink_to(model)
            with self.assertRaisesRegex(ValueError, 'path'):
                scope.checked_file(link, directory, 7)
            self.assertEqual(model.read_bytes(), b'weights')

    def test_shared_inode_refused_before_deletion(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            model = directory / 'weights.gguf'
            model.write_bytes(b'weights')
            (directory / 'other.gguf').hardlink_to(model)
            with self.assertRaisesRegex(ValueError, 'identity'):
                scope.checked_file(model, directory, 7)
            self.assertTrue(model.exists())


if __name__ == '__main__':
    unittest.main()
