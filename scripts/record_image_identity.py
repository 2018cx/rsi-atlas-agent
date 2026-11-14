"""Record the current local image; this does not certify a reference experiment."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from rsi_atlas.packages import fresh
from rsi_atlas.core.storage import write_json

p = argparse.ArgumentParser()
p.add_argument('--image', required=True); p.add_argument('--out', required=True)
a = p.parse_args()
out = fresh(a.out)
r = subprocess.run(['docker', 'image', 'inspect', a.image], capture_output=True, text=True, timeout=30, check=True)
image = json.loads(r.stdout)[0]
record = {'image_id': image['Id'], 'requested_tag': a.image, 'repo_digests': image.get('RepoDigests', []),
          'architecture': image.get('Architecture'), 'os': image.get('Os'),
          'scope': 'Local image observation only; reference execution must independently bind this identity'}
write_json(out, record)
print(json.dumps(record, indent=2))
