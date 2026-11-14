import copy
from pathlib import Path
from rsi_atlas.core.agent import CodexAgent
from rsi_atlas.core.storage import read_json

PROJECT = Path(__file__).resolve().parents[1]


def protocol():
    return read_json(PROJECT / 'src/rsi_atlas/resources/demo/task/private/protocol.json')


def response(status, files=None, requests=None, retained=None):
    return {'status': status, 'reason': 'Synthetic submission draft test only',
        'files': [{'path': path, 'content': content} for path, content in (files or {}).items()],
        'read_requests': requests or [], 'retain_documents': retained, 'payload': None}


class ScriptedAgent(CodexAgent):
    def __init__(self, root, responses, **overrides):
        config = read_json(PROJECT / 'examples/config.docker.cpu.json')
        config.update(overrides)
        super().__init__(config, root / 'run')
        self.responses = copy.deepcopy(responses)
        self.packets = []

    def execute(self, output, prompt, public_only):
        self.packets.append(read_json(output / 'request.json'))
        return self.responses.pop(0)
