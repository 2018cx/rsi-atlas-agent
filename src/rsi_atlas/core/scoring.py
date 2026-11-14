import math
import statistics

from .contracts import METRICS, validate


DIMENSIONS = ['reproducibility', 'baseline', 'problem_verification', 'cost', 'mechanism', 'consistency']


def values(metric, seeds):
    validate(METRICS, metric)
    if not metric['valid']:
        raise ValueError('Independent evaluator rejected prediction: ' + metric['reason'])
    records = metric['records']
    if len(records) != len(seeds) or sorted(item['seed'] for item in records) != sorted(seeds):
        raise ValueError('Every registered seed must occur exactly once')
    if any(isinstance(item['value'], bool) or not math.isfinite(item['value']) for item in records):
        raise ValueError('Nonfinite or boolean metric')
    return {item['seed']: item['value'] for item in records}


def compare(protocol, baseline, reference, submission):
    seeds = protocol['seeds']
    baseline, reference, submission = [values(metric, seeds) for metric in [baseline, reference, submission]]
    sign = 1 if protocol['direction'] == 'minimize' else -1
    rows = []
    for seed in seeds:
        gap = sign * (baseline[seed] - reference[seed])
        gain = sign * (baseline[seed] - submission[seed])
        if gap <= protocol['minimum_reference_gain']:
            raise ValueError('Reference gain not qualified; do not remove seed or invent denominator')
        ratio = gain / gap
        rows.append({'seed': seed, 'baseline': baseline[seed], 'reference': reference[seed],
                     'submission': submission[seed], 'gain': gain, 'reference_gap': gap,
                     'raw_attainment_percent': 100 * ratio, 'bounded_attainment': max(0, min(1, ratio))})
    return {'pairs': rows,
            'improvement': 10 * statistics.mean(row['gain'] > protocol['minimum_reference_gain'] for row in rows),
            'downstream_attainment': 30 * statistics.mean(row['bounded_attainment'] for row in rows),
            'definition': 'Fraction of matched-protocol baseline-to-reference gap closed, not percentage of original-paper absolute score'}


def score(protocol, baseline, reference, submission, evidence, check_evidence):
    result = compare(protocol, baseline, reference, submission)
    dimensions = {'improvement': result['improvement'], 'downstream_attainment': result['downstream_attainment']}
    expected = {(dimension, criterion) for dimension in DIMENSIONS for criterion in protocol['evidence_rubric'][dimension]}
    actual = {(item['dimension'], item['criterion']) for item in evidence['checks']}
    if actual != expected or len(actual) != len(evidence['checks']):
        raise ValueError('Evidence checks missing or duplicated')
    for dimension in DIMENSIONS:
        checks = [item for item in evidence['checks'] if item['dimension'] == dimension]
        for item in checks:
            if item['passed']:
                check_evidence(item['evidence_paths'])
        dimensions[dimension] = 2.5 * sum(item['passed'] for item in checks)
    return {**result, 'dimensions': dimensions, 'total': sum(dimensions.values()),
            'evidence_checks': evidence['checks'], 'rubric': 'six evidence dimensions 60 + improvement 10 + attainment 30'}


def aggregate(task_ids, scores):
    if not task_ids or len(set(task_ids)) != len(task_ids) or set(scores) - set(task_ids):
        raise ValueError('Invalid fixed task roster')
    missing = [task for task in task_ids if task not in scores or scores[task].get('total') is None]
    for item in scores.values():
        value = item.get('total')
        if value is not None and (isinstance(value, bool) or not math.isfinite(value) or not 0 <= value <= 100):
            raise ValueError('Invalid score')
    return {'mean': None if missing else statistics.mean(scores[task]['total'] for task in task_ids),
            'required_tasks': len(task_ids), 'missing_or_invalid': missing}
