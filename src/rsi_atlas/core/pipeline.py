import hashlib
import json
from pathlib import Path
import time
from .agent import CodexAgent
from .contracts import CONFIG, PAYLOADS, validate
from .execution import DockerRunner
from .errors import StageFailure
from .external_assets import ExternalAssets
from .scoring import score, values
from .storage import manifest, read_json, safe_path, sha, trusted_job_receipts, verify_manifest, write_files, write_json, copy_exact

REQUIRED_REVIEWS = {'audit': {'negative_fixtures', 'no_answer_leakage', 'grouping', 'evaluator_independence', 'scoring_consistency', 'public_sufficient', 'method_fidelity', 'no_secret_material'}, 'pilot_review': {'hypothesis_before_experiment', 'controlled_ablation', 'public_only_sufficiency', 'independent_replay', 'method_validity', 'failure_disclosure', 'baseline_execution', 'budget_feasible'}}

def review_pass(stage, payload, root=None):
    checks = payload['checks']
    criteria = [item['criterion'] for item in checks]
    if len(set(criteria)) != len(criteria) or not REQUIRED_REVIEWS[stage].issubset(criteria):
        raise ValueError('Missing or duplicate mandatory review checks: ' + stage)
    if payload['decision'] != 'pass' or not all(item['passed'] for item in checks):
        status = 'rejected' if payload['decision'] == 'reject' else 'needs_revision'
        raise StageFailure(status, 'Review requires revision/rejection: ' + stage)
    for item in checks:
        if not item['evidence_paths']:
            raise ValueError('Review check lacks evidence: ' + item['criterion'])
        if root:
            for relative in item['evidence_paths']:
                if not safe_path(root, relative).is_file():
                    raise ValueError('Review cited nonexistent evidence: ' + relative)

def gate_evidence(root, paths):
    if not paths:
        raise ValueError('Positive evidence claim needs artifact references')
    for relative in paths:
        path = safe_path(root, relative)
        if not path.is_file():
            raise ValueError('Evidence artifact missing: ' + relative)

def public_protocol(protocol):
    return {key: value for key, value in protocol.items()
            if key not in {'paper_protocol_differences', 'reference_budget'}}

