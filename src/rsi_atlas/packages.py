"""Read-only validation, identity binding and explicit public/private exports."""
import ast
import json
from pathlib import Path
import zipfile

from rsi_atlas.core.contracts import PROTOCOL, validate
from rsi_atlas.core.pipeline import EvaluationPipeline, public_protocol
from rsi_atlas.core.scoring import compare
from rsi_atlas.core.storage import copy_exact, manifest, read_json, reject_credentials, safe_path, sha, write_json
from .contracts import TASK, IDENTITY, SUBMISSION


def fresh(path):
    path = Path(path).absolute()
    if path.exists() or path.is_symlink():
        raise ValueError("Output must be a new path: " + str(path))
    return path


def check_tree(root):
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("A regular directory is required: " + str(root))
    rows = manifest(root)
    for row in rows:
        p = safe_path(root, row["path"])
        if p.suffix.lower() in {".json", ".md", ".py", ".txt", ".yaml", ".yml", ".toml", ".env", ".key", ".pem"}:
            if p.stat().st_size > 16 * 1024**2:
                raise ValueError("Oversized text material: " + row["path"])
            reject_credentials(p.read_text(encoding="utf-8"), row["path"])
    return rows


def required(root, paths):
    for name in paths:
        if not safe_path(root, name).is_file():
            raise ValueError("Missing required file: " + name)


def validate_task(root, allow_synthetic=False):
    root = Path(root).absolute()
    check_tree(root)
    required(root, ["task.json", "public/task.md", "public/protocol.json", "public/submission_contract.json",
                    "private/protocol.json", "private/reference_metrics.json", "private/evaluator/evaluate.py",
                    "private/experiment_image_identity.json", "audit/evidence.json", "audit/calibration.json", "audit/grouping.json"])
    task = read_json(root / "task.json")
    validate(TASK, task)
    from rsi_atlas.core.inputs import check_id
    check_id(task["task_id"])
    grouping = read_json(root / "audit/grouping.json")
    if not isinstance(grouping.get("group_id"), str) or not grouping["group_id"] or not isinstance(grouping.get("group_keys"), list) or not grouping["group_keys"] or not all(isinstance(x, str) and x for x in grouping["group_keys"]):
        raise ValueError("Explicit grouping provenance with group_id and group_keys is required")
    if task["synthetic"] and not allow_synthetic:
        raise ValueError("Synthetic material cannot enter formal acceptance/evaluation")
    protocol = read_json(root / "private/protocol.json")
    validate(PROTOCOL, protocol)
    if read_json(root / "public/protocol.json") != public_protocol(protocol):
        raise ValueError("Public protocol must equal the documented public projection of the private protocol")
    for name in ["private/evaluation_inputs", "private/truth"]:
        if not (root / name).is_dir() or not manifest(root / name):
            raise ValueError("Nonempty directory required: " + name)
    ast.parse((root / "private/evaluator/evaluate.py").read_text(encoding="utf-8"))
    reference = read_json(root / "private/reference_metrics.json")
    compare(protocol, reference["baseline"], reference["reference"], reference["reference"])
    identity = read_json(root / "private/experiment_image_identity.json")
    if not task["synthetic"]:
        import re
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", identity.get("image_id", "")):
            raise ValueError("A real Docker image ID from reference execution is required")
    # These JSON records are provenance inputs, not automatically trusted approval.
    for name in ["audit/evidence.json", "audit/calibration.json", "public/submission_contract.json"]:
        if not isinstance(read_json(root / name), dict):
            raise ValueError("Object required: " + name)
    if list((root / "public").rglob("EXTERNAL_ASSET.json")) and not (root / "private/external_assets/binding.json").is_file():
        raise ValueError("External descriptors require private/external_assets identity registry")
    return {"status": "structurally_valid", "task": task, "protocol": protocol,
            "reference_gap_qualified": True, "scientific_acceptance": False,
            "files": manifest(root)}


