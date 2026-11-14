"""Trusted synthetic example: fit a one-dimensional threshold from public data."""
import json
import os
from pathlib import Path

public, out = Path(os.environ['PC_PUBLIC']), Path(os.environ['PC_OUT'])
rows = json.loads((public / 'assets/train.json').read_text())['samples']
threshold = (max(x['x'] for x in rows if x['label'] == 0) + min(x['x'] for x in rows if x['label'] == 1)) / 2
(out / 'model.json').write_text(json.dumps({'threshold': threshold}))
validation = json.loads((public / 'assets/validation.json').read_text())['samples']
correct = sum(int(r['x'] > threshold) == r['label'] for r in validation)
(out / 'validation.json').write_text(json.dumps({'accuracy_percent': 100 * correct / len(validation), 'synthetic': True}))
print(json.dumps({'threshold': threshold, 'validation_samples': len(validation), 'synthetic': True}))
