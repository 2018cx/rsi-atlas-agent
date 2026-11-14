"""Small, explicit entrypoints for stage-9 intake through independent scoring."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from rsi_atlas.core.agent import PROMPTS
from rsi_atlas.core.storage import write_json
from . import __version__
from .contracts import SCHEMAS
from . import packages, workflow


def doctor(config_path=None):
    checks = {"python_supported": sys.version_info >= (3, 11),
              "python": sys.version.split()[0], "version": __version__,
              "prompts_complete": all((PROMPTS / (x + ".md")).is_file() for x in
                  ["common", "audit", "pilot", "pilot_assess", "pilot_review", "evidence_score"]),
              "formal_host_supported": sys.platform == "linux" and hasattr(os, "posix_fallocate"),
              "docker_cli": bool(shutil.which("docker")), "docker_daemon": False,
              "api_call_performed": False, "gpu_test_performed": False}
    if checks["docker_cli"]:
        try:
            r = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"],
                               capture_output=True, text=True, timeout=20)
            checks["docker_daemon"] = r.returncode == 0
            if r.returncode == 0:
                checks["docker_server_version"] = r.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    if config_path:
        config = workflow.configuration(config_path)
        checks["provider_key_present"] = bool(os.environ.get(config["api_key_env"]))
        checks["host_codex_present"] = bool(shutil.which(config["codex_command"][0]))
        checks["images"] = {}
        for field in ["experiment_image", "pilot_codex_image"]:
            try:
                checks["images"][field] = workflow.inspect_image(config[field])
            except (OSError, RuntimeError, subprocess.TimeoutExpired):
                checks["images"][field] = None
    checks["ready_for_demo_local"] = checks["python_supported"] and checks["prompts_complete"]
    checks["formal_prerequisites_present"] = bool(config_path and checks["ready_for_demo_local"]
        and checks["formal_host_supported"] and checks["docker_daemon"] and checks.get("provider_key_present")
        and checks.get("host_codex_present") and all(checks.get("images", {}).values()))
    checks["note"] = "Presence checks only; provider compatibility, real task validity and GPU are not tested."
    return checks


def parser():
    p = argparse.ArgumentParser(prog="rsi-atlas", description="题包验收 → 公开解题 → 独立执行与评分；详见 README.md")
    p.add_argument("--version", action="version", version=__version__)
    subs = p.add_subparsers(dest="command", required=True)
    d = subs.add_parser("doctor", help="环境检查，不调用模型 API")
    d.add_argument("--config")
    s = subs.add_parser("schema", help="输出机器可读 JSON Schema")
    s.add_argument("name", choices=sorted(SCHEMAS)); s.add_argument("--out")
    for name in ["validate-task", "validate-public", "validate-submission"]:
        c = subs.add_parser(name); c.add_argument("--path", required=True)
        if name != "validate-submission": c.add_argument("--allow-synthetic", action="store_true")
    c = subs.add_parser("accept", help="从第 9 步材料执行审查、试答、评审与冻结")
    c.add_argument("--task", required=True); c.add_argument("--config", required=True); c.add_argument("--out", required=True)
    for name in ["export-public", "package", "verify-release"]:
        c = subs.add_parser(name); c.add_argument("--release", required=True)
        if name != "verify-release": c.add_argument("--out", required=True)
    c = subs.add_parser("solve", help="只用公开题包生成独立提交，不返回隐藏成绩")
    c.add_argument("--public", required=True); c.add_argument("--config", required=True); c.add_argument("--out", required=True)
    c = subs.add_parser("bind-submission", help="将外部研究代理/人工提交绑定题目身份")
    c.add_argument("--submission", required=True); c.add_argument("--public", required=True)
    c = subs.add_parser("pack-submission")
    c.add_argument("--submission", required=True); c.add_argument("--out", required=True)
    c = subs.add_parser("evaluate", help="独立重跑并评分；不自动编写答卷")
    for option in ["release", "submission", "config", "out"]: c.add_argument("--" + option, required=True)
    c = subs.add_parser("demo", help="运行随包合成示例，永不产生正式分数")
    c.add_argument("--out", required=True); c.add_argument("--runner", choices=["local", "docker"], default="local")
    c.add_argument("--image", default="rsi-atlas-experiment:cpu")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        c = args.command
        if c == "doctor": result = doctor(args.config)
        elif c == "schema":
            result = SCHEMAS[args.name]
            if args.out: write_json(packages.fresh(args.out), result)
        elif c == "validate-task": result = packages.validate_task(args.path, args.allow_synthetic)
        elif c == "validate-public": result = packages.validate_public(args.path, args.allow_synthetic)
        elif c == "validate-submission": result = packages.validate_submission(args.path)
        elif c == "accept": result = workflow.accept(args.task, args.config, args.out)
        elif c == "export-public": result = packages.export_public(args.release, args.out)
        elif c == "package": result = packages.package_release(args.release, args.out)
        elif c == "verify-release": result = packages.EvaluationPipeline.verify_release(args.release)
        elif c == "solve": result = workflow.solve(args.public, args.config, args.out)
        elif c == "bind-submission": result = packages.bind_submission(args.submission, args.public)
        elif c == "pack-submission":
            packages.validate_submission(args.submission)
            result = packages.zip_directory(args.submission, args.out)
        elif c == "evaluate": result = workflow.evaluate(args.release, args.submission, args.config, args.out)
        elif c == "demo":
            from .demo import run_demo
            result = run_demo(args.out, args.runner, args.image)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except Exception as error:
        print(json.dumps({"status": "error", "error_type": type(error).__name__, "reason": str(error),
                          "formal_model_score": None}, ensure_ascii=False), file=sys.stderr)
        return 1