class EvaluationPipeline:
    def __init__(self, root, config, agent=None, runner=None):
        self.root = Path(root).resolve()
        validate(CONFIG, config)
        self.config = config
        self.external_assets = ExternalAssets(self.root, config)
        self.agent = agent or CodexAgent(config, self.root)
        if runner is not None:
            self.runner = runner
        else:
            self.runner = DockerRunner(config)

    def copy(self, source, destination):
        copy_exact(source, destination)

    def agent_step(self, task, stage, context, materials, public_only=False, label=None):
        if stage not in PAYLOADS:
            raise ValueError('Unsupported downstream stage: ' + str(stage))
        record = task / 'stages' / ((label or stage) + '.json')
        fingerprint = hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()
        if record.exists():
            saved = read_json(record)
            if saved['context_sha256'] != fingerprint:
                raise ValueError('Stage context changed; new task version required')
            return saved['response']
        response = self.agent.invoke(stage, context, materials, public_only=public_only)
        write_json(record, {'context_sha256': fingerprint, 'response': response})
        return response

    def job(self, task, name, program, entry, mounts, budget):
        external_checks = []
        verified_identities = {}
        try:
            mounts = self.external_assets.for_job(task, mounts, external_checks, verified_identities)
        finally:
            if external_checks:
                write_json(task / 'external_verifications' / (name + '_' + str(time.time_ns()) + '.json'), external_checks)
        directory = task / 'jobs' / name
        mount_files = {}
        for target, path in mounts.items():
            if target in verified_identities:
                verified = verified_identities[target]
                if verified['source'] != str(Path(path).resolve()):
                    raise ValueError('Verified external data path changed within this job')
                mount_files[target] = verified['files']
            else:
                mount_files[target] = manifest(path) if Path(path).is_dir() else [{'sha256': sha(path)}]
        input_identity = {'program': manifest(program), 'entry': entry, 'budget': budget, 'mounts': mount_files}
        registration = task / 'job_inputs' / (name + '.json')
        if registration.exists() and read_json(registration) != input_identity:
            raise ValueError('Job inputs changed; cached outputs cannot be reused')
        write_json(registration, input_identity)
        if (directory / 'receipt.json').exists() and read_json(directory / 'receipt.json')['status'] == 'completed':
            verify_manifest(directory / 'out', read_json(directory / 'output_manifest.json'))
            return directory / 'out'
        if directory.exists():
            raise ValueError('Previous job failed or interrupted; preserved at ' + str(directory))
        trusted_receipts = trusted_job_receipts(self.root)
        consumed = sum(read_json(path).get('elapsed_seconds', 0) for path in trusted_receipts)
        consumed += sum(read_json(path).get('stage_seconds', 0) for path in (self.root / 'agent_calls').glob('*/receipt.json'))
        if consumed + budget['seconds'] > self.config['max_run_seconds']:
            raise ValueError('Insufficient remaining aggregate run budget for this job')
        return self.runner.run(directory, program, entry, mounts, budget)

    def run_public_pilot(self, task, public, protocol):
        pilot_materials = task / 'pilot_public_materials'
        if not pilot_materials.exists():
            self.copy(public, pilot_materials)
        public_feedback = []
        selected = None
        for trial in range(1, protocol['maximum_experiments'] + 1):
            pilot = self.agent_step(task, 'pilot', {'public_protocol': public_protocol(protocol),
                'instructions': 'Use only public materials and previous training/validation feedback. No hidden material is provided.',
                'attempt': trial, 'previous_public_feedback': public_feedback},
                pilot_materials, public_only=True, label='pilot_plan_' + str(trial))
            submission = task / ('pilot_submission_' + str(trial))
            write_files(submission, pilot['files'], ['train.py', 'predict.py', 'code/', 'configs/', 'README.md', 'report.md'])
            write_json(task / ('pilot_preregistration_' + str(trial) + '.json'),
                       {'attempt': trial, 'plan': pilot['payload'], 'submission_manifest': manifest(submission)})
            trained = self.job(task, 'pilot_train_' + str(trial), submission, 'train.py', {'/public': public}, protocol['train_budget'])
            feedback = pilot_materials / 'feedback' / str(trial)
            if not feedback.exists():
                feedback.mkdir(parents=True)
                for path in trained.rglob('*'):
                    if path.is_file() and path.suffix.lower() in {'.json', '.jsonl', '.md', '.txt', '.log', '.csv'}:
                        self.copy(path, feedback / 'artifacts' / path.relative_to(trained))
                for log_name in ['receipt.json', 'stdout.log', 'stderr.log']:
                    log = trained.parent / log_name
                    if log.exists():
                        self.copy(log, feedback / log_name)
            public_feedback.append({'attempt': trial, 'preregistered_hypothesis': pilot['payload']['hypothesis'],
                                    'feedback_directory': 'feedback/' + str(trial)})
            assessment = self.agent_step(task, 'pilot_assess', {'public_protocol': public_protocol(protocol),
                'completed_attempts': public_feedback, 'remaining_attempts': protocol['maximum_experiments'] - trial},
                pilot_materials, public_only=True, label='pilot_assess_' + str(trial))['payload']
            gate_evidence(pilot_materials, assessment['validation_evidence'])
            if not 1 <= assessment['selected_attempt'] <= trial:
                raise ValueError('Pilot selected an experiment that has not run')
            if assessment['decision'] == 'finalize':
                selected = assessment['selected_attempt']
                break
        if selected is None:
            raise ValueError('Research pilot exhausted experiment budget without final submission')
        submission = task / ('pilot_submission_' + str(selected))
        trained = task / 'jobs' / ('pilot_train_' + str(selected)) / 'out'
        write_json(task / 'pilot_selection.json', {'selected_attempt': selected,
                   'selection_basis': 'Public training/validation feedback only, before any hidden prediction evaluation'})
        return submission, trained

    def evaluate_submission(self, task, submission, public, protocol, evaluator, reference, prefix, trained=None):
        for entry in ['train.py', 'predict.py']:
            if not (submission / entry).is_file():
                raise ValueError('Submission missing ' + entry)
        if trained is None:
            trained = self.job(task, prefix + '_train', submission, 'train.py', {'/public': public}, protocol['train_budget'])
        outputs = []
        for repetition in range(2):
            predicted = self.job(task, prefix + '_predict_' + str(repetition), submission, 'predict.py',
                {'/public': public, '/trained': trained, '/inputs': reference / 'evaluation_inputs'}, protocol['predict_budget'])
            prediction = predicted / 'predictions.json'
            read_json(prediction)
            sanitized = task / (prefix + '_predictions_' + str(repetition))
            sanitized.mkdir(exist_ok=True)
            target = sanitized / 'predictions.json'
            if target.exists():
                if sha(target) != sha(prediction):
                    raise ValueError('Preserved independent prediction changed')
            else:
                self.copy(prediction, target)
            evaluated = self.job(task, prefix + '_evaluate_' + str(repetition), evaluator, 'evaluate.py',
                {'/candidate': sanitized, '/truth': reference / 'private', '/protocol.json': task / 'protocol.json'}, protocol['evaluation_budget'])
            metric = read_json(evaluated / 'metrics.json')
            outputs.append(metric)
        first, second = [values(metric, protocol['seeds']) for metric in outputs]
        if any(abs(first[seed] - second[seed]) > protocol['replay_tolerance'] for seed in protocol['seeds']):
            raise ValueError('Fresh prediction replay failed tolerance')
        write_json(task / (prefix + '_independent_metrics.json'), outputs[0])
        write_json(task / (prefix + '_evaluation_binding.json'), {
            'submission': manifest(submission), 'trained_artifacts': manifest(trained),
            'public': manifest(public), 'protocol_sha256': sha(task / 'protocol.json'),
            'evaluator': manifest(evaluator), 'evaluation_inputs': manifest(reference / 'evaluation_inputs'),
            'predictions': [{'repetition': index, 'sha256': sha(task / (prefix + '_predictions_' + str(index)) / 'predictions.json')}
                            for index in range(2)],
            'metrics_sha256': sha(task / (prefix + '_independent_metrics.json')),
            'scientific_validity': 'Pending mandatory independent method and execution review; metrics.valid is numerical-format validity only'})
        return outputs[0]

    @staticmethod
    def verify_release(release):
        release = Path(release)
        if release.is_file():
            raise ValueError('Restore a trusted directory release before verification')
        record = read_json(release / 'release_manifest.json')
        actual = [item for item in manifest(release) if item['path'] != 'release_manifest.json']
        if record['status'] != 'frozen' or record['synthetic'] or actual != record['files']:
            raise ValueError('Release is altered, synthetic, or not frozen')
        return record

