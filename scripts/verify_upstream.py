"""Verify extracted downstream code and, optionally, unchanged original sources."""
import argparse
import hashlib
import json
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('--check-source', action='store_true')
args = p.parse_args()
root = Path(__file__).resolve().parents[1]
record = json.loads((root / 'provenance/upstream.json').read_text())
errors = []
for row in record['files']:
    path = root / row['destination']
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != row['destination_sha256']:
        errors.append(str(path))
if args.check_source:
    for row in record['original_snapshot']:
        path = Path(record['source_directory']) / row['source']
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
            errors.append(str(path))
print(json.dumps({'downstream_core_files': len(record['files']), 'original_source_files_checked': len(record['original_snapshot']) if args.check_source else 0, 'mismatches': errors}, indent=2))
raise SystemExit(bool(errors))
