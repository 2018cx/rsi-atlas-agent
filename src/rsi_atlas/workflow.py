"""Production orchestration. Formal execution always delegates to DockerRunner."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from rsi_atlas.core.agent import PROMPTS
from rsi_atlas.core.audit_archive import export_agent_audit
from rsi_atlas.core.contracts import CONFIG, validate
from rsi_atlas.core.external_assets import register_external_asset
from rsi_atlas.core.pipeline import EvaluationPipeline, evaluate_release, gate_evidence, review_pass
from rsi_atlas.core.scoring import score
from rsi_atlas.core.storage import copy_exact, manifest, read_json, sha, write_json
from .packages import (bind_submission, fresh, validate_public, validate_submission, validate_task)


def configuration(path):
    config = read_json(path)
    validate(CONFIG, config)
    if config.get("execution_backend", "docker") != "docker":
        raise ValueError("Atlas formal commands support Docker only")
    if config.get("release_storage", "directory") != "directory":
        raise ValueError("Atlas acceptance uses directory releases; use package for split ZIP delivery")
    if config.get("copy_policy", "auto") != "auto":
        raise ValueError("Atlas supports auto copy policy only")
    return config


def require_formal_host():
    if sys.platform != "linux" or not hasattr(os, "posix_fallocate"):
        raise RuntimeError("Formal agent execution requires a Linux host with os.posix_fallocate for bounded log capture. macOS supports validation, packaging and the synthetic demo; use a Linux machine/VM for accept/solve/evaluate.")


def record_version(root, config):
    write_json(root / "config.json", config)
    import rsi_atlas.core as core
    write_json(root / "pipeline_version.json", {"schema_version": 1,
        "code": manifest(Path(core.__file__).parent), "prompt_files": manifest(PROMPTS),
        "atlas_code": manifest(Path(__file__).parent), "config_sha256": sha(root / "config.json"),
        "prompt_provenance": "Newly authored Atlas prompts, not recovered upstream originals"})


def copy_external(private, run, task):
    if (private / "external_assets").is_dir():
        copy_exact(private / "external_assets", run / "external_assets")
    if (private / "public_external_assets.json").is_file():
        copy_exact(private / "public_external_assets.json", task / "public_external_assets.json")


def accept(task_source, config_path, out):
    checked = validate_task(task_source)
    config = configuration(config_path)
    require_formal_host()
    root = fresh(out)
    if root.resolve().is_relative_to(Path(task_source).resolve()):
        raise ValueError("Acceptance output must be outside the input task")
    root.mkdir(parents=True)
    record_version(root, config)
    state = {"status": "acceptance_started", "task_id": checked["task"]["task_id"], "synthetic": False}
    write_json(root / "state.json", state)
    try:
        task = root / "tasks" / state["task_id"]
        copy_exact(task_source, task)
        private = task / "private"
        for name in ["protocol.json", "reference_metrics.json", "experiment_image_identity.json"]:
            copy_exact(private / name, task / name)
        copy_exact(private / "evaluation_inputs", task / "reference/evaluation_inputs")
        copy_exact(private / "truth", task / "reference/private")
        copy_external(private, root, task)
        pipeline = EvaluationPipeline(root, config)
        # Reject environment drift before spending the first model call.
        image = inspect_image(config["experiment_image"])
        if image != read_json(task / "experiment_image_identity.json").get("image_id"):
            raise ValueError("Experiment image differs from the reference image identity; recalibrate/version explicitly")
        protocol = checked["protocol"]
        references = read_json(task / "reference_metrics.json")
        context = {"task": checked["task"], "protocol": protocol, "reference_metrics": references,
            "review_scope": "Stage-9 intake. Inspect public/ against private/ and audit/. Verify provenance, prior calibration, evaluator negative cases, grouping, sufficiency and no leakage. Missing evidence must block. Input declarations are not approvals."}
        audit = pipeline.agent_step(task, "audit", context, task)["payload"]
        review_pass("audit", audit, task)
        selected, trained = pipeline.run_public_pilot(task, task / "public", protocol)
        metrics = pipeline.evaluate_submission(task, selected, task / "public", protocol,
            private / "evaluator", task / "reference", "pilot", trained=trained)
        context.update(pilot_metrics=metrics, scored_submission=selected.name)
        validity = pipeline.agent_step(task, "pilot_review", context, task)["payload"]
        review_pass("pilot_review", validity, task)
        write_json(task / "pilot_validity_receipt.json", {"accepted": True,
            "binding_sha256": sha(task / "pilot_evaluation_binding.json"),
            "review_sha256": sha(task / "stages/pilot_review.json")})
        evidence = pipeline.agent_step(task, "evidence_score", context, task)["payload"]
        result = score(protocol, references["baseline"], references["reference"], metrics, evidence,
                       lambda paths: gate_evidence(task, paths))
        result["scope"] = "Existing-package acceptance pilot only; never a formal participant score"
        write_json(task / "pilot_score.json", result)
        if pipeline.agent.synthetic or pipeline.runner.synthetic:
            raise ValueError("Synthetic agents/runners cannot freeze a formal release")
        release = root / "releases" / state["task_id"]
        copy_exact(task / "public", release / "public")
        copy_exact(private, release / "private")
        copy_exact(task / "audit", release / "audit/source_provenance")
        for name in ["task.json", "protocol.json", "pilot_score.json", "pilot_validity_receipt.json", "pilot_selection.json"]:
            copy_exact(task / name, release / "audit" / name)
        for name in ["stages", "jobs", "job_inputs"]:
            copy_exact(task / name, release / "audit" / name)
        for path in sorted(task.iterdir()):
            if (path.name.startswith(("pilot_preregistration_", "pilot_submission_", "pilot_predictions_"))
                    or path.name in {"pilot_evaluation_binding.json", "pilot_independent_metrics.json"}):
                copy_exact(path, release / "audit/acceptance" / path.name)
        export_agent_audit(root, release, copy_exact)
        copy_exact(root / "pipeline_version.json", release / "audit/pipeline_version.json")
        write_json(task / "public_manifest.json", manifest(task / "public"))
        write_json(release / "release_manifest.json", {"task_id": state["task_id"], "status": "frozen",
            "version": sha(task / "public_manifest.json"), "task_type": "generic_research", "synthetic": False,
            "created_unix": time.time(), "files": manifest(release),
            "group": read_json(task / "audit/grouping.json"),
            "deployment": "public only to participants; private and audit remain evaluator-owned"})
        EvaluationPipeline.verify_release(release)
        state.update(status="frozen", release=str(release), formal_model_score=None)
    except Exception as error:
        state.update(status=getattr(error, "status", "acceptance_failed"), reason=str(error))
        write_json(root / "state.json", state)
        raise
    write_json(root / "state.json", state)
    return state


def inspect_image(image):
    result = subprocess.run(["docker", "image", "inspect", image, "--format", "{{.Id}}"],
                            capture_output=True, text=True, timeout=30)
    if result.returncode or not result.stdout.strip().startswith("sha256:"):
        raise RuntimeError("Required local Docker image unavailable: " + image)
    return result.stdout.strip()


def public_external(public, root, task, pipeline, config):
    for path in sorted(public.rglob("EXTERNAL_ASSET.json")):
        descriptor = read_json(path)
        source = config.get("external_asset_locations", {}).get(descriptor["content_manifest_sha256"])
        if not source:
            raise ValueError("Set external_asset_locations for public manifest " + descriptor["content_manifest_sha256"])
        registered = register_external_asset(root, {"asset_id": descriptor["asset_id"], "kind": "data",
            "paper_id": "public_prior", "visibility": "public"}, Path(source))
        if registered != descriptor:
            raise ValueError("Resolved external data differs from public descriptor")
    pipeline.external_assets.authorize_public(task, list(pipeline.external_assets.records()))


def solve(public_source, config_path, out):
    identity = validate_public(public_source)
    config = configuration(config_path)
    require_formal_host()
    root = fresh(out)
    if root.resolve().is_relative_to(Path(public_source).resolve()):
        raise ValueError("Solve output must be outside the public input package")
    root.mkdir(parents=True)
    record_version(root, config)
    state = {"status": "solving", "task_id": identity["task_id"], "formal_model_score": None}
    write_json(root / "state.json", state)
    try:
        task = root / "tasks" / identity["task_id"]
        copy_exact(Path(public_source) / "public", task / "public")
        copy_exact(task / "public/protocol.json", task / "protocol.json")
        protocol = read_json(task / "protocol.json")
        pipeline = EvaluationPipeline(root, config)
        public_external(task / "public", root, task, pipeline, config)
        selected, trained = pipeline.run_public_pilot(task, task / "public", protocol)
        copy_exact(selected, root / "submission")
        # Public-only research evidence accompanies the code for independent method review.
        for path in sorted(task.glob("pilot_preregistration_*.json")):
            copy_exact(path, root / "submission/evidence" / path.name)
        copy_exact(task / "pilot_selection.json", root / "submission/evidence/pilot_selection.json")
        for job in sorted((task / "jobs").iterdir()):
            for p in job.rglob("*"):
                if p.is_file() and p.suffix.lower() in {".json", ".jsonl", ".md", ".txt", ".log", ".csv"}:
                    copy_exact(p, root / "submission/evidence/jobs" / job.name / p.relative_to(job))
        bind_submission(root / "submission", public_source)
        state.update(status="submission_ready_pending_independent_evaluation", submission=str(root / "submission"),
                     trained_artifacts=str(trained), hidden_test_access=False)
    except Exception as error:
        state.update(status=getattr(error, "status", "solve_failed"), reason=str(error))
        write_json(root / "state.json", state)
        raise
    write_json(root / "state.json", state)
    return state


def evaluate(release, submission, config_path, out):
    config = configuration(config_path)
    record = EvaluationPipeline.verify_release(release)
    if record.get("task_type", "generic_research") != "generic_research" or (Path(release) / "evaluation_entrypoint.json").exists():
        raise ValueError("Atlas wrapper supports generic research tasks only; follow the release's dedicated entrypoint for family/owned tasks")
    if any(Path(out).resolve().is_relative_to(Path(p).resolve()) for p in [release, submission]):
        raise ValueError("Evaluation output must be outside release and submission")
    identity = validate_submission(submission)
    if identity["synthetic"] or identity["task_id"] != record["task_id"] or identity["task_version"] != record["version"]:
        raise ValueError("Submission is synthetic or bound to a different task/version")
    expected_manifest = json.dumps(manifest(Path(release) / "public"), ensure_ascii=False, indent=2, allow_nan=False)
    import hashlib
    if hashlib.sha256(expected_manifest.encode()).hexdigest() != identity["public_manifest_sha256"]:
        raise ValueError("Submission public material binding differs from release")
    image = inspect_image(config["experiment_image"])
    if image != read_json(Path(release) / "private/experiment_image_identity.json").get("image_id"):
        raise ValueError("Evaluation Docker image differs from reference runtime")
    require_formal_host()
    fresh(out)
    try:
        result = evaluate_release(release, submission, out, config)
        record_version(Path(out), config)
        write_json(Path(out) / "state.json", {"status": "evaluated", "task_id": record["task_id"], "score": result["total"]})
        return result
    except Exception as error:
        if Path(out).exists():
            record_version(Path(out), config)
            write_json(Path(out) / "state.json", {"status": getattr(error, "status", "evaluation_failed"),
                "reason": str(error), "formal_model_score": None})
        raise
