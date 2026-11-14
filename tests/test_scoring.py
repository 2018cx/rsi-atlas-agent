import copy
import math
from pathlib import Path
import tempfile
import unittest
from rsi_atlas.core.scoring import compare, score, values, aggregate
from rsi_atlas.core.pipeline import review_pass, REQUIRED_REVIEWS
from helpers import protocol


def metric(a, b=None):
    return {'valid': True, 'reason': 'numeric unit fixture',
            'records': [{'seed': 11, 'value': a}, {'seed': 29, 'value': a if b is None else b}]}


class ScoringTests(unittest.TestCase):
    def test_documented_76_5_example(self):
        p = protocol()
        checks = [{'dimension': d, 'criterion': c, 'passed': False, 'evidence_paths': [], 'explanation': 'fixture'}
                  for d, criteria in p['evidence_rubric'].items() for c in criteria]
        for row in checks[:20]: row.update(passed=True, evidence_paths=['fixture.json'])
        calls = []
        result = score(p, metric(60, 62), metric(70, 74), metric(66, 68), {'checks': checks}, lambda paths: calls.append(paths))
        self.assertEqual(result['total'], 76.5)
        self.assertEqual(len(calls), 20)

    def test_minimize_and_maximize_are_consistent(self):
        p = protocol(); p['direction'] = 'minimize'
        result = compare(p, metric(10), metric(8), metric(9))
        self.assertEqual(result['improvement'], 10)
        self.assertEqual(result['downstream_attainment'], 15)

    def test_reference_threshold_strict_and_attainment_bounded(self):
        p = protocol()
        with self.assertRaisesRegex(ValueError, 'Reference gain not qualified'):
            compare(p, metric(50), metric(50.5), metric(60))
        result = compare(p, metric(50), metric(100), metric(25, 125))
        self.assertEqual([r['raw_attainment_percent'] for r in result['pairs']], [-50, 150])
        self.assertEqual(result['downstream_attainment'], 15)
        self.assertEqual(compare(p, metric(50), metric(100), metric(50.5))['improvement'], 0)

    def test_seed_roster_and_finite_values_required(self):
        invalid = [metric(True), metric(math.nan), metric(math.inf),
            {'valid': False, 'reason': 'invalid prediction', 'records': []},
            {'valid': True, 'reason': 'missing seed', 'records': [{'seed': 11, 'value': 5}]},
            {'valid': True, 'reason': 'duplicate seed', 'records': [{'seed': 11, 'value': 5}] * 2}]
        for m in invalid:
            with self.subTest(m=m), self.assertRaises(Exception): values(m, [11, 29])

    def test_missing_or_duplicate_evidence_cannot_score(self):
        p = protocol()
        for checks in [[], [{'dimension': 'cost', 'criterion': 'unknown', 'passed': True, 'evidence_paths': []}] * 24]:
            with self.assertRaisesRegex(ValueError, 'missing or duplicated'):
                score(p, metric(50), metric(100), metric(75), {'checks': checks}, lambda paths: None)

    def test_fixed_task_roster_cannot_selectively_average(self):
        self.assertIsNone(aggregate(['a', 'b'], {'a': {'total': 80}})['mean'])
        self.assertEqual(aggregate(['a', 'b'], {'a': {'total': 80}, 'b': {'total': 60}})['mean'], 70)

    def test_method_review_requires_all_checks_and_real_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); (root / 'evidence.json').write_text('{}')
            checks = [{'criterion': c, 'passed': True, 'evidence_paths': ['evidence.json'], 'explanation': 'test'}
                      for c in REQUIRED_REVIEWS['pilot_review']]
            review_pass('pilot_review', {'decision': 'pass', 'checks': checks}, root)
            with self.assertRaises(ValueError): review_pass('pilot_review', {'decision': 'pass', 'checks': checks[:-1]}, root)
            (root / 'evidence.json').unlink()
            with self.assertRaisesRegex(ValueError, 'nonexistent'): review_pass('pilot_review', {'decision': 'pass', 'checks': checks}, root)
