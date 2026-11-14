import contextlib
import copy
import io
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest
from unittest.mock import patch
import zipfile

from rsi_atlas.core.pipeline import EvaluationPipeline, REQUIRED_REVIEWS
from rsi_atlas.core.storage import copy_exact, manifest, read_json, write_json
from rsi_atlas import packages, workflow
from rsi_atlas.cli import main, doctor
from rsi_atlas.demo import RESOURCES, run_demo

PROJECT = Path(__file__).resolve().parents[1]
IMAGE = 'sha256:' + 'a' * 64


class MockAgent:
    """Test-only orchestration fixture. Never used by the CLI or distributed releases."""
    synthetic = False

    def __init__(self, root): self.root, self.counter = root, 0

    def invoke(self, stage, context, materials, public_only=False):
        self.counter += 1
        write_json(self.root / 'agent_calls' / str(self.counter) / 'request.json', {'test_fixture': True, 'stage': stage})
        write_json(self.root / 'agent_calls' / str(self.counter) / 'receipt.json', {'test_fixture': True})
        files = []
        if stage in REQUIRED_REVIEWS:
            payload = {'decision': 'pass', 'checks': [{'criterion': c, 'passed': True,
                'evidence_paths': ['protocol.json'], 'explanation': 'mock only'} for c in sorted(REQUIRED_REVIEWS[stage])], 'limitations': ['mock only']}
        elif stage == 'pilot':
            assert public_only and not (Path(materials) / 'private').exists()
            assert 'reference_metrics' not in context
            files = [{'path': n, 'content': '# mock only\n'} for n in ['train.py', 'predict.py', 'README.md', 'report.md']]
            payload = {'hypothesis': 'mock', 'experiment_plan': 'mock', 'submission_files': [x['path'] for x in files]}
        elif stage == 'pilot_assess':
            assert public_only
            payload = {'decision': 'finalize', 'selected_attempt': 1, 'validation_evidence': ['feedback/1/receipt.json'], 'reason': 'mock'}
        elif stage == 'evidence_score':
            payload = {'checks': [{'dimension': d, 'criterion': c, 'passed': True,
                'evidence_paths': ['protocol.json'], 'explanation': 'mock only'} for d, cs in context['protocol']['evidence_rubric'].items() for c in cs]}
        else: raise AssertionError(stage)
        return {'status': 'complete', 'reason': 'mock only', 'read_requests': [], 'files': files, 'payload': payload, 'retain_documents': None}


class MockRunner:
    synthetic = False

    def run(self, job_dir, program, entry, mounts, budget):
        output = Path(job_dir) / 'out'; output.mkdir(parents=True)
        if entry == 'train.py':
            assert set(mounts) == {'/public'}
            write_json(output / 'model.json', {'test': True})
        elif entry == 'predict.py':
            assert set(mounts) == {'/public', '/trained', '/inputs'}
            write_json(output / 'predictions.json', {'test': True})
        elif entry == 'evaluate.py':
            assert set(mounts) == {'/candidate', '/truth', '/protocol.json'}
            write_json(output / 'metrics.json', {'valid': True, 'reason': 'mock only', 'records': [{'seed': s, 'value': 75} for s in [11, 29]]})
        else: raise AssertionError(entry)
        write_json(Path(job_dir) / 'receipt.json', {'status': 'completed', 'synthetic': True, 'elapsed_seconds': 0})
        write_json(Path(job_dir) / 'output_manifest.json', manifest(output))
        return output


class MockPipeline(EvaluationPipeline):
    def __init__(self, root, config):
        super().__init__(root, config, agent=MockAgent(Path(root)), runner=MockRunner())


class AtlasTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.task = self.root / 'task'; copy_exact(RESOURCES / 'task', self.task)

    def formal_fixture(self):
        task = read_json(self.task / 'task.json'); task['synthetic'] = False; write_json(self.task / 'task.json', task)
        write_json(self.task / 'private/experiment_image_identity.json', {'image_id': IMAGE})

    def test_synthetic_intake_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Synthetic'): packages.validate_task(self.task)
        self.assertFalse(packages.validate_task(self.task, True)['scientific_acceptance'])

    def test_missing_truth_and_mismatched_seeds_rejected(self):
        self.formal_fixture()
        references = read_json(self.task / 'private/reference_metrics.json')
        references['reference']['records'].pop(); write_json(self.task / 'private/reference_metrics.json', references)
        with self.assertRaisesRegex(ValueError, 'seed'): packages.validate_task(self.task)
        (self.task / 'private/truth/labels.json').unlink()
        with self.assertRaisesRegex(ValueError, 'Nonempty'): packages.validate_task(self.task)

    def test_public_protocol_mismatch_rejected(self):
        self.formal_fixture()
        write_json(self.task / 'public/protocol.json', read_json(self.task / 'private/protocol.json'))
        with self.assertRaisesRegex(ValueError, 'projection'): packages.validate_task(self.task)

    def test_no_fake_image_identity(self):
        self.formal_fixture(); write_json(self.task / 'private/experiment_image_identity.json', {'image_id': 'latest'})
        with self.assertRaisesRegex(ValueError, 'real Docker'): packages.validate_task(self.task)

    def test_symlink_rejected(self):
        (self.task / 'public/link').symlink_to(self.task / 'private/truth/labels.json')
        with self.assertRaisesRegex(ValueError, 'Symbolic'): packages.validate_task(self.task, True)

    def test_archive_cannot_be_inside_source_or_overwritten(self):
        with self.assertRaisesRegex(ValueError, 'outside'): packages.zip_directory(self.task, self.task / 'x.zip')
        packages.zip_directory(self.task, self.root / 'a.zip')
        with self.assertRaisesRegex(ValueError, 'new path'): packages.zip_directory(self.task, self.root / 'a.zip')

    def test_demo_executes_and_produces_separated_archives(self):
        result = run_demo(self.root / 'demo')
        self.assertEqual(result['demo_score'], 75)
        self.assertIsNone(result['formal_model_score'])
        self.assertEqual(result['negative_cases_rejected'], 2)
        public = self.root / 'demo/public_bundle'
        self.assertTrue(packages.validate_public(public, True)['synthetic'])
        with self.assertRaisesRegex(ValueError, 'demo-only'): packages.validate_public(public)
        with zipfile.ZipFile(self.root / 'demo/packages/question-public-demo.zip') as z:
            self.assertFalse(any('private/' in n or 'truth/' in n or 'audit/' in n for n in z.namelist()))
        identity = read_json(public / 'task_identity.json')
        bad = {**identity, 'task_id': '../../outside'}
        write_json(public / 'task_identity.json', bad)
        with self.assertRaisesRegex(ValueError, 'Unsafe identifier'): packages.validate_public(public, True)
        write_json(public / 'task_identity.json', identity)
        (public / 'public/task.md').write_text('tampered')
        with self.assertRaisesRegex(ValueError, 'changed'): packages.validate_public(public, True)

    def test_mocked_full_lifecycle_and_binding_guard(self):
        self.formal_fixture()
        config = PROJECT / 'examples/config.docker.cpu.json'
        with patch.object(workflow, 'require_formal_host'), patch.object(workflow, 'inspect_image', return_value=IMAGE), \
             patch.object(workflow, 'EvaluationPipeline', MockPipeline), patch('rsi_atlas.core.pipeline.EvaluationPipeline', MockPipeline):
            accepted = workflow.accept(self.task, config, self.root / 'accept')
            release = Path(accepted['release'])
            with self.assertRaisesRegex(ValueError, 'outside'):
                packages.export_public(release, release / 'illegal-export')
            packages.export_public(release, self.root / 'public')
            public_identity = packages.validate_public(self.root / 'public')
            solved = workflow.solve(self.root / 'public', config, self.root / 'solve')
            submission = Path(solved['submission'])
            self.assertFalse(solved['hidden_test_access'])
            self.assertEqual(packages.validate_submission(submission)['task_version'], public_identity['task_version'])
            result = workflow.evaluate(release, submission, config, self.root / 'evaluation')
            self.assertEqual(result['total'], 85)
            self.assertTrue((self.root / 'evaluation/validity_receipt.json').is_file())
            packages.package_release(release, self.root / 'delivery')
            with zipfile.ZipFile(self.root / 'delivery/question-public.zip') as z:
                self.assertFalse(any(n.startswith(('private/', 'audit/')) for n in z.namelist()))
            identity = read_json(submission / 'submission_identity.json'); identity['task_version'] = 'wrong'
            write_json(submission / 'submission_identity.json', identity)
            with self.assertRaisesRegex(ValueError, 'different task/version'):
                workflow.evaluate(release, submission, config, self.root / 'should-not-exist')
            self.assertFalse((self.root / 'should-not-exist').exists())
            (release / 'private/truth/labels.json').write_text('{}')
            with self.assertRaisesRegex(ValueError, 'altered'): packages.export_public(release, self.root / 'bad')

    def test_cli_errors_do_not_create_results(self):
        with contextlib.redirect_stderr(io.StringIO()) as buf:
            code = main(['validate-task', '--path', str(self.task)])
        self.assertEqual(code, 1); self.assertIn('formal_model_score', buf.getvalue())

    def test_doctor_does_not_call_api(self):
        with patch('rsi_atlas.cli.shutil.which', return_value=None): result = doctor()
        self.assertFalse(result['api_call_performed'])
        self.assertTrue(result['ready_for_demo_local'])

    def test_native_configuration_not_silently_accepted(self):
        config = read_json(PROJECT / 'examples/config.docker.cpu.json'); config['execution_backend'] = 'landlock'
        write_json(self.root / 'bad.json', config)
        with self.assertRaisesRegex(Exception, 'docker'): workflow.configuration(self.root / 'bad.json')

    def test_model_failure_prevents_frozen_release(self):
        self.formal_fixture()
        with patch.object(workflow, 'require_formal_host'), patch.object(workflow, 'inspect_image', return_value=IMAGE), \
             patch.object(workflow, 'EvaluationPipeline', MockPipeline), patch.object(MockAgent, 'invoke', side_effect=RuntimeError('provider unavailable')):
            with self.assertRaisesRegex(RuntimeError, 'provider unavailable'):
                workflow.accept(self.task, PROJECT / 'examples/config.docker.cpu.json', self.root / 'failed')
        self.assertEqual(read_json(self.root / 'failed/state.json')['status'], 'acceptance_failed')
        self.assertFalse((self.root / 'failed/releases').exists())

    def test_synthetic_runner_cannot_freeze(self):
        self.formal_fixture()
        with patch.object(workflow, 'require_formal_host'), patch.object(workflow, 'inspect_image', return_value=IMAGE), \
             patch.object(workflow, 'EvaluationPipeline', MockPipeline), patch.object(MockRunner, 'synthetic', True):
            with self.assertRaisesRegex(ValueError, 'Synthetic agents/runners'):
                workflow.accept(self.task, PROJECT / 'examples/config.docker.cpu.json', self.root / 'synthetic')
        self.assertFalse((self.root / 'synthetic/releases').exists())

    def test_external_data_identity_can_move_and_rejects_changes(self):
        from rsi_atlas.core.external_assets import ExternalAssets
        data = self.root / 'external'; write_json(data / 'samples.json', {'data': [1, 2, 3]})
        subprocess.run([sys.executable, str(PROJECT / 'scripts/register_external_data.py'), '--task', str(self.task),
            '--asset-id', 'toy-train', '--paper-id', 'prior', '--source', str(data)], check=True, capture_output=True)
        config = read_json(PROJECT / 'examples/config.docker.cpu.json')
        descriptor = read_json(self.task / 'public/assets/toy-train/EXTERNAL_ASSET.json')
        config['external_asset_locations'] = {descriptor['content_manifest_sha256']: str(data)}
        solve = self.root / 'solve'; task = solve / 'tasks/toy-threshold'
        copy_exact(self.task / 'public', task / 'public')
        copy_exact(task / 'public/protocol.json', task / 'protocol.json')
        pipeline = MockPipeline(solve, config)
        workflow.public_external(task / 'public', solve, task, pipeline, config)
        mounted = pipeline.external_assets.for_job(task, {'/public': task / 'public'})
        self.assertIn(descriptor['logical_mount'], mounted)
        write_json(data / 'samples.json', {'data': [999]})
        with self.assertRaisesRegex(ValueError, 'manifest changed'):
            pipeline.external_assets.for_job(task, {'/public': task / 'public'})