def validate_public(root, allow_synthetic=False):
    root = Path(root).absolute()
    check_tree(root)
    if {p.name for p in root.iterdir()} != {"public", "public_manifest.json", "task_identity.json"}:
        raise ValueError("Public transport root must contain only public/, public_manifest.json and task_identity.json")
    required(root, ["public/task.md", "public/protocol.json", "public/submission_contract.json"])
    identity = read_json(root / "task_identity.json")
    validate(IDENTITY, identity)
    from rsi_atlas.core.inputs import check_id
    check_id(identity["task_id"])
    if identity["synthetic"] and not allow_synthetic:
        raise ValueError("Synthetic public package is demo-only")
    if sha(root / "public_manifest.json") != identity["public_manifest_sha256"]:
        raise ValueError("Public manifest identity mismatch")
    if manifest(root / "public") != read_json(root / "public_manifest.json"):
        raise ValueError("Public files changed")
    protocol = read_json(root / "public/protocol.json")
    if "reference_budget" in protocol or "paper_protocol_differences" in protocol:
        raise ValueError("Private protocol fields in public package")
    # Validate public fields with a nonexecuted placeholder for the omitted private budget.
    validate(PROTOCOL, {**protocol, "reference_budget": protocol["train_budget"],
                        "paper_protocol_differences": "private; not supplied to participant"})
    return identity


def export_public(release, out):
    release, out = Path(release), fresh(out)
    if not release.is_dir():
        raise ValueError("Restore the complete release archive to a trusted directory before export")
    if out.resolve().is_relative_to(release.resolve()):
        raise ValueError("Public export output must be outside the frozen release")
    record = EvaluationPipeline.verify_release(release)
    out.mkdir(parents=True)
    copy_exact(release / "public", out / "public")
    write_json(out / "public_manifest.json", manifest(out / "public"))
    write_json(out / "task_identity.json", {
        "schema": "rsi_atlas_public_v1", "task_id": record["task_id"],
        "task_version": record["version"], "public_manifest_sha256": sha(out / "public_manifest.json"),
        "synthetic": False})
    validate_public(out)
    return {"status": "public_exported", "directory": str(out), "private_material_exported": False}


def validate_submission(root):
    root = Path(root)
    check_tree(root)
    required(root, ["train.py", "predict.py", "README.md", "report.md", "submission_identity.json"])
    identity = read_json(root / "submission_identity.json")
    validate(SUBMISSION, identity)
    from rsi_atlas.core.inputs import check_id
    check_id(identity["task_id"])
    for p in root.rglob("*.py"):
        ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
    return identity


def bind_submission(root, public):
    root = Path(root)
    identity = validate_public(public)
    target = fresh(root / "submission_identity.json")
    required(root, ["train.py", "predict.py", "README.md", "report.md"])
    check_tree(root)
    write_json(target, {**identity, "schema": "rsi_atlas_submission_v1"})
    validate_submission(root)
    return {"status": "submission_bound", "identity": str(target), "scientific_acceptance": False}


def zip_directory(source, output):
    source, output = Path(source), fresh(output)
    if output.resolve().is_relative_to(source.resolve()):
        raise ValueError("Archive output must be outside its source directory")
    rows = check_tree(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    # No archive is silently replaced; the source is verified again after streaming.
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for row in rows:
            z.write(source / row["path"], row["path"])
    if manifest(source) != rows:
        raise ValueError("Source changed during packaging; archive must not be used")
    return {"path": str(output), "sha256": sha(output), "bytes": output.stat().st_size}


def package_release(release, out):
    out = fresh(out)
    if out.resolve().is_relative_to(Path(release).resolve()):
        raise ValueError("Delivery output must be outside the frozen release")
    EvaluationPipeline.verify_release(release)
    out.mkdir(parents=True)
    export_public(release, out / "public_bundle")
    public_zip = zip_directory(out / "public_bundle", out / "question-public.zip")
    evaluator_zip = zip_directory(release, out / "evaluation-private.zip")
    record = {"schema": "rsi_atlas_delivery_v1", "public": public_zip, "evaluator_only": evaluator_zip,
              "warning": "evaluation-private.zip includes public, private and audit; never send it to a participant"}
    write_json(out / "delivery_manifest.json", record)
    return record
