from jsonschema import Draft202012Validator

def obj(properties):
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}

def array(items):
    return {'type': 'array', 'items': items}

TEXT = {'type': 'string', 'minLength': 1}

BOOL = {'type': 'boolean'}

POSITIVE = {'type': 'number', 'exclusiveMinimum': 0}

INTEGER = {'type': 'integer', 'minimum': 1}

STRINGS = array(TEXT)

FILE = obj({'path': TEXT, 'content': {'type': 'string'}})

BUDGET = obj({'seconds': INTEGER, 'memory_mb': INTEGER, 'cpus': POSITIVE, 'gpu': BOOL,
              'output_mb': INTEGER, 'max_files': INTEGER})

PROTOCOL = obj({
    'mode': {'type': 'string', 'const': 'research'}, 'public_asset_ids': STRINGS,
    'seeds': {'type': 'array', 'items': {'type': 'integer'}, 'minItems': 2, 'uniqueItems': True},
    'metric_name': TEXT, 'direction': {'type': 'string', 'enum': ['minimize', 'maximize']},
    'minimum_reference_gain': POSITIVE, 'replay_tolerance': POSITIVE,
    'data_definition': TEXT, 'split_definition': TEXT, 'test_history': TEXT,
    'baseline_identity': TEXT, 'training_rules': TEXT, 'paper_protocol_differences': TEXT,
    'cost_measurement': TEXT, 'allowed_information': TEXT,
    'submission_interface': {'type': 'string', 'const': 'train.py + predict.py -> predictions.json'},
    'reference_budget': BUDGET, 'train_budget': BUDGET, 'predict_budget': BUDGET,
    'evaluation_budget': BUDGET, 'maximum_experiments': INTEGER,
    'scientific_acceptance': TEXT, 'mechanism_tests': STRINGS,
    'evidence_rubric': obj({name: {'type': 'array', 'items': TEXT, 'minItems': 4, 'maxItems': 4, 'uniqueItems': True}
                           for name in ['reproducibility', 'baseline', 'problem_verification', 'cost', 'mechanism', 'consistency']})
})

REVIEW = obj({'decision': {'type': 'string', 'enum': ['pass', 'revise', 'reject']}, 'checks': array(obj({
    'criterion': TEXT, 'passed': BOOL, 'evidence_paths': STRINGS, 'explanation': TEXT})),
    'limitations': STRINGS})

METRICS = obj({'valid': BOOL, 'reason': TEXT, 'records': array(obj({
    'seed': {'type': 'integer'}, 'value': {'type': 'number'}}))})

def validate(schema, value):
    Draft202012Validator(schema).validate(value)

# Only post-package stages can be requested by an agent.
PAYLOADS = {
    'audit': REVIEW,
    'pilot': obj({'hypothesis': TEXT, 'experiment_plan': TEXT, 'submission_files': STRINGS}),
    'pilot_assess': obj({'decision': {'type': 'string', 'enum': ['finalize', 'iterate']},
                         'selected_attempt': INTEGER, 'validation_evidence': STRINGS, 'reason': TEXT}),
    'pilot_review': REVIEW,
    'evidence_score': obj({'checks': array(obj({'dimension': TEXT, 'criterion': TEXT,
        'passed': BOOL, 'evidence_paths': STRINGS, 'explanation': TEXT}))}),
}

CONFIG = obj({
    'codex_command': STRINGS, 'model': {'const': 'openai/gpt-6-astra'},
    'base_url': TEXT, 'api_key_env': TEXT,
    'agent_timeout_seconds': INTEGER, 'max_agent_calls': INTEGER,
    'max_context_reads': {'type': 'integer', 'minimum': 0},
    'max_prompt_bytes': INTEGER, 'max_response_bytes': INTEGER,
    'experiment_image': TEXT, 'pilot_codex_image': TEXT,
    'gpu_device': TEXT, 'max_run_seconds': INTEGER,
})
CONFIG['properties'].update({
    'execution_backend': {'enum': ['docker']},
    'release_storage': {'enum': ['directory']},
    'copy_policy': {'enum': ['auto']},
    'external_asset_locations': {'type': 'object', 'additionalProperties': TEXT},
    'max_draft_rounds': INTEGER, 'max_draft_bytes': INTEGER,
    'agent_log_reserve_bytes': {'type': 'integer', 'minimum': 0},
})


def response_schema(stage):
    if stage not in PAYLOADS:
        raise ValueError('Unsupported downstream stage: ' + str(stage))
    schema = obj({'status': {'type': 'string', 'enum': ['complete', 'needs_context', 'blocked', 'reject']},
                'reason': TEXT, 'read_requests': STRINGS, 'files': array(FILE),
                'payload': {'anyOf': [PAYLOADS[stage], {'type': 'null'}]}})
    schema['properties']['retain_documents'] = {'anyOf': [{'type': 'array', 'items': TEXT, 'uniqueItems': True}, {'type': 'null'}]}
    schema['required'].append('retain_documents')
    if stage == 'pilot':
        schema['properties']['status']['enum'].append('in_progress')
    return schema
