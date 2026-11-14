from pathlib import Path
import tempfile
import unittest

from rsi_atlas.core.errors import StageFailure
from rsi_atlas.core.storage import read_json, write_json
from helpers import ScriptedAgent, response


FILES = {'train.py': 'TRAIN_ONE', 'predict.py': 'PREDICT',
         'README.md': 'PLAN_ONLY', 'report.md': 'NO_RESULTS', 'code/method.py': 'METHOD'}


def pilot_complete(files=None, declared=None):
    result = response('complete', files)
    result['payload'] = {'hypothesis': 'Synthetic test hypothesis',
                         'experiment_plan': 'No program is executed by these tests',
                         'submission_files': list(FILES) if declared is None else declared}
    return result


class IncrementalPilotTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.public = self.root / 'public'
        self.public.mkdir()
        (self.public / 'task.md').write_text('PUBLIC_TASK', encoding='utf-8')

    def test_complete_multiround_pilot_preserves_original_revisions_and_public_boundary(self):
        agent = ScriptedAgent(self.root, [
            response('needs_context', requests=['task.md']),
            response('in_progress', FILES),
            response('needs_context', requests=['@draft/1/train.py']),
            response('in_progress', {'train.py': 'TRAIN_TWO'}),
            pilot_complete()], max_draft_rounds=3)
        result = agent.invoke('pilot', {'attempt': 1}, self.public, public_only=True)
        self.assertEqual({item['path']: item['content'] for item in result['files']},
                         {**FILES, 'train.py': 'TRAIN_TWO'})
        self.assertEqual(agent.packets[3]['documents']['@draft/1/train.py'], 'TRAIN_ONE')
        original = agent.root / 'agent_calls/0002_pilot/submission_revision/files/train.py'
        self.assertEqual(original.read_text(), 'TRAIN_ONE')
        self.assertEqual(agent.calls, 5)
        self.assertEqual(agent.packets[4]['submission_draft']['completed_rounds'], 2)
        self.assertEqual(agent.packets[4]['context_read_round'], 2)
        self.assertFalse((agent.root / 'jobs').exists())
        self.assertEqual(len(list(agent.root.rglob('assembled_response.json'))), 1)

    def test_no_execution_or_assembly_for_blocked_partial_pilot(self):
        agent = ScriptedAgent(self.root, [response('in_progress', FILES), response('blocked')])
        with self.assertRaises(StageFailure):
            agent.invoke('pilot', {}, self.public, public_only=True)
        self.assertTrue(list(agent.root.rglob('index.json')))
        self.assertFalse(list(agent.root.rglob('assembled_response.json')))

    def test_private_and_alias_paths_are_rejected_before_writing(self):
        for index, name in enumerate(['evaluator/evaluate.py', 'reference/reference.py',
                                      '../secret', 'train.py/child', 'README.md.extra',
                                      'code//alias.py', 'code/../private.py']):
            with self.subTest(name=name):
                agent = ScriptedAgent(self.root / str(index), [response('in_progress', {name: 'bad'})])
                with self.assertRaises(ValueError):
                    agent.invoke('pilot', {}, self.public, public_only=True)
                self.assertFalse(list(agent.root.rglob('index.json')))

    def test_complete_requires_all_executables_and_exact_declared_file_set(self):
        cases = [pilot_complete({'train.py': 'only'}),
                 pilot_complete(FILES, declared=['train.py', 'predict.py']),
                 pilot_complete(FILES, declared=[*FILES, 'train.py'])]
        for index, completion in enumerate(cases):
            with self.subTest(index=index):
                agent = ScriptedAgent(self.root / str(index), [completion])
                with self.assertRaises(ValueError):
                    agent.invoke('pilot', {}, self.public, public_only=True)
                self.assertFalse(list(agent.root.rglob('assembled_response.json')))

    def test_round_and_revision_bytes_are_not_unlimited(self):
        for index, limits in enumerate([{'max_draft_rounds': 1},
                                        {'max_draft_bytes': sum(map(len, FILES.values()))}]):
            agent = ScriptedAgent(self.root / str(index), [response('in_progress', FILES),
                pilot_complete({'train.py': 'TRAIN_TWO'})], **limits)
            with self.assertRaises(ValueError):
                agent.invoke('pilot', {}, self.public, public_only=True)
            self.assertFalse(list(agent.root.rglob('assembled_response.json')))

    def test_inherited_calls_and_elapsed_cost_still_count(self):
        for index in (1, 2):
            call = self.root / 'run/agent_calls' / (f'{index:04d}_pilot')
            write_json(call / 'request.json', {'historical': True})
            write_json(call / 'receipt.json', {'stage_seconds': 3.0})
        agent = ScriptedAgent(self.root, [response('in_progress', FILES), pilot_complete()], max_agent_calls=3)
        self.assertEqual(agent.calls, 2)
        self.assertEqual(agent.previous_seconds, 6)
        with self.assertRaisesRegex(RuntimeError, 'call/run budget exhausted'):
            agent.invoke('pilot', {}, self.public, public_only=True)
        self.assertEqual(agent.calls, 3)
        self.assertTrue((agent.root / 'agent_calls/0003_pilot/submission_revision/index.json').exists())
        self.assertEqual(read_json(agent.root / 'agent_calls/0001_pilot/request.json'), {'historical': True})


if __name__ == '__main__':
    unittest.main()
