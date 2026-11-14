"""Check source, command surface, prompts and distribution archives for scope."""
import ast
import configparser
import json
from pathlib import Path
import sys
import tarfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from rsi_atlas.core.agent import PROMPTS
from rsi_atlas.core.contracts import PAYLOADS
from rsi_atlas.core.pipeline import EvaluationPipeline
from rsi_atlas.cli import parser

STAGES = {'audit', 'pilot', 'pilot_assess', 'pilot_review', 'evidence_score'}
COMMANDS = {'doctor', 'schema', 'validate-task', 'validate-public', 'validate-submission',
            'accept', 'export-public', 'package', 'verify-release', 'solve',
            'bind-submission', 'pack-submission', 'evaluate', 'demo'}
FORBIDDEN_FUNCTIONS = {'build_task', 'verify_citations', 'snapshot'}
FORBIDDEN_PROMPTS = {'select.md', 'evidence.md', 'design.md', 'implement.md', 'calibrate.md', 'package.md'}


def inspect_member(name, data, errors):
    parts = Path(name).parts
    if 'paperchain' in parts:
        errors.append('Old full pipeline package remains: ' + name)
    if 'prompts' in parts and Path(name).name in FORBIDDEN_PROMPTS:
        errors.append('Question-generation prompt remains: ' + name)
    if name.endswith('.py') and ('src' in parts or 'rsi_atlas' in parts) and 'tests' not in parts:
        tree = ast.parse(data.decode(), filename=name)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in FORBIDDEN_FUNCTIONS:
                errors.append('Question construction function remains: ' + name + ':' + node.name)
    if name.endswith('entry_points.txt'):
        entries = configparser.ConfigParser(); entries.read_string(data.decode())
        if set(entries['console_scripts']) != {'rsi-atlas'}:
            errors.append('Unexpected console entrypoint: ' + name)


def verify(root=ROOT):
    errors = []
    if (root / 'src/paperchain').exists(): errors.append('Old package directory remains')
    commands = set(next(a for a in parser()._actions if hasattr(a, 'choices') and isinstance(a.choices, dict)).choices)
    if commands != COMMANDS: errors.append('CLI scope mismatch')
    if set(PAYLOADS) != STAGES: errors.append('Agent stage scope mismatch')
    if {p.stem for p in PROMPTS.glob('*.md')} != STAGES | {'common'}: errors.append('Prompt inventory mismatch')
    if any(hasattr(EvaluationPipeline, name) for name in ['create', 'run', 'build_task', 'verify_inputs']):
        errors.append('Whole-chain pipeline method remains')
    project = tomllib.loads((root / 'pyproject.toml').read_text())
    if set(project['project']['scripts']) != {'rsi-atlas'}: errors.append('Legacy entrypoint remains')
    for path in (root / 'src').rglob('*'):
        if path.is_file() and '__pycache__' not in path.parts:
            inspect_member(path.relative_to(root).as_posix(), path.read_bytes(), errors)
    archives = []
    for path in sorted((root / 'dist').glob('*')):
        if path.suffix == '.whl':
            with zipfile.ZipFile(path) as archive:
                for name in archive.namelist(): inspect_member(name, archive.read(name), errors)
            archives.append(path.name)
        elif path.name.endswith('.tar.gz'):
            with tarfile.open(path, 'r:gz') as archive:
                for item in archive.getmembers():
                    if item.isfile(): inspect_member(item.name, archive.extractfile(item).read(), errors)
            archives.append(path.name)
    return {'downstream_only': not errors, 'supported_steps': [10, 11, 12, 13, 14, 15],
            'agent_stages': sorted(STAGES), 'commands': sorted(commands),
            'distribution_archives_checked': archives, 'errors': errors}


if __name__ == '__main__':
    result = verify()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(bool(result['errors']))
