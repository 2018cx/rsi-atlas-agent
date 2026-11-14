import hashlib
from pathlib import Path, PurePosixPath
from .storage import manifest, reject_credentials, safe_path, write_files, write_json

class PilotDraft:
    allowed_paths = ('train.py', 'predict.py', 'code/', 'configs/', 'README.md', 'report.md')
    required_files = ['train.py', 'predict.py', 'README.md', 'report.md']
    declared_files_field = 'submission_files'

    def __init__(self, maximum_rounds, maximum_bytes):
        self.maximum_rounds = maximum_rounds
        self.maximum_bytes = maximum_bytes
        self.rounds = 0
        self.total_bytes = 0
        self.latest = {}
        self.revisions = {}
        self.notes = []
    def packet(self):
        return {'completed_rounds': self.rounds, 'maximum_rounds': self.maximum_rounds,
                'retained_revision_bytes': self.total_bytes, 'maximum_revision_bytes': self.maximum_bytes,
                'files': [{key: value for key, value in item.items() if key != 'content'}
                          for item in self.latest.values()], 'progress_notes': self.notes,
                'required_files': self.required_files,
                'allowed_paths': list(self.allowed_paths),
                'policy': 'Drafts are not executed. Emit full files in bounded in_progress batches; replacement revisions are retained. Request an exact @draft/... readable_path with needs_context. complete assembles the latest version of every file and requires the stage-specific mandatory files. No scientific gate is bypassed.'}
    def read(self, relative):
        if relative not in self.revisions:
            raise ValueError('Unknown immutable draft path: ' + relative)
        return {relative: self.revisions[relative]}
    def accept(self, response, call_root):
        if self.rounds >= self.maximum_rounds:
            raise ValueError('Submission drafting round budget exhausted')
        files = response['files']
        if response['read_requests']:
            raise ValueError('Draft output and context requests require separate calls')
        if response['status'] == 'in_progress' and not files:
            raise ValueError('in_progress must deliver at least one complete draft file')
        seen = set()
        added_bytes = 0
        revision_root = Path(call_root) / 'submission_revision'
        for item in files:
            relative = item['path']
            safe_path(revision_root / 'files', relative)
            if (relative != PurePosixPath(relative).as_posix() or relative in seen
                    or not any(relative.startswith(prefix) if prefix.endswith('/') else relative == prefix
                               for prefix in self.allowed_paths)):
                raise ValueError('Duplicate, noncanonical or disallowed draft path: ' + relative)
            reject_credentials(item['content'], relative)
            reject_credentials(relative, 'draft path')
            seen.add(relative)
            added_bytes += len(item['content'].encode('utf-8'))
        if self.total_bytes + added_bytes > self.maximum_bytes:
            raise ValueError('Submission retained revision byte budget exhausted')
        write_files(revision_root / 'files', files, self.allowed_paths)
        self.rounds += 1
        self.total_bytes += added_bytes
        for item in files:
            readable = '@draft/' + str(self.rounds) + '/' + item['path']
            self.revisions[readable] = item['content']
            self.latest[item['path']] = {**item, 'readable_path': readable,
                'bytes': len(item['content'].encode('utf-8')),
                'sha256': hashlib.sha256(item['content'].encode('utf-8')).hexdigest(),
                'origin_call': Path(call_root).name}
        self.notes.append({'round': self.rounds, 'reason': response['reason'], 'payload': response['payload']})
        write_json(revision_root / 'index.json', {'snapshot': self.packet(),
                   'revision_manifest': manifest(revision_root / 'files')})
    def assemble(self, response, call_root):
        if response['payload'] is None:
            raise ValueError('Complete submission requires payload')
        entrypoints = response['payload'][self.declared_files_field]
        if any(relative not in self.latest for relative in self.required_files + entrypoints):
            raise ValueError('Complete submission missing required submission files')
        if any(relative not in entrypoints for relative in self.required_files[:2]):
            raise ValueError('Complete submission must declare required entrypoints')
        if self.declared_files_field == 'submission_files' and (len(entrypoints) != len(set(entrypoints))
                or set(entrypoints) != set(self.latest)):
            raise ValueError('Complete pilot must declare every assembled submission file exactly once')
        files = [{'path': relative, 'content': item['content']} for relative, item in sorted(self.latest.items())]
        result = {**response, 'files': files}
        write_json(Path(call_root) / 'assembled_response.json', result)
        write_json(Path(call_root) / 'assembly_provenance.json', self.packet())
        return result
