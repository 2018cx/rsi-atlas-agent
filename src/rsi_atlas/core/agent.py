import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid

from .contracts import PAYLOADS, response_schema, validate
from .agent_capture import run_captured
from .drafts import PilotDraft
from .errors import StageFailure
from .inputs import catalog, read_context
from .storage import read_json, sha, trusted_job_receipts, write_json


PROMPTS = Path(__file__).parent / 'prompts'


def codex_arguments(config, schema, result):
    command = ['exec', '--skip-git-repo-check', '--ephemeral', '--ignore-user-config', '--ignore-rules',
               '--sandbox', 'read-only', '--json', '--color', 'never', '-m', config['model'],
               '--output-schema', str(schema), '--output-last-message', str(result)]
    settings = {'model_provider': 'commonstack', 'model_providers.commonstack.name': 'Commonstack',
                'model_providers.commonstack.base_url': config['base_url'],
                'model_providers.commonstack.env_key': config['api_key_env'],
                'model_providers.commonstack.wire_api': 'responses',
                'model_providers.commonstack.requires_openai_auth': False,
                'model_providers.commonstack.request_max_retries': 0,
                'model_providers.commonstack.stream_max_retries': 1,
                'web_search': 'disabled', 'features.shell_tool': False,
                'features.apply_patch': False, 'features.multi_agent': False,
                'features.apps': False, 'features.plugins': False,
                'features.browser_use': False, 'features.computer_use': False,
                'features.code_mode.enabled': False, 'features.code_mode_host': False}
    for key, value in settings.items():
        command.extend(['-c', key + '=' + json.dumps(value)])
    return command + ['-']


def resolve_command(command):
    executable = shutil.which(command[0])
    if executable and Path(executable).suffix.lower() not in {'.ps1', '.cmd', '.bat'}:
        return [executable, *command[1:]]
    if command == ['codex'] and os.name == 'nt':
        root = Path(os.environ.get('APPDATA', '')) / 'npm/node_modules/@openai'
        matches = list(root.glob('codex*/vendor/*/codex/codex.exe'))
        matches += list(root.glob('codex/node_modules/@openai/codex*/vendor/*/codex/codex.exe'))
        matches += list(root.glob('codex/node_modules/@openai/codex*/vendor/*/bin/codex.exe'))
        if matches:
            return [str(sorted(matches)[0])]
    raise RuntimeError('Set codex_command to a native executable or [node.exe, codex.js]; shell wrappers are not executed')


