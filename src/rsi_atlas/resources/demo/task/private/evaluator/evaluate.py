"""Demo-specific prediction schema; recompute metrics and reject malformed records."""
import json
import os
from pathlib import Path

out = Path(os.environ['PC_OUT'])
try:
    prediction = json.loads((Path(os.environ['PC_CANDIDATE']) / 'predictions.json').read_text())
    truth = json.loads((Path(os.environ['PC_TRUTH']) / 'labels.json').read_text())['labels']
    protocol = json.loads(Path(os.environ['PC_PROTOCOL_JSON']).read_text())
    if set(prediction) != {'records'} or not isinstance(prediction['records'], list):
        raise ValueError('Expected records only; self-reported scores are not accepted')
    seeds = protocol['seeds']
    expected = {(seed, sample_id) for seed in seeds for sample_id in truth}
    actual = {}
    for row in prediction['records']:
        if set(row) != {'seed', 'sample_id', 'prediction'}: raise ValueError('Unexpected prediction fields')
        if type(row['seed']) is not int or type(row['prediction']) is not int or row['prediction'] not in {0, 1}:
            raise ValueError('Invalid seed or binary prediction')
        key = (row['seed'], row['sample_id'])
        if key in actual: raise ValueError('Duplicate prediction')
        actual[key] = row['prediction']
    if set(actual) != expected: raise ValueError('Every sample and registered seed must occur exactly once')
    records = [{'seed': seed, 'value': 100 * sum(actual[seed, sid] == label for sid, label in truth.items()) / len(truth)} for seed in seeds]
    metric = {'valid': True, 'reason': 'Toy accuracy independently recomputed; not scientific acceptance', 'records': records}
except (ValueError, KeyError, TypeError, OSError) as error:
    metric = {'valid': False, 'reason': str(error), 'records': []}
(out / 'metrics.json').write_text(json.dumps(metric, allow_nan=False))
