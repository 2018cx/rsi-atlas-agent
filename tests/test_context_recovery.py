import hashlib
import tempfile
from pathlib import Path
import unittest

from rsi_atlas.core.agent import CodexAgent
from rsi_atlas.core.storage import read_json, sha


class ContextRecoveryTests(unittest.TestCase):
    def test_binary_read_is_denied_and_reported_without_aborting_stage(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materials = root / 'materials'
            materials.mkdir()
            (materials / 'weights.pt').write_bytes(b'private-binary-marker')
            (materials / 'usage.md').write_text('Load with weights_only in the worker.')

            class Agent(CodexAgent):
                def execute(self, output, prompt, public_only):
                    packet = read_json(output / 'request.json')
                    if packet['context_read_round'] == 0:
                        return {'status': 'needs_context', 'reason': 'fixture',
                                'read_requests': ['weights.pt', 'usage.md'], 'files': [], 'payload': None, 'retain_documents': None}
                    self.packet = packet
                    return {'status': 'complete', 'reason': 'fixture only', 'read_requests': [],
                            'files': [], 'payload': {'checks': []}, 'retain_documents': None}

            agent = Agent(read_json(project / 'examples/config.docker.cpu.json'), root / 'run')
            response = agent.invoke('evidence_score', {}, materials)
            self.assertEqual(response['status'], 'complete')
            self.assertIn('weights.pt', agent.packet['context_read_errors'])
            self.assertNotIn('weights.pt', agent.packet['documents'])
            self.assertIn('usage.md', agent.packet['documents'])
            self.assertNotIn('private-binary-marker', str(agent.packet))
            self.assertNotIn('weights.pt', agent.packet['working_history'][0]['supplied_document_utf8_sha256'])

    def test_context_budget_feedback_and_explicit_retention(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materials = root / 'materials'
            materials.mkdir()
            (materials / 'first.md').write_text('A' * 16000)
            (materials / 'second.md').write_text('B' * 16000)

            class Agent(CodexAgent):
                def execute(self, output, prompt, public_only):
                    packet = read_json(output / 'request.json')
                    round_index = packet['context_read_round']
                    if round_index == 0:
                        requests, retained = ['first.md'], None
                    elif round_index == 1:
                        self.first_packet = packet
                        requests, retained = ['second.md'], None
                    elif round_index == 2:
                        self.budget_packet = packet
                        requests, retained = ['second.md'], []
                    else:
                        self.final_packet = packet
                        return {'status': 'complete', 'reason': 'fixture', 'read_requests': [],
                                'files': [], 'payload': {'checks': []}, 'retain_documents': None}
                    return {'status': 'needs_context', 'reason': 'fixture', 'read_requests': requests,
                            'files': [], 'payload': None, 'retain_documents': retained}

            config = read_json(project / 'examples/config.docker.cpu.json')
            config['max_prompt_bytes'] = 40000
            agent = Agent(config, root / 'run')
            agent.invoke('evidence_score', {}, materials)
            self.assertEqual(agent.first_packet['documents'], {'first.md': 'A' * 16000})
            self.assertIn('second.md', agent.budget_packet['context_read_errors'])
            self.assertEqual(agent.budget_packet['documents'], {'first.md': 'A' * 16000})
            self.assertEqual(agent.final_packet['documents'], {'second.md': 'B' * 16000})
            self.assertEqual((materials / 'first.md').read_text(), 'A' * 16000)
            record = read_json(root / 'run/agent_calls/0003_evidence_score/context_retention.json')
            self.assertEqual(record['evicted'], ['first.md'])

    def test_eviction_preserves_exact_decision_summary_and_text_identity(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materials = root / 'materials'
            materials.mkdir()
            (materials / 'first.md').write_text('Observed result from the first source.', encoding='utf-8')
            (materials / 'second.md').write_text('Independent second source.', encoding='utf-8')

            class Agent(CodexAgent):
                def execute(self, output, prompt, public_only):
                    packet = read_json(output / 'request.json')
                    if packet['context_read_round'] == 0:
                        reason, requests, retained = 'Need first source.', ['first.md'], None
                    elif packet['context_read_round'] == 1:
                        reason, requests, retained = 'first.md reports an observed result; second-source comparison remains unresolved.', ['second.md'], []
                    else:
                        self.final_packet = packet
                        return {'status': 'complete', 'reason': 'Fixture only', 'read_requests': [],
                                'files': [], 'payload': {'checks': []}, 'retain_documents': None}
                    return {'status': 'needs_context', 'reason': reason, 'read_requests': requests,
                            'files': [], 'payload': None, 'retain_documents': retained}

            agent = Agent(read_json(project / 'examples/config.docker.cpu.json'), root / 'run')
            agent.invoke('evidence_score', {}, materials)
            self.assertEqual(set(agent.final_packet['documents']), {'second.md'})
            note = agent.final_packet['working_history'][1]
            self.assertEqual(note['reason'], 'first.md reports an observed result; second-source comparison remains unresolved.')
            self.assertEqual(note['supplied_document_utf8_sha256'], {
                'first.md': hashlib.sha256('Observed result from the first source.'.encode()).hexdigest()})
            call = root / 'run/agent_calls/0002_evidence_score'
            self.assertEqual(note['request_sha256'], sha(call / 'request.json'))
            self.assertEqual(note['note_sha256'], sha(call / 'continuation_note.json'))
            self.assertIsNone(note['receipt_sha256'])
            self.assertIn('not independent verification or approval', note['scope'])

    def test_private_stage_history_never_reaches_a_new_public_invocation(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            private, public = root / 'private', root / 'public'
            private.mkdir()
            public.mkdir()
            (private / 'source.md').write_text('Private fixture evidence.', encoding='utf-8')
            (public / 'public.md').write_text('Public fixture evidence.', encoding='utf-8')

            class Agent(CodexAgent):
                def execute(self, output, prompt, public_only):
                    packet = read_json(output / 'request.json')
                    if not public_only and packet['context_read_round'] == 0:
                        return {'status': 'needs_context', 'reason': 'Private stage decision marker.',
                                'read_requests': ['source.md'], 'files': [], 'payload': None, 'retain_documents': None}
                    if public_only:
                        self.public_packet = packet
                    return {'status': 'complete', 'reason': 'Fixture only', 'read_requests': [],
                            'files': [], 'payload': {'checks': []}, 'retain_documents': None}

            agent = Agent(read_json(project / 'examples/config.docker.cpu.json'), root / 'run')
            agent.invoke('evidence_score', {}, private)
            agent.invoke('evidence_score', {}, public, public_only=True)
            self.assertEqual(agent.public_packet['working_history'], [])
            self.assertNotIn('Private stage decision marker', str(agent.public_packet))
            self.assertNotIn('source.md', str(agent.public_packet))

    def test_history_still_consumes_original_prompt_budget(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            materials = root / 'materials'
            materials.mkdir()
            (materials / 'source.md').write_text('Small source.', encoding='utf-8')

            class Agent(CodexAgent):
                executions = 0
                def execute(self, output, prompt, public_only):
                    self.executions += 1
                    return {'status': 'needs_context', 'reason': 'X' * 41000,
                            'read_requests': ['source.md'], 'files': [], 'payload': None, 'retain_documents': []}

            config = read_json(project / 'examples/config.docker.cpu.json')
            config['max_prompt_bytes'] = 40000
            agent = Agent(config, root / 'run')
            with self.assertRaisesRegex(RuntimeError, 'Prompt exceeds explicit context budget'):
                agent.invoke('evidence_score', {}, materials)
            self.assertEqual(agent.executions, 1)
            self.assertEqual(len(read_json(root / 'run/agent_calls/0001_evidence_score/continuation_note.json')['reason']), 41000)