def evaluate_release(release, submission, output, config):
    release, output = Path(release).resolve(), Path(output).resolve()
    if release.is_file():
        raise ValueError('Restore the complete archive to a fresh directory before downstream evaluation; private/audit material must remain outside research mounts')
    record = EvaluationPipeline.verify_release(release)
    if (release / 'evaluation_entrypoint.json').exists():
        raise ValueError('This release requires its owned evaluation entrypoint; generic prediction-only evaluation is disabled. Follow evaluation_entrypoint.json in the verified release before starting any training or agent calls.')
    if record.get('task_type', 'generic_research') != 'generic_research':
        raise ValueError('Only existing generic research task packages are supported')
    output.mkdir(parents=True, exist_ok=False)
    pipeline = EvaluationPipeline(output, config)
    public = release / 'public'
    private = release / 'private'
    if (private / 'external_assets').exists():
        pipeline.copy(private / 'external_assets', output / 'external_assets')
    if (private / 'public_external_assets.json').exists():
        pipeline.copy(private / 'public_external_assets.json', output / 'public_external_assets.json')
    protocol = read_json(private / 'protocol.json')
    pipeline.copy(submission, output / 'submission')
    pipeline.copy(private / 'protocol.json', output / 'protocol.json')
    pipeline.copy(private / 'truth', output / 'reference/private')
    pipeline.copy(private / 'evaluation_inputs', output / 'reference/evaluation_inputs')
    pipeline.copy(private / 'experiment_image_identity.json', output / 'experiment_image_identity.json')
    metric = pipeline.evaluate_submission(output, output / 'submission', public, protocol, private / 'evaluator',
                                          output / 'reference', 'submission')
    references = read_json(private / 'reference_metrics.json')
    context = {'protocol': protocol, 'reference_metrics': references, 'submission_metrics': metric,
               'release_identity': record['version'], 'scored_submission': 'submission'}
    validity = pipeline.agent_step(output, 'pilot_review', {**context,
        'review_scope': 'Independent downstream submission validity review. Require actual public-only experiments, correct baseline, preregistered hypothesis, controlled ablation, replay, budget and failure disclosure. Numerical improvement is not required for validity.'}, output)['payload']
    review_pass('pilot_review', validity, output)
    write_json(output / 'validity_receipt.json', {'accepted': True,
        'binding_sha256': sha(output / 'submission_evaluation_binding.json'),
        'review_sha256': sha(output / 'stages/pilot_review.json'),
        'scope': 'Mandatory source/artifact semantic review plus actual independent execution; not a general mathematical proof'})
    evidence = pipeline.agent_step(output, 'evidence_score', context, output)['payload']
    result = score(protocol, references['baseline'], references['reference'], metric, evidence,
                   lambda paths: gate_evidence(output, paths))
    result.update({'task_id': record['task_id'], 'task_version': record['version'],
                   'submission_manifest': manifest(output / 'submission'),
                   'evidence_judge': 'Codex + openai/gpt-6-astra; rubric-guided semantic assessment with artifact citations',
                   'numeric_metrics': 'Recomputed in evaluator container; no submission self-reported score consumed'})
    write_json(output / 'score.json', result)
    return result
