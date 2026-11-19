"""Real filesystem checks for safe model placement; tiny bytes, no inference."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("fcntl", reason="deploy/qseries_download.py locks with fcntl: POSIX only, run on the host")
from deploy import qseries_download as download
from deploy import qseries_place as place


class PlacementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name) / 'source'
        self.dest = Path(self.temp.name) / 'destination'
        self.source.mkdir()
        self.dest.mkdir()
        self.content = b'public-model-fixture'
        self.row = {'file': 'fixture.gguf', 'bytes': len(self.content),
                    'sha256': hashlib.sha256(self.content).hexdigest()}
        (self.source / self.row['file']).write_bytes(self.content)
        self.reserve = patch.object(download, 'RESERVE_BYTES', 0)
        self.reserve.start()
        self.addCleanup(self.reserve.stop)

    def test_verified_copy_is_idempotent_and_preserves_source(self):
        place.copy_verified(self.row, self.source, self.dest)
        place.copy_verified(self.row, self.source, self.dest)
        self.assertEqual((self.dest / self.row['file']).read_bytes(), self.content)
        self.assertEqual((self.source / self.row['file']).read_bytes(), self.content)
        self.assertFalse((self.dest / 'fixture.gguf.copying').exists())

    def test_bad_source_cannot_be_published(self):
        (self.source / self.row['file']).write_bytes(b'x' * len(self.content))
        with self.assertRaisesRegex(ValueError, 'Source checksum'):
            place.copy_verified(self.row, self.source, self.dest)
        self.assertFalse((self.dest / self.row['file']).exists())

    def test_existing_wrong_destination_cannot_be_overwritten(self):
        target = self.dest / self.row['file']
        target.write_bytes(b'keep')
        with self.assertRaisesRegex(ValueError, 'refusing overwrite'):
            place.copy_verified(self.row, self.source, self.dest)
        self.assertEqual(target.read_bytes(), b'keep')

    def test_insufficient_space_does_not_start_copy(self):
        with (patch.object(download, 'require_space', side_effect=RuntimeError('space')),
              self.assertRaises(RuntimeError)):
            place.copy_verified(self.row, self.source, self.dest)
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_partial_is_restarted_but_original_is_preserved(self):
        (self.dest / 'fixture.gguf.copying').write_bytes(b'old interrupted bytes')
        place.copy_verified(self.row, self.source, self.dest)
        self.assertEqual((self.dest / self.row['file']).read_bytes(), self.content)

    def test_symlink_is_refused(self):
        target = self.dest / self.row['file']
        target.symlink_to(self.source / self.row['file'])
        with self.assertRaisesRegex(ValueError, 'symlinks'):
            place.copy_verified(self.row, self.source, self.dest)


if __name__ == '__main__':
    unittest.main()
