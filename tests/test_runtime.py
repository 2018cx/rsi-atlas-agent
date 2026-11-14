import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from rsi_atlas.core.execution import DockerRunner
from rsi_atlas.core.storage import read_json, reject_credentials
from helpers import PROJECT, protocol

class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.config = read_json(PROJECT / 'examples/config.docker.cpu.json')
    def tearDown(self):
        self.temporary.cleanup()
    def test_container_command_has_only_allowed_mounts_and_no_network(self):
        program = self.root / 'program'
        program.mkdir()
        (program / 'train.py').write_text('print(1)')
        public = self.root / 'public'
        public.mkdir()
        commands = []

        class Process:
            returncode = 0

            def poll(self):
                return 0

        def launch(command, **kwargs):
            commands.append(command)
            return Process()

        def run(command, **kwargs):
            commands.append(command)
            return subprocess.CompletedProcess(command, 0, stdout='sha256:' + 'a' * 64 + '\n', stderr='')

        with patch('rsi_atlas.core.execution.subprocess.run', side_effect=run), patch('rsi_atlas.core.execution.subprocess.Popen', side_effect=launch):
            output = DockerRunner(self.config).run(self.root / 'task/jobs/train', program, 'train.py', {'/public': public}, protocol()['train_budget'])
        command = next(command for command in commands if command[:2] == ['docker', 'run'])
        for argument in ['--network=none', '--read-only', '--cap-drop=ALL', '--security-opt=no-new-privileges', '--user=65534:65534']:
            self.assertIn(argument, command)
        self.assertFalse(any('/truth' in argument for argument in command))
        self.assertTrue(any(command[:3] == ['docker', 'rm', '-f'] for command in commands))
        self.assertEqual(read_json(output.parent / 'receipt.json')['status'], 'completed')
    def test_credential_material_rejected_without_echo(self):
        token = 'ak-' + 'x' * 40
        with self.assertRaises(ValueError) as caught:
            reject_credentials(token, 'material.txt')
        self.assertNotIn(token, str(caught.exception))
