import hashlib
import json
import re
from pathlib import Path
from .storage import safe_path, reject_credentials, sha

IDENTIFIER = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,100}$')

TEXT_SUFFIXES = {'.json', '.jsonl', '.py', '.md', '.txt', '.toml', '.yaml', '.yml', '.cfg', '.sh',
                 '.lock', '.ini', '.csv', '.c', '.cpp', '.h', '.r', '.jl', '.ipynb'}

def check_id(value):
    if not IDENTIFIER.fullmatch(value) or value in {'.', '..'}:
        raise ValueError('Unsafe identifier: ' + value)

def catalog(root):
    root = Path(root)
    text_files, binary_examples, groups = [], [], {}
    inventory_hash = hashlib.sha256()
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError('Symbolic links are forbidden: ' + str(path))
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        entry = {'path': relative, 'bytes': path.stat().st_size}
        if path.suffix.lower() in TEXT_SUFFIXES or path.name == 'Dockerfile':
            text_files.append(entry)
        else:
            inventory_hash.update((json.dumps(entry, sort_keys=True) + '\n').encode())
            if len(binary_examples) < 64:
                binary_examples.append(entry)
            group_name = '/'.join(path.relative_to(root).parts[:2])
            group = groups.setdefault(group_name, {'files': 0, 'bytes': 0})
            group['files'] += 1
            group['bytes'] += entry['bytes']
    binary_count = sum(group['files'] for group in groups.values())
    return {'text_files': text_files, 'binary_file_examples': binary_examples,
            'binary_examples_complete': binary_count <= 64, 'binary_groups': groups,
            'binary_file_count': binary_count, 'binary_path_size_inventory_sha256': inventory_hash.hexdigest(),
            'binary_contents_hashed_for_catalog': False,
            'scope': 'Complete readable text path/size index; binary listing summarized explicitly. All content identities belong to frozen artifact manifests and actual execution, not this context index.'}

def read_context(root, requests, maximum_bytes):
    result = {}
    total = 0
    for relative in requests:
        path = safe_path(root, relative)
        if path.suffix.lower() not in TEXT_SUFFIXES and path.name != 'Dockerfile':
            raise ValueError('Only explicit text files can enter agent context: ' + relative)
        if path.stat().st_size + total > maximum_bytes:
            raise ValueError('Requested context exceeds explicit byte budget; no silent truncation')
        content = path.read_text(encoding='utf-8-sig')
        reject_credentials(content, relative)
        total += len(content.encode('utf-8'))
        result[relative] = content
    return result
