from pathlib import Path

from .storage import manifest, sha, verify_manifest, write_json


def export_agent_audit(run_root, release, copier, verifier=verify_manifest):
    run_root, release = Path(run_root), Path(release)
    source = run_root / 'agent_calls'
    calls = sorted(path for path in source.iterdir() if path.is_dir()) if source.is_dir() else []
    if not calls:
        raise ValueError('A real release requires preserved acceptance agent calls')
    expected = manifest(source)
    destination = release / 'audit/agent_calls'
    copier(source, destination)
    verifier(destination, expected)
    write_json(release / 'audit/agent_calls_binding.json', {
        'schema': 'complete_acceptance_agent_audit_v1', 'calls': [path.name for path in calls],
        'files': expected, 'pipeline_version_sha256': sha(run_root / 'pipeline_version.json'),
        'calls_without_receipts': [path.name for path in calls if not (path / 'receipt.json').is_file()],
        'scope': 'Complete run-level existing-package review and pilot request/response/observable-trajectory ledger, including preserved failed or interrupted calls. Private evaluator audit only; never research-agent input. These files alone do not grant scientific acceptance.'})
