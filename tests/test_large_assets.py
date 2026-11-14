from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rsi_atlas.core.inputs import catalog
from rsi_atlas.core.storage import copy_exact, manifest


class LargeAssetTests(unittest.TestCase):
    def test_copy_has_independent_writes_and_equal_initial_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'source'
            source.mkdir()
            (source / 'weights.bin').write_bytes(b'original model payload')
            target = root / 'target'
            copy_exact(source, target)
            self.assertEqual(manifest(source), manifest(target))
            (target / 'weights.bin').write_bytes(b'new model payload')
            self.assertEqual((source / 'weights.bin').read_bytes(), b'original model payload')

    def test_catalog_summarizes_binary_without_reading_payloads(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'task.md').write_text('All samples required.')
            data = root / 'assets' / 'training'
            data.mkdir(parents=True)
            for index in range(100):
                (data / (str(index) + '.JPEG')).write_bytes(b'image payload')
            with patch('rsi_atlas.core.inputs.sha', side_effect=AssertionError('Context indexes must not read asset contents')):
                result = catalog(root)
            self.assertEqual(result['binary_file_count'], 100)
            self.assertEqual(len(result['binary_file_examples']), 64)
            self.assertFalse(result['binary_examples_complete'])
            self.assertFalse(result['binary_contents_hashed_for_catalog'])
            self.assertEqual(result['binary_groups']['assets/training']['files'], 100)
            self.assertEqual(result['text_files'][0]['path'], 'task.md')


if __name__ == '__main__':
    unittest.main()
