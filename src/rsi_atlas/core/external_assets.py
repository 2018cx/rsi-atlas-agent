import hashlib
from pathlib import Path
import time

from .storage import manifest, read_json, reject_credentials, safe_path, sha, verify_manifest, write_json


DESCRIPTOR = 'EXTERNAL_ASSET.json'


def register_external_asset(run_root, asset, source):
    run_root, source = Path(run_root), Path(source).resolve()
    if asset['kind'] != 'data' or not source.is_dir():
        raise ValueError('Readonly external storage currently supports data directories only')
    files = manifest(source)
    if not files:
        raise ValueError('External dataset cannot be empty')
    for item in files:
        path = source / item['path']
        if path.suffix.lower() in {'.pem', '.key', '.env', '.json', '.py', '.txt', '.md', '.toml', '.yaml', '.yml'}:
            with path.open('r', encoding='utf-8', errors='replace') as stream:
                while chunk := stream.read(1024 * 1024):
                    reject_credentials(chunk, 'external dataset ' + asset['asset_id'])
    store = run_root / 'external_assets'
    manifest_relative = 'manifests/' + asset['asset_id'] + '.json'
    manifest_path = safe_path(store, manifest_relative)
    if manifest_path.exists():
        raise ValueError('External dataset identity already registered')
    write_json(manifest_path, files)
    mount = '/asset_' + hashlib.sha256(asset['asset_id'].encode()).hexdigest()[:16]
    descriptor = {'schema': 'readonly_external_data_v1', 'asset_id': asset['asset_id'],
                  'content_manifest_sha256': sha(manifest_path), 'file_count': len(files),
                  'content_bytes': sum(item['bytes'] for item in files), 'logical_mount': mount,
                  'environment_key': 'PC_' + mount.strip('/').upper(),
                  'access': 'Complete hash-bound original data, mounted read-only by the orchestrator. Resolve Path(os.environ[environment_key]); no download, symlink or data copy is needed.'}
    registry_path = store / 'registry.json'
    registry = read_json(registry_path) if registry_path.exists() else {}
    if asset['asset_id'] in registry:
        raise ValueError('Duplicate external asset identity')
    registry[asset['asset_id']] = {'descriptor': descriptor, 'manifest': manifest_relative,
        'source': str(source), 'paper_id': asset['paper_id'], 'visibility': asset.get('visibility', 'public')}
    write_json(registry_path, registry)
    write_json(store / 'binding.json', {'registry_sha256': sha(registry_path),
        'manifests': {item['manifest']: item['descriptor']['content_manifest_sha256'] for item in registry.values()}})
    return descriptor


class ExternalAssets:
    def __init__(self, run_root, config):
        self.root = Path(run_root)
        self.store = self.root / 'external_assets'
        self.config = config

    def records(self):
        if not self.store.exists():
            return {}
        binding = read_json(self.store / 'binding.json')
        if sha(self.store / 'registry.json') != binding['registry_sha256']:
            raise ValueError('External asset registry changed')
        records = read_json(self.store / 'registry.json')
        expected = {item['manifest']: item['descriptor']['content_manifest_sha256'] for item in records.values()}
        if binding['manifests'] != expected:
            raise ValueError('Incomplete external asset identity manifest')
        for relative, expected_sha in expected.items():
            if sha(safe_path(self.store, relative)) != expected_sha:
                raise ValueError('External dataset content manifest changed')
        return records

    def resolve(self, identifiers, verification_log=None, verified_identities=None):
        records = self.records()
        mounts = {}
        for identifier in identifiers:
            if identifier not in records:
                raise ValueError('Unknown external dataset capability: ' + identifier)
            record = records[identifier]
            descriptor = record['descriptor']
            source = Path(self.config.get('external_asset_locations', {}).get(
                descriptor['content_manifest_sha256'], record['source'])).resolve()
            if not source.is_dir():
                raise ValueError('Full external dataset is unavailable; provide external_asset_locations keyed by manifest SHA256')
            started = time.monotonic()
            check = {'asset_id': identifier, 'source': str(source),
                     'content_manifest_sha256': descriptor['content_manifest_sha256'],
                     'file_count': descriptor['file_count'], 'content_bytes': descriptor['content_bytes'],
                     'passed': False, 'scope': 'Full content verification before the isolated job; no scientific score'}
            try:
                expected_files = read_json(safe_path(self.store, record['manifest']))
                verify_manifest(source, expected_files)
                check['passed'] = True
                if verified_identities is not None:
                    verified_identities[descriptor['logical_mount']] = {'source': str(source), 'files': expected_files}
            finally:
                check['elapsed_seconds'] = time.monotonic() - started
                if verification_log is not None:
                    verification_log.append(check)
            if descriptor['logical_mount'] in mounts:
                raise ValueError('Duplicate external dataset mount')
            mounts[descriptor['logical_mount']] = source
        return mounts

    def authorize_public(self, task, identifiers):
        records = self.records()
        selected = [identifier for identifier in identifiers if identifier in records]
        if any(records[identifier]['visibility'] == 'private' for identifier in selected):
            raise ValueError('Private external data cannot enter research mounts')
        if not selected:
            return
        record = {'asset_ids': selected, 'binding_sha256': sha(self.store / 'binding.json'),
                  'protocol_sha256': sha(Path(task) / 'protocol.json')}
        target = Path(task) / 'public_external_assets.json'
        if target.exists() and read_json(target) != record:
            raise ValueError('Public external capability changed; new task version required')
        write_json(target, record)

    def for_job(self, task, mounts, verification_log=None, verified_identities=None):
        identifiers = []
        records = self.records()
        if '/public' in mounts:
            public = Path(mounts['/public'])
            descriptors = [read_json(path) for path in public.rglob(DESCRIPTOR)]
            policy = Path(task) / 'public_external_assets.json'
            if descriptors or policy.exists():
                capability = read_json(policy)
                if (capability['binding_sha256'] != sha(self.store / 'binding.json')
                        or capability['protocol_sha256'] != sha(Path(task) / 'protocol.json')):
                    raise ValueError('Public external capability is not bound to this task')
                selected = capability['asset_ids']
                if len(set(selected)) != len(selected) or any(identifier not in records for identifier in selected):
                    raise ValueError('Invalid public external dataset roster')
                if any(records[identifier]['visibility'] == 'private' for identifier in selected):
                    raise ValueError('Private external data cannot enter research mounts')
                expected = [records[identifier]['descriptor'] for identifier in selected]
                if sorted(descriptors, key=lambda item: item['asset_id']) != sorted(expected, key=lambda item: item['asset_id']):
                    raise ValueError('Public external descriptors differ from authorized data capabilities')
                identifiers.extend(selected)
        extra = self.resolve(list(dict.fromkeys(identifiers)), verification_log, verified_identities) if identifiers else {}
        if set(extra) & set(mounts):
            raise ValueError('External mount conflicts with an explicit job mount')
        return {**mounts, **extra}

    def export(self, destination, copier):
        if self.records():
            copier(self.store, Path(destination) / 'external_assets')
