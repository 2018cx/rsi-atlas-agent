"""No private labels are supplied to this program."""
import json
import os
from pathlib import Path

threshold = json.loads((Path(os.environ['PC_TRAINED']) / 'model.json').read_text())['threshold']
samples = json.loads((Path(os.environ['PC_INPUTS']) / 'inputs.json').read_text())['samples']
protocol = json.loads((Path(os.environ['PC_PUBLIC']) / 'protocol.json').read_text())
records = [{'seed': seed, 'sample_id': row['sample_id'], 'prediction': int(row['x'] > threshold)}
           for seed in protocol['seeds'] for row in samples]
(Path(os.environ['PC_OUT']) / 'predictions.json').write_text(json.dumps({'records': records}))
