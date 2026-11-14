import json
import os
from pathlib import Path
import signal
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from rsi_atlas.core.agent import CodexAgent
from rsi_atlas.core.agent_capture import run_captured
from rsi_atlas.core.bounded_capture import BoundedCapture
from rsi_atlas.core.contracts import CONFIG, validate
from rsi_atlas.core.storage import read_json


@unittest.skipUnless(sys.platform == 'linux', 'Preallocated pipe capture requires Linux')
class AgentCaptureTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'prompt.md').write_text('capture engineering fixture')

    def run_child(self, code, timeout=10, reserve=0):
        return run_captured([sys.executable, '-c', code], {'PATH': os.environ['PATH']},
                            self.root, timeout, reserve)

    def test_combined_exact_boundary_preserves_binary_bytes(self):
        process, receipt = self.run_child(
            "import os; os.write(1,b'\\x00'*(16*1024**2)); os.write(2,b'\\xff'*(16*1024**2))")
        self.assertEqual(process.returncode, 0)
        self.assertEqual((self.root / 'trajectory.jsonl').read_bytes(), b'\x00' * (16 * 1024 ** 2))
        self.assertEqual((self.root / 'stderr.log').read_bytes(), b'\xff' * (16 * 1024 ** 2))
        self.assertEqual(sum(receipt['written_bytes'].values()), 32 * 1024 ** 2)
        self.assertEqual(receipt['preallocated_bytes'], 64 * 1024 ** 2)
        self.assertLessEqual(receipt['peak_accounted_disk_bytes'], 64 * 1024 ** 2)

    def test_fast_overflow_fails_before_excess_is_written(self):
        with self.assertRaisesRegex(RuntimeError, 'before write'):
            self.run_child("import os; chunk=b'x'*65536\nwhile True: os.write(1,chunk)")
        receipt = read_json(self.root / 'receipt.json')
        self.assertTrue(receipt['worker_started'])
        self.assertLessEqual(sum(receipt['log_capture']['written_bytes'].values()), 32 * 1024 ** 2)
        self.assertNotEqual(receipt['status'], 'completed')

    def test_reserve_failure_never_starts_child(self):
        with patch('rsi_atlas.core.bounded_capture.shutil.disk_usage', return_value=SimpleNamespace(free=1)):
            with self.assertRaisesRegex(RuntimeError, 'before preallocation'):
                self.run_child("from pathlib import Path; Path('unexpected').touch()", reserve=1)
        self.assertFalse((self.root / 'unexpected').exists())
        self.assertFalse(read_json(self.root / 'receipt.json')['worker_started'])

    def test_timeout_kills_process_group_and_records_cost(self):
        with self.assertRaisesRegex(RuntimeError, 'time budget'):
            self.run_child("import os,time; from pathlib import Path; Path('pid').write_text(str(os.getpid())); time.sleep(20)", timeout=.3)
        receipt = read_json(self.root / 'receipt.json')
        self.assertEqual(receipt['status'], 'budget_exhausted')
        self.assertGreater(receipt['stage_seconds'], 0)
        with self.assertRaises(ProcessLookupError):
            os.kill(int((self.root / 'pid').read_text()), 0)

    def test_leader_exit_does_not_leave_pipe_holder(self):
        process, receipt = self.run_child(
            "import os,time; from pathlib import Path\n"
            "child=os.fork()\n"
            "if child == 0: time.sleep(30)\n"
            "else: Path('child_pid').write_text(str(child)); print('complete',flush=True)", timeout=3)
        self.assertEqual(process.returncode, 0)
        child = Path('/proc') / (self.root / 'child_pid').read_text()
        if child.exists():
            self.assertIn((child / 'stat').read_text().rsplit(')', 1)[1].split()[0], ['Z', 'X'])
        self.assertEqual((self.root / 'trajectory.jsonl').read_bytes(), b'complete\n')

    def test_cancellation_is_preserved_with_failure_receipt(self):
        with patch.object(BoundedCapture, 'pump', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_child('import time; time.sleep(30)')
        self.assertEqual(read_json(self.root / 'receipt.json')['error'], 'KeyboardInterrupt')

    def test_cli_execute_redacts_without_expanding_capture(self):
        fake = self.root / 'fake.py'
        fake.write_text("import json,os,sys\nfrom pathlib import Path\n"
                        "Path(sys.argv[sys.argv.index('--output-last-message')+1]).write_text('{}')\n"
                        "print(json.dumps({'type':'turn.completed','message':os.environ['TEST_CAPTURE_KEY']}))\n"
                        "print(os.environ['TEST_CAPTURE_KEY'],file=sys.stderr)\n")
        (self.root / 'schema.json').write_text('{}')
        config = {'api_key_env': 'TEST_CAPTURE_KEY', 'codex_command': [sys.executable, str(fake)],
                  'model': 'openai/gpt-6-astra', 'base_url': 'http://invalid.example',
                  'agent_timeout_seconds': 10, 'max_response_bytes': 1024}
        agent = CodexAgent(config, self.root)
        with patch.dict(os.environ, {'TEST_CAPTURE_KEY': 'xy'}):
            self.assertEqual(agent.execute(self.root, 'unused', False), {})
        receipt = read_json(self.root / 'receipt.json')
        for stream, name in [('stdout', 'trajectory.jsonl'), ('stderr', 'stderr.log')]:
            data = (self.root / name).read_bytes()
            self.assertNotIn(b'xy', data)
            self.assertEqual(len(data), receipt['log_capture']['written_bytes'][stream])
        self.assertEqual((self.root / 'stderr.log').read_bytes(), b'**\n')

    def test_nonzero_exit_preserves_complete_logs(self):
        process, receipt = self.run_child("import sys; print('failed',file=sys.stderr); sys.exit(7)")
        self.assertEqual(process.returncode, 7)
        self.assertEqual((self.root / 'stderr.log').read_bytes(), b'failed\n')
        self.assertEqual(receipt['written_bytes']['stderr'], 7)


class AgentCaptureConfigurationTests(unittest.TestCase):
    def test_agent_reserve_is_optional_nonnegative_integer(self):
        config = read_json(Path(__file__).resolve().parents[1] / 'examples/config.docker.cpu.json')
        validate(CONFIG, config)
        for value in [0, 8 * 1024 ** 3]:
            validate(CONFIG, dict(config, agent_log_reserve_bytes=value))
        for value in [-1, True, 1.5, '1', None]:
            with self.assertRaises(Exception):
                validate(CONFIG, dict(config, agent_log_reserve_bytes=value))

    def test_capture_filenames_cannot_escape_or_alias(self):
        for filenames in [{'stdout': '../outside', 'stderr': 'stderr.log'},
                          {'stdout': 'same', 'stderr': 'same'},
                          {'stdout': 'C:\\escape', 'stderr': 'stderr.log'}]:
            with self.assertRaises(ValueError):
                BoundedCapture('.', filenames=filenames)


if __name__ == '__main__':
    unittest.main()
