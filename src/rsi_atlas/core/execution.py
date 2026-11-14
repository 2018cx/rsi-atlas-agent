import os
from pathlib import Path
import subprocess
import time
import uuid

from .storage import manifest, write_json


def usage(root):
    total = 0
    count = 0
    for directory, subdirs, files in os.walk(root, followlinks=False):
        for name in subdirs + files:
            path = Path(directory) / name
            if path.is_symlink():
                raise RuntimeError('Job output contains a symbolic link')
            count += 1
            if count > 100000:
                raise RuntimeError('Output inventory exceeded absolute limit')
            if path.is_file():
                total += path.stat().st_size
    return total, count


class DockerRunner:
    synthetic = False

    def __init__(self, config):
        self.config = config

    def run(self, job_dir, program, entry, mounts, budget):
        job_dir = Path(job_dir)
        job_dir.mkdir(parents=True, exist_ok=False)
        output = job_dir / 'out'
        output.mkdir(mode=0o777)
        output.chmod(0o777)
        name = 'rsi-atlas-job-' + uuid.uuid4().hex
        image = self.config['experiment_image']
        inspect = subprocess.run(['docker', 'image', 'inspect', image, '--format', '{{.Id}}'], capture_output=True, text=True, timeout=30)
        if inspect.returncode or not inspect.stdout.strip().startswith('sha256:'):
            raise RuntimeError('Experiment image must already exist; build environment explicitly before running')
        image_id = inspect.stdout.strip()
        run_root = job_dir.parent.parent
        identity_file = run_root / 'experiment_image_identity.json'
        from .storage import read_json
        if identity_file.exists() and read_json(identity_file)['image_id'] != image_id:
            raise RuntimeError('Experiment image changed within the task; new task version required')
        write_json(identity_file, {'image_id': image_id})
        command = ['docker', 'run', '--rm', '--name', name, '--network=none', '--read-only',
                   '--cap-drop=ALL', '--security-opt=no-new-privileges', '--pids-limit=128',
                   '--memory=' + str(budget['memory_mb']) + 'm', '--memory-swap=' + str(budget['memory_mb']) + 'm',
                   '--cpus=' + str(budget['cpus']), '--user=65534:65534',
                   '--tmpfs', '/tmp:rw,nosuid,size=256m', '--env', 'PYTHONDONTWRITEBYTECODE=1',
                   '--env', 'HOME=/tmp', '--workdir', '/out']
        if budget['gpu']:
            command.extend(['--gpus', 'device=' + self.config['gpu_device']])
        combined = {'/program': Path(program), **mounts}
        for logical in [*combined, '/out']:
            command.extend(['--env', 'PC_' + logical.strip('/').replace('.', '_').upper() + '=' + logical])
        for target, source in combined.items():
            if not target.startswith('/') or target in {'/out', '/tmp'} or ',' in str(source):
                raise ValueError('Invalid mount')
            if Path(source).is_symlink():
                raise ValueError('Symlink mount denied')
            command.extend(['--mount', 'type=bind,src=' + str(Path(source).resolve()) + ',dst=' + target + ',readonly'])
        command.extend(['--mount', 'type=bind,src=' + str(output.resolve()) + ',dst=/out',
                        '--entrypoint', 'python', image_id, '/program/' + entry])
        started = time.monotonic()
        status = 'infrastructure_error'
        failure = None
        process = None
        try:
            with (job_dir / 'stdout.log').open('wb') as stdout, (job_dir / 'stderr.log').open('wb') as stderr:
                process = subprocess.Popen(command, stdout=stdout, stderr=stderr, stdin=subprocess.DEVNULL)
                while True:
                    size, count = usage(output)
                    if size > budget['output_mb'] * 1024 ** 2 or count > budget['max_files']:
                        raise RuntimeError('Output resource budget exhausted')
                    if os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size > 16 * 1024 ** 2:
                        raise RuntimeError('Log budget exhausted')
                    if time.monotonic() - started > budget['seconds']:
                        raise RuntimeError('Wall time budget exhausted')
                    if process.poll() is not None:
                        if process.returncode:
                            raise RuntimeError('Container failed; see job logs')
                        status = 'completed'
                        break
                    time.sleep(0.2)
        except Exception as error:
            failure = str(error)
            status = 'failed'
        finally:
            subprocess.run(['docker', 'rm', '-f', name], capture_output=True, timeout=30)
            if process is not None and process.poll() is None:
                process.kill()
                process.wait()
            receipt = {'status': status, 'failure': failure, 'elapsed_seconds': time.monotonic() - started,
                       'image_id': image_id, 'budget': budget, 'network': 'none',
                       'mounts': {target: str(source) for target, source in combined.items()},
                       'synthetic': False, 'timing_scope': 'Container launch through exit; not kernel-only inference time',
                       'output_limits': '200ms polling; temporary overshoot possible; GPU exclusivity requires external scheduling'}
            write_json(job_dir / 'receipt.json', receipt)
        if failure:
            raise RuntimeError(failure)
        write_json(job_dir / 'output_manifest.json', manifest(output))
        return output
