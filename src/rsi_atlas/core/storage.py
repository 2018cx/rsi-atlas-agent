import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import re
import errno
import sys
from functools import partial


SECRET_PATTERN = re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|\b(?:ak-[A-Za-z0-9]{24,}|hf_[A-Za-z0-9]{24,}|sk-[A-Za-z0-9_-]{24,})\b')


def reject_credentials(text, label):
    if SECRET_PATTERN.search(text):
        raise ValueError('Potential credential in material; exclude it before use: ' + str(label))


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def trusted_job_receipts(root):
    root = Path(root)
    patterns = ['jobs/*/receipt.json', 'tasks/*/jobs/*/receipt.json',
                'tasks/*/variants/*/jobs/*/receipt.json']
    return [path for pattern in patterns for path in root.glob(pattern)]


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    temporary.replace(path)


def sha(path):
    checksum = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            checksum.update(chunk)
    return checksum.hexdigest()


def safe_path(root, relative):
    relative = str(relative)
    parts = PurePosixPath(relative)
    if not relative or '\\' in relative or ':' in relative or parts.is_absolute() or '..' in parts.parts:
        raise ValueError('Unsafe relative path: ' + relative)
    root = Path(root).resolve()
    path = root.joinpath(*parts.parts)
    if not path.resolve().is_relative_to(root):
        raise ValueError('Path escapes root: ' + relative)
    for parent in [path, *path.parents]:
        if parent == root:
            break
        if parent.is_symlink():
            raise ValueError('Symbolic links are forbidden')
    return path


def manifest(root):
    root = Path(root)
    result = []
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError('Symbolic links are forbidden: ' + str(path))
        if path.is_file():
            result.append({'path': path.relative_to(root).as_posix(), 'bytes': path.stat().st_size, 'sha256': sha(path)})
    return result


def verify_manifest(root, expected):
    if manifest(root) != expected:
        raise ValueError('Artifact manifest changed: ' + str(root))


def write_files(root, files, allowed_prefixes):
    seen = set()
    for item in files:
        reject_credentials(item['content'], item['path'])
        path = safe_path(root, item['path'])
        if item['path'] in seen or not any(item['path'].startswith(prefix) for prefix in allowed_prefixes):
            raise ValueError('Duplicate or disallowed output file: ' + item['path'])
        seen.add(item['path'])
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.read_text(encoding='utf-8') != item['content']:
            raise ValueError('Existing stage output changed; do not overwrite evidence: ' + item['path'])
        path.write_text(item['content'], encoding='utf-8')


def copy_file(source, destination, require_cow=False):
    source, destination = Path(source), Path(destination)
    if require_cow and (sys.platform != 'linux' or destination.exists()):
        raise ValueError('Required COW copy needs Linux and a fresh destination; no ordinary-copy fallback')
    if sys.platform == 'linux' and not destination.exists():
        import fcntl
        created = False
        try:
            with source.open('rb') as source_stream, destination.open('xb') as destination_stream:
                created = True
                if source.stat().st_size:
                    fcntl.ioctl(destination_stream.fileno(), 0x40049409, source_stream.fileno())
        except OSError as error:
            if created:
                destination.unlink(missing_ok=True)
            if require_cow:
                raise OSError('Required COW clone failed; no ordinary-copy fallback: ' + str(source)) from error
            if error.errno not in {errno.EOPNOTSUPP, errno.ENOTTY, errno.EXDEV, errno.EINVAL, errno.ENOSYS}:
                raise
        else:
            shutil.copystat(source, destination)
            return str(destination)
    return shutil.copy2(source, destination)


def copy_exact(source, destination, require_cow=False):
    source, destination = Path(source), Path(destination)
    if source.is_symlink():
        raise ValueError('Source must not be a symbolic link')
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        manifest(source)
        shutil.copytree(source, destination, copy_function=partial(copy_file, require_cow=require_cow))
    else:
        copy_file(source, destination, require_cow=require_cow)