class CodexAgent:
    synthetic = False

    def __init__(self, config, run_root):
        self.config = config
        self.root = Path(run_root)
        self.started = time.monotonic()
        self.calls = len(list((self.root / 'agent_calls').glob('*/request.json')))
        self.previous_seconds = sum(read_json(path).get('stage_seconds', 0)
                                    for path in (self.root / 'agent_calls').glob('*/receipt.json'))
        trusted_receipts = trusted_job_receipts(self.root)
        self.previous_seconds += sum(read_json(path).get('elapsed_seconds', 0) for path in trusted_receipts)

    def invoke(self, stage, context, materials, public_only=False):
        if stage not in PAYLOADS:
            raise ValueError('Unsupported downstream stage: ' + str(stage))
        documents = {}
        working_history = []
        context_read_errors = {}
        material_catalog = catalog(materials)
        draft_type = {'pilot': PilotDraft}.get(stage)
        draft = draft_type(self.config.get('max_draft_rounds', 16),
                           self.config.get('max_draft_bytes', 8 * 1024 ** 2)) if draft_type else None
        read_index = 0
        while True:
            if self.calls >= self.config['max_agent_calls'] or self.previous_seconds + time.monotonic() - self.started > self.config['max_run_seconds']:
                raise RuntimeError('Agent call/run budget exhausted')
            self.calls += 1
            call_root = self.root / 'agent_calls' / (f'{self.calls:04d}_' + stage)
            call_root.mkdir(parents=True, exist_ok=False)
            common = (PROMPTS / 'common.md').read_text(encoding='utf-8')
            specific = (PROMPTS / (stage + '.md')).read_text(encoding='utf-8')
            packet = {'stage': stage, 'context': context, 'material_catalog': material_catalog,
                      'documents': documents, 'context_read_errors': context_read_errors,
                      'working_history': working_history,
                      'context_read_round': read_index,
                      'context_budget': {'maximum_prompt_bytes': self.config['max_prompt_bytes'],
                                         'document_bytes': sum(len(value.encode('utf-8')) for value in documents.values()),
                                         'eviction': 'retain_documents explicitly lists prior documents to keep on needs_context; null means retain all. Evicted files stay available for later reads.'}}
            if draft is not None:
                packet['submission_draft'] = draft.packet()
            prompt = common + '\n\n' + specific + '\n\nINPUT_JSON:\n' + json.dumps(packet, ensure_ascii=False)
            if len(prompt.encode('utf-8')) > self.config['max_prompt_bytes']:
                raise RuntimeError('Prompt exceeds explicit context budget; nothing was truncated')
            write_json(call_root / 'request.json', packet)
            (call_root / 'prompt.md').write_text(prompt, encoding='utf-8')
            schema = response_schema(stage)
            write_json(call_root / 'schema.json', schema)
            response = self.execute(call_root, prompt, public_only)
            validate(schema, response)
            if response['status'] in {'needs_context', 'in_progress'}:
                response_path = call_root / 'validated_response.json'
                receipt_path = call_root / 'receipt.json'
                note = {'call': call_root.name, 'stage': stage, 'status': response['status'],
                        'reason': response['reason'], 'request_sha256': sha(call_root / 'request.json'),
                        'validated_response_sha256': sha(response_path) if response_path.is_file() else None,
                        'receipt_sha256': sha(receipt_path) if receipt_path.is_file() else None,
                        'supplied_document_utf8_sha256': {
                            relative: hashlib.sha256(content.encode('utf-8')).hexdigest()
                            for relative, content in documents.items()},
                        'context_read_errors': context_read_errors,
                        'scope': 'Exact same-stage agent decision summary and supplied text identities; not independent verification or approval. Failed reads are not supplied documents.'}
                write_json(call_root / 'continuation_note.json', note)
                working_history.append({**note, 'note_sha256': sha(call_root / 'continuation_note.json')})
            if response['status'] in {'needs_context', 'in_progress'} and response.get('retain_documents') is not None:
                retained = response['retain_documents']
                if any(relative not in documents for relative in retained):
                    raise ValueError('retain_documents must name only previously supplied documents')
                removed = [relative for relative in documents if relative not in retained]
                write_json(call_root / 'context_retention.json', {'retained': retained, 'evicted': removed,
                    'policy': 'Explicit agent request; underlying frozen files remain intact and can be read again'})
                documents = {relative: documents[relative] for relative in retained}
            if response['status'] == 'in_progress':
                draft.accept(response, call_root)
                continue
            if response['status'] == 'needs_context':
                if response['files']:
                    raise ValueError('needs_context cannot deliver submission files')
                if not response['read_requests'] or read_index == self.config['max_context_reads']:
                    raise RuntimeError('Unresolved material requests within context budget')
                context_read_errors = {}
                feedback_reserve = 4096 + sum(1024 + len(relative.encode('utf-8')) for relative in response['read_requests'])
                for relative in response['read_requests']:
                    try:
                        requested = (draft.read(relative) if draft is not None and relative.startswith('@draft/')
                                     else read_context(materials, [relative], self.config['max_prompt_bytes']))
                        prospective = {**documents, **requested}
                        prospective_packet = {**packet, 'documents': prospective, 'context_read_errors': context_read_errors,
                            'context_read_round': read_index + 1,
                            'context_budget': {**packet['context_budget'],
                                'document_bytes': sum(len(value.encode('utf-8')) for value in prospective.values())}}
                        prospective_prompt = common + '\n\n' + specific + '\n\nINPUT_JSON:\n' + json.dumps(prospective_packet, ensure_ascii=False)
                        if len(prospective_prompt.encode('utf-8')) + feedback_reserve > self.config['max_prompt_bytes']:
                            raise ValueError('Requested file would exceed remaining context budget; use retain_documents to explicitly release prior documents or request smaller existing source files. No document was truncated or silently removed.')
                        documents = prospective
                    except (ValueError, OSError, UnicodeError) as error:
                        context_read_errors[relative] = {
                            'error': str(error),
                            'instruction': 'This read was not performed. Request an allowed text path. Binary checkpoints/data must be loaded and checked by the generated isolated program; missing pre-run binary execution evidence does not prevent writing that program. No path or permission restriction may be bypassed.'}
                read_index += 1
                continue
            if response['status'] != 'complete' or response['payload'] is None:
                status = 'rejected' if response['status'] == 'reject' else 'blocked_missing_resource'
                raise StageFailure(status, stage + ': ' + response['status'] + ': ' + response['reason'])
            if draft is not None:
                draft.accept(response, call_root)
                return draft.assemble(response, call_root)
            return response

    def execute(self, output, prompt, public_only):
        key_name = self.config['api_key_env']
        if not os.environ.get(key_name):
            raise StageFailure('blocked_missing_resource', 'Missing provider key environment variable: ' + key_name)
        environment = {key: value for key, value in os.environ.items()
                       if key.upper() in {'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'PATHEXT', 'COMSPEC'}}
        environment[key_name] = os.environ[key_name]
        environment['CODEX_HOME'] = str(output / 'codex_home')
        environment['CI'] = '1'
        Path(environment['CODEX_HOME']).mkdir()
        name = None
        if public_only:
            image = self.config['pilot_codex_image']
            if not image:
                raise RuntimeError('A pinned Codex container image is required for isolated public-only pilot')
            inspected = subprocess.run(['docker', 'image', 'inspect', image, '--format', '{{.Id}}'],
                                       capture_output=True, text=True, timeout=30)
            if inspected.returncode or not inspected.stdout.strip().startswith('sha256:'):
                raise RuntimeError('Pilot Codex image not present; no implicit image pull')
            image = inspected.stdout.strip()
            identity_file = self.root / 'pilot_image_identity.json'
            if identity_file.exists() and read_json(identity_file)['image_id'] != image:
                raise RuntimeError('Pilot image changed; create a new run')
            write_json(identity_file, {'image_id': image})
            name = 'rsi-atlas-agent-' + uuid.uuid4().hex
            io = output / 'io'
            io.mkdir(mode=0o777)
            io.chmod(0o777)
            shutil.copy2(output / 'schema.json', io / 'schema.json')
            command = ['docker', 'run', '--rm', '-i', '--name', name, '--read-only', '--cap-drop=ALL',
                       '--security-opt=no-new-privileges', '--pids-limit=128', '--memory=4g', '--cpus=2',
                       '--user=65534:65534', '--tmpfs', '/tmp:rw,nosuid,size=256m',
                       '--env', key_name, '--env', 'CODEX_HOME=/tmp/codex', '--env', 'HOME=/tmp',
                       '--mount', 'type=bind,src=' + str(io.resolve()) + ',dst=/io',
                       '--workdir', '/tmp', '--entrypoint', 'codex', image,
                       *codex_arguments(self.config, '/io/schema.json', '/io/response.json')]
            response_path = io / 'response.json'
        else:
            command = resolve_command(self.config['codex_command']) + codex_arguments(
                self.config, output / 'schema.json', output / 'response.json')
            response_path = output / 'response.json'
        started = time.monotonic()
        try:
            if os.name == 'posix':
                process, log_capture = run_captured(command, environment, output,
                    self.config['agent_timeout_seconds'], self.config.get('agent_log_reserve_bytes', 0))
            else:
                log_capture = {'capture': 'legacy direct file descriptors',
                               'disk_guard': 'post-write polling only; no hard write bound on this platform'}
                with (output / 'trajectory.jsonl').open('wb') as stdout, (output / 'stderr.log').open('wb') as stderr, (output / 'prompt.md').open('rb') as prompt_stream:
                    process = subprocess.Popen(command, stdin=prompt_stream, stdout=stdout, stderr=stderr,
                                               env=environment, cwd=output)
                    try:
                        while process.poll() is None:
                            if time.monotonic() - started > self.config['agent_timeout_seconds']:
                                raise StageFailure('budget_exhausted', 'Codex stage exceeded time budget')
                            if os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size > 32 * 1024 ** 2:
                                raise StageFailure('budget_exhausted', 'Codex stage exceeded log budget')
                            time.sleep(0.2)
                    except BaseException as error:
                        process.kill()
                        process.wait()
                        write_json(output / 'receipt.json', {'stage_seconds': time.monotonic() - started,
                                   'status': getattr(error, 'status', 'infrastructure_error'),
                                   'error': str(error) or type(error).__name__, 'log_capture': log_capture})
                        raise
            write_json(output / 'receipt.json', {'model_requested': self.config['model'], 'transport': 'responses',
                       'stage_seconds': time.monotonic() - started, 'exit_code': process.returncode,
                       'public_only_container': public_only, 'synthetic': False,
                       'log_capture': log_capture,
                       'prompt_sha256': sha(output / 'prompt.md'), 'returned_model_identity': 'Not independently verified from CLI events'})
            if process.returncode:
                raise StageFailure('infrastructure_error', 'Codex failed; see stage stderr. Provider rejection is not retried or bypassed.')
            if not response_path.is_file() or response_path.stat().st_size > self.config['max_response_bytes']:
                raise RuntimeError('Missing or oversized structured response')
            for line in (output / 'trajectory.jsonl').read_text(encoding='utf-8', errors='replace').splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    raise RuntimeError('Malformed CLI trajectory')
                item_type = event.get('item', {}).get('type', '')
                if item_type in {'command_execution', 'mcp_tool_call', 'web_search', 'file_change'}:
                    raise RuntimeError('Unexpected tool use in text-only review agent; preserve incident')
            response = read_json(response_path)
            write_json(output / 'validated_response.json', response)
            return response
        finally:
            for filename in ['trajectory.jsonl', 'stderr.log']:
                path = output / filename
                if path.exists():
                    content = path.read_bytes()
                    secret = os.environ[key_name].encode()
                    sanitized = content.replace(secret, b'*' * len(secret))
                    if sanitized != content:
                        with path.open('r+b', buffering=0) as stream:
                            remaining = memoryview(sanitized)
                            while remaining:
                                written = stream.write(remaining)
                                if not written:
                                    raise RuntimeError('Credential redaction made no progress')
                                remaining = remaining[written:]
            if name:
                subprocess.run(['docker', 'rm', '-f', name], capture_output=True, timeout=30)
