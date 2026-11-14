import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from rsi_atlas.cli import parser
from rsi_atlas.core.agent import CodexAgent
from rsi_atlas.core.contracts import CONFIG, PAYLOADS, response_schema, validate
from rsi_atlas.core.pipeline import EvaluationPipeline
from rsi_atlas.core.storage import read_json
from helpers import PROJECT


class ScopeTests(unittest.TestCase):
    def test_only_downstream_stages_and_prompts_exist(self):
        from rsi_atlas.core.agent import PROMPTS
        expected = {'audit', 'pilot', 'pilot_assess', 'pilot_review', 'evidence_score'}
        self.assertEqual(set(PAYLOADS), expected)
        self.assertEqual({p.stem for p in PROMPTS.glob('*.md')}, expected | {'common'})

    def test_generation_requests_rejected_before_creating_run(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            agent = CodexAgent(read_json(PROJECT / 'examples/config.docker.cpu.json'), root / 'run')
            for stage in ['select', 'evidence', 'design', 'implement', 'calibrate', 'package']:
                with self.subTest(stage=stage):
                    with self.assertRaisesRegex(ValueError, 'Unsupported downstream stage'):
                        response_schema(stage)
                    with self.assertRaisesRegex(ValueError, 'Unsupported downstream stage'):
                        agent.invoke(stage, {}, root)
            self.assertFalse((root / 'run').exists())

    def test_whole_pipeline_methods_are_absent(self):
        for name in ['create', 'run', 'build_task', 'verify_inputs']:
            self.assertFalse(hasattr(EvaluationPipeline, name))

    def test_cli_has_no_generation_entrypoint(self):
        for command in ['init', 'run', 'select', 'design', 'implement', 'calibrate']:
            with self.subTest(command=command), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as result: parser().parse_args([command])
                self.assertEqual(result.exception.code, 2)

    def test_generation_config_fields_are_not_accepted(self):
        base = read_json(PROJECT / 'examples/config.docker.cpu.json')
        validate(CONFIG, base)
        for name in ['max_candidates', 'max_implementation_attempts']:
            with self.assertRaises(Exception): validate(CONFIG, {**base, name: 1})

    def test_missing_existing_evaluator_is_rejected_not_generated(self):
        from rsi_atlas.demo import RESOURCES
        from rsi_atlas.packages import validate_task
        from rsi_atlas.core.storage import copy_exact
        with tempfile.TemporaryDirectory() as d:
            task = Path(d).resolve() / 'task'; copy_exact(RESOURCES / 'task', task)
            evaluator = task / 'private/evaluator/evaluate.py'; evaluator.unlink()
            with self.assertRaisesRegex(ValueError, 'Missing required file'):
                validate_task(task, allow_synthetic=True)
            self.assertFalse(evaluator.exists())

    def test_protocol_evaluator_and_problem_unchanged_by_acceptance(self):
        from unittest.mock import patch
        from rsi_atlas import workflow
        from rsi_atlas.demo import RESOURCES
        from rsi_atlas.core.storage import copy_exact, manifest, write_json
        from test_atlas import MockPipeline, IMAGE
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve(); task = root / 'task'; copy_exact(RESOURCES / 'task', task)
            metadata = read_json(task / 'task.json'); metadata['synthetic'] = False
            write_json(task / 'task.json', metadata)
            write_json(task / 'private/experiment_image_identity.json', {'image_id': IMAGE})
            before = manifest(task)
            with patch.object(workflow, 'require_formal_host'), patch.object(workflow, 'inspect_image', return_value=IMAGE), patch.object(workflow, 'EvaluationPipeline', MockPipeline):
                result = workflow.accept(task, PROJECT / 'examples/config.docker.cpu.json', root / 'accepted')
            release = Path(result['release'])
            self.assertEqual(before, manifest(task))
            self.assertEqual(manifest(task / 'public'), manifest(release / 'public'))
            self.assertEqual(manifest(task / 'private'), manifest(release / 'private'))
