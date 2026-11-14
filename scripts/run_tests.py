"""Run downstream-only tests with explicit platform skips."""
from pathlib import Path
import os
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / 'src'), str(root / 'tests')]
# macOS /var is a symlink; upstream tests deliberately reject symlink paths.
tempfile.tempdir = str(Path(tempfile.gettempdir()).resolve())
suite = unittest.defaultTestLoader.discover(str(root / 'tests'))
result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(not result.wasSuccessful())
