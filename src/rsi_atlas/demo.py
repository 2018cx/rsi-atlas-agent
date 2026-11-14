"""Execute only bundled synthetic programs. This is not a host submission runner."""
import os
from pathlib import Path
import subprocess
import sys
import time

from rsi_atlas.core.execution import DockerRunner
from rsi_atlas.core.pipeline import gate_evidence, public_protocol
from rsi_atlas.core.scoring import score, values
from rsi_atlas.core.storage import copy_exact, manifest, read_json, sha, write_json
from .packages import fresh, validate_task, validate_public, validate_submission, zip_directory

RESOURCES = Path(__file__).parent / "resources" / "demo"


def run_demo(out, runner="local", image="rsi-atlas-experiment:cpu"):
    if runner not in {"local", "docker"}: raise ValueError("Unknown demo runner")
    root = fresh(out)
    if root.resolve().is_relative_to(RESOURCES.resolve()): raise ValueError("Output is inside bundled resources")
    root.mkdir(parents=True)
    copy_exact(RESOURCES / "task", root / "task")
    copy_exact(RESOURCES / "submission", root / "submission")
    validate_task(root / "task", allow_synthetic=True)
    public = root / "task/public"
    private = root / "task/private"
    protocol = read_json(private / "protocol.json")
    copy_exact(public, root / "public_bundle/public")
    write_json(root / "public_bundle/public_manifest.json", manifest(public))
    identity = {"schema": "rsi_atlas_public_v1", "task_id": "toy-threshold", "task_version": "demo-v1",
                "public_manifest_sha256": sha(root / "public_bundle/public_manifest.json"), "synthetic": True}
    write_json(root / "public_bundle/task_identity.json", identity)
    validate_public(root / "public_bundle", allow_synthetic=True)
    write_json(root / "submission/submission_identity.json", {**identity, "schema": "rsi_atlas_submission_v1"})
    validate_submission(root / "submission")

    def job(name, program, entry, mounts, budget):
        # The local exception is deliberately limited to exact bundled scripts.
        original = RESOURCES / ("task/private/evaluator" if entry == "evaluate.py" else "submission") / entry
        if sha(Path(program) / entry) != sha(original): raise ValueError("Modified demo code may not execute locally")
        job_root = root / "evaluation/jobs" / name
        if runner == "docker":
            result = DockerRunner({"experiment_image": image, "gpu_device": "0"}).run(job_root, program, entry, mounts, budget)
            receipt = read_json(job_root / "receipt.json")
            receipt.update(synthetic=True, scope="Docker execution of synthetic demo only")
            write_json(job_root / "receipt.json", receipt)
            return result
        output = job_root / "out"
        output.mkdir(parents=True)
        env = {k: v for k, v in os.environ.items() if k in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR"}}
        env.update(PYTHONDONTWRITEBYTECODE="1", HOME=str(output), PC_OUT=str(output), PC_PROGRAM=str(program))
        for logical, source in mounts.items(): env["PC_" + logical.strip("/").replace(".", "_").upper()] = str(source)
        start = time.monotonic()
        with (job_root / "stdout.log").open("wb") as stdout, (job_root / "stderr.log").open("wb") as stderr:
            proc = subprocess.run([sys.executable, "-I", str(Path(program) / entry)], cwd=output, env=env,
                                  stdout=stdout, stderr=stderr, timeout=budget["seconds"])
        write_json(job_root / "receipt.json", {"status": "completed" if proc.returncode == 0 else "failed",
            "synthetic": True, "runner": "local_bundled_only", "elapsed_seconds": time.monotonic() - start,
            "exit_code": proc.returncode, "isolation": "Not container-isolated; only trusted bundled scripts allowed",
            "resource_limits": "wall timeout only; no memory/CPU/output isolation in local demonstration",
            "program_sha256": sha(Path(program) / entry)})
        if proc.returncode: raise RuntimeError("Demo program failed: " + str(job_root))
        write_json(job_root / "output_manifest.json", manifest(output))
        return output

    trained = job("train", root / "submission", "train.py", {"/public": public}, protocol["train_budget"])
    metrics = []
    for repeat in range(2):
        predicted = job("predict_" + str(repeat), root / "submission", "predict.py",
                        {"/public": public, "/trained": trained, "/inputs": private / "evaluation_inputs"}, protocol["predict_budget"])
        evaluated = job("evaluate_" + str(repeat), private / "evaluator", "evaluate.py",
                        {"/candidate": predicted, "/truth": private / "truth", "/protocol.json": private / "protocol.json"}, protocol["evaluation_budget"])
        metrics.append(read_json(evaluated / "metrics.json"))
    a, b = [values(m, protocol["seeds"]) for m in metrics]
    if any(abs(a[s] - b[s]) > protocol["replay_tolerance"] for s in a): raise ValueError("Demo replay diverged")
    # Also demonstrate evaluator rejection. Never promote these fixtures to scientific evidence.
    negative = {}
    for name, data in {"forged_score": {"score": 100}, "missing_seed": {"records": []}}.items():
        candidate = root / "evaluation/negative_inputs" / name
        write_json(candidate / "predictions.json", data)
        result = job("negative_" + name, private / "evaluator", "evaluate.py",
                     {"/candidate": candidate, "/truth": private / "truth", "/protocol.json": private / "protocol.json"}, protocol["evaluation_budget"])
        negative[name] = read_json(result / "metrics.json")
        if negative[name]["valid"]: raise ValueError("Demo evaluator accepted negative fixture")
    write_json(root / "evaluation/negative_cases.json", negative)
    write_json(root / "evaluation/submission_independent_metrics.json", metrics[0])
    evidence = {"checks": []}
    for dimension, criteria in protocol["evidence_rubric"].items():
        for criterion in criteria:
            index = len(evidence["checks"])
            evidence["checks"].append({"dimension": dimension, "criterion": criterion, "passed": index < 20,
                "evidence_paths": ["evaluation/jobs/train/receipt.json"] if index < 20 else [],
                "explanation": "SCRIPTED synthetic rubric demonstration; not an independent semantic judgment"})
    reference = read_json(private / "reference_metrics.json")
    result = score(protocol, reference["baseline"], reference["reference"], metrics[0], evidence,
                   lambda paths: gate_evidence(root, paths))
    result.update(synthetic=True, release_eligible=False, formal_model_score=None,
                  scope="Synthetic arithmetic example: real toy program execution, scripted evidence assessment")
    write_json(root / "evaluation/demo_score.json", result)
    write_json(root / "evaluation/demo_binding.json", {"submission": manifest(root / "submission"),
        "trained": manifest(trained), "public": manifest(public), "evaluator": manifest(private / "evaluator"),
        "metrics_sha256": sha(root / "evaluation/submission_independent_metrics.json"), "synthetic": True})
    packages = {"public_demo": zip_directory(root / "public_bundle", root / "packages/question-public-demo.zip"),
                "submission_demo": zip_directory(root / "submission", root / "packages/submission-demo.zip"),
                "evaluator_only_demo": zip_directory(root / "task", root / "packages/evaluation-private-demo.zip")}
    write_json(root / "packages/delivery_manifest.json", {"synthetic": True, "packages": packages,
        "warning": "Private archive contains toy truth. No archive is a frozen scientific release."})
    summary = {"status": "demo_completed", "synthetic": True, "runner": runner, "demo_score": result["total"],
               "formal_model_score": None, "release_eligible": False, "output": str(root),
               "scored_seeds": protocol["seeds"], "negative_cases_rejected": len(negative)}
    write_json(root / "state.json", summary)
    return summary
