"""Bounded, checkpointed benchmark runner. Each algorithm runs in its own process."""

import argparse
import csv
from datetime import datetime, timezone
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import platform
from random import Random
import subprocess
import sys
from time import perf_counter

from shift_solver.benchmarks.analysis import summarise
from shift_solver.benchmarks.generate import GeneratorConfig, MODES, SIZES, generate_disruption, generate_problem, workload
from shift_solver.models import Assignment
from shift_solver.recovery_models import Disruption, OriginalSchedule, RecoveryConfig, RecoveryRequest

ROOT = Path(__file__).resolve().parents[3]
ALGORITHMS = ("greedy", "fresh", "recovery")
BULKY = {"assignments", "shortages", "changes", "solver_result", "stages"}


def canonical(value):
    """Normalise domain skill sets, preserving the generator's ordered skill palette."""
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {k: sorted(v) if k == "required_skills" or (k == "skills" and "max_working_minutes" in value)
                else canonical(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [canonical(v) for v in value]
    return value


def write_json(path: Path, value, *, compressed=False):
    temporary = path.with_suffix(path.suffix + ".tmp")
    text = json.dumps(canonical(value), sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    # mtime=0 also makes archived input bytes reproducible.
    temporary.write_bytes(gzip.compress(text.encode(), mtime=0) if compressed else text.encode())
    temporary.replace(path)


def environment() -> dict:
    memory = {line.split(":")[0]: int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()
              if line.startswith(("MemTotal:", "MemAvailable:"))}
    cpu = next((line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name")), "unknown")
    git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True)
    return {"cpu_model": cpu, "logical_cpus": os.cpu_count(), "memory_kib": memory,
            "os": platform.freedesktop_os_release().get("PRETTY_NAME", platform.system()),
            "python": platform.python_version(), "ortools": version("ortools"), "pydantic": version("pydantic"),
            "solver_threads": 1, "solver_random_seed": 0, "coverage_time_fraction": 0.5,
            "git_commit": git.stdout.strip() if git.returncode == 0 else None,
            "git_dirty": bool(dirty.stdout), "timing_clock": "time.perf_counter (monotonic)",
            "library_threads_env": {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}}


def isolated(input_path: Path, output_path: Path, algorithm: str, budget: float,
             wall_seconds: float, memory_mib: int) -> dict:
    started = perf_counter()
    command = [sys.executable, "-m", "shift_solver.benchmarks.worker", str(input_path), str(output_path),
               algorithm, str(budget), str(memory_mib)]
    env = {**os.environ, "PYTHONHASHSEED": "0", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env) as child:
        try:
            stdout, stderr = child.communicate(timeout=wall_seconds)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            return {"outcome": "wall_timeout", "status": None, "validation_valid": None,
                    "process_seconds": perf_counter() - started, "wall_limit_seconds": wall_seconds}
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate()
        if child.returncode != 0:
            return {"outcome": "worker_error", "status": None, "validation_valid": None,
                    "process_seconds": perf_counter() - started, "exit_code": child.returncode,
                    "error": stderr.decode(errors="replace")[-2000:].replace(str(ROOT), "<repo>")}
        result = json.loads(output_path.read_text())
        result["process_seconds"] = perf_counter() - started
        return result


def checkpoint(output: Path, manifest: dict, rows: list[dict]):
    write_json(output / "results.json", {"manifest": manifest, "runs": rows})
    write_json(output / "summary.json", summarise(rows, manifest["planned_cases"]))
    fields = sorted({key for row in rows for key in row if key not in BULKY})
    temporary = output / "runs.csv.tmp"
    with temporary.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v) if isinstance(v, (list, dict)) else v for k, v in row.items() if k in fields})
    temporary.replace(output / "runs.csv")


def run(args) -> dict:
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("output directory must be empty; existing experiments are never overwritten")
    (output / "inputs").mkdir()
    (output / "raw").mkdir()
    started = perf_counter()
    rows, cases = [], []
    custom = (GeneratorConfig.model_validate_json(args.generator_config.read_text())
              if getattr(args, "generator_config", None) else None)
    datasets = ([("custom", seed, "custom") for seed in args.seeds] if custom else
                [(size, seed, "easy" if seed % 2 == 0 else "constrained") for size in args.sizes for seed in args.seeds])
    planned = (len(datasets) * len(args.modes) + len(args.requests)) * args.repeats
    manifest = {"schema_version": 1, "synthetic": True, "state": "running", "environment": environment(),
                "started_at_utc": datetime.now(timezone.utc).isoformat(), "planned_cases": planned,
                "configuration": {**vars(args), "output": str(args.output), "requests": [str(p) for p in args.requests]},
                "cases": cases, "originals": [],
                "method": "identical recorded inputs; unchanged greedy; shared CP-SAT builder/search; construction deducted from fresh search budget; recovery unchanged"}

    def remaining():
        return args.overall_seconds - (perf_counter() - started)

    def execute(request, info, algorithm):
        budget = (getattr(args, "initial_seconds", args.solve_seconds) if algorithm.startswith("initial") else args.solve_seconds)
        request = request.model_copy(update={"config": RecoveryConfig(time_limit_seconds=float(budget))})
        input_path = output / "inputs" / (info["case_id"] + ".json.gz")
        write_json(input_path, request, compressed=True)
        interrupted = False
        if remaining() <= 0:
            result = {"outcome": "not_started", "status": None, "validation_valid": None, "reason": "overall execution limit"}
        else:
            temporary = output / "worker-result.json"
            try:
                result = isolated(input_path, temporary, algorithm, budget,
                                  min(args.wall_seconds, remaining()), args.memory_mib)
            except KeyboardInterrupt:
                result = {"outcome": "interrupted", "status": None, "validation_valid": None}
                interrupted = True
            temporary.unlink(missing_ok=True)
        row = {**info, "algorithm": algorithm, "budget_seconds": budget,
               "worker_count": len(request.original_problem.workers), "shift_count": len(request.original_problem.shifts),
               "required_positions": sum(s.required_workers for s in request.original_problem.shifts),
               "original_filled": len(request.original_schedule.assignments), **result,
               "input_sha256": sha256(input_path.read_bytes()).hexdigest(),
               "input_file": str(input_path.relative_to(output))}
        archive = output / "raw" / f'{info["case_id"]}-r{info["repeat"]}-{algorithm}.json.gz'
        write_json(archive, row, compressed=True)
        row = {k: v for k, v in row.items() if k not in BULKY}
        row["raw_file"] = str(archive.relative_to(output))
        rows.append(row)
        manifest["elapsed_seconds"] = perf_counter() - started
        checkpoint(output, manifest, rows)
        print(f'{info["case_id"]} r{info["repeat"]} {algorithm}: {row["outcome"]} {row.get("status")} filled={row.get("filled")}', flush=True)
        if interrupted:
            raise KeyboardInterrupt
        return result

    try:
        checkpoint(output, manifest, rows)
        prepared_cases = []
        for size, seed, regime in datasets:
            config = custom or workload(size, regime)
            problem = generate_problem(config, seed)
            dataset_id = f"{size}-s{seed}"
            request = RecoveryRequest(original_problem=problem, original_schedule=OriginalSchedule(assignments=()), disruption=Disruption())
            info = {"case_id": dataset_id + "-original", "size": size, "seed": seed, "regime": regime, "mode": "initial", "repeat": 0}
            initial_algorithm = "initial-greedy" if getattr(args, "original_source", "fresh") == "greedy" else "initial"
            initial = execute(request, info, initial_algorithm)
            manifest["originals"].append({**info, **{k: initial.get(k) for k in ("outcome", "status", "filled", "algorithm_seconds")}})
            if initial.get("validation_valid") is not True:
                for mode in args.modes:
                    prepared_cases.append((None, {"case_id": f"{dataset_id}-{mode}", "size": size, "seed": seed,
                                                  "regime": regime, "mode": mode, "reason": "no validated initial schedule"}))
                continue
            original = tuple(Assignment.model_validate(a) for a in initial["assignments"])
            for mode in args.modes:
                disruption_seed = seed * 1009 + MODES.index(mode) * 101 + 73
                disruption = generate_disruption(problem, original, seed=disruption_seed, mode=mode, fraction=args.disruption_fraction)
                request = RecoveryRequest(original_problem=problem, original_schedule=OriginalSchedule(assignments=original), disruption=disruption)
                info = {"case_id": f"{dataset_id}-{mode}", "size": size, "seed": seed, "regime": regime,
                        "mode": mode, "disruption_seed": disruption_seed, "generator": config.model_dump(mode="json")}
                prepared_cases.append((request, info))
        for index, path in enumerate(args.requests):
            contents = gzip.decompress(path.read_bytes()).decode() if path.suffix == ".gz" else path.read_text()
            request = RecoveryRequest.model_validate_json(contents)
            prepared_cases.append((request, {"case_id": f"recorded-{index}-{path.stem.replace('.json', '')}", "size": "fixture",
                "seed": None, "regime": "recorded", "mode": path.stem, "provenance": str(path)}))
        for request, info in prepared_cases:
            cases.append(info)
            for repeat in range(args.repeats):
                order = list(ALGORITHMS)
                Random(f'{info["case_id"]}:{repeat}').shuffle(order)
                for algorithm in order:
                    if request is None:
                        rows.append({**info, "repeat": repeat, "algorithm": algorithm, "outcome": "blocked_original",
                                     "status": None, "validation_valid": None})
                    else:
                        execute(request, {**info, "repeat": repeat}, algorithm)
        manifest["state"] = "finished" if all(r["outcome"] == "completed" for r in rows) else "finished_with_incomplete"
    except KeyboardInterrupt:
        manifest["state"] = "interrupted"
    except Exception as error:
        manifest["state"], manifest["error"] = "failed", f"{type(error).__name__}: {error}"
        raise
    finally:
        manifest["elapsed_seconds"] = perf_counter() - started
        manifest["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        checkpoint(output, manifest, rows)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("smoke", "standard", "stress"), default="smoke")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sizes", nargs="*", choices=SIZES)
    parser.add_argument("--seeds", nargs="+", type=int)
    parser.add_argument("--generator-config", type=Path, help="GeneratorConfig JSON for custom dimensions, skills, availability and limits")
    parser.add_argument("--modes", nargs="+", choices=MODES)
    parser.add_argument("--requests", nargs="*", type=Path, default=[], help="recorded or constructed RecoveryRequest JSON[.gz]")
    parser.add_argument("--solve-seconds", type=float, default=5.0)
    parser.add_argument("--initial-seconds", type=float, default=20.0, help="separate original-generation budget")
    parser.add_argument("--original-source", choices=("fresh", "greedy"), default="fresh", help="explicit original generator; never silently falls back")
    parser.add_argument("--wall-seconds", type=float, default=30.0)
    parser.add_argument("--overall-seconds", type=float, default=900.0)
    parser.add_argument("--memory-mib", type=int, default=2048)
    parser.add_argument("--disruption-fraction", type=float, default=0.2)
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    if args.generator_config is not None and args.sizes is not None:
        parser.error("use either --sizes or --generator-config")
    args.sizes = args.sizes if args.sizes is not None else ({"smoke": ["small"], "standard": ["small", "medium", "large"], "stress": ["stress"]}[args.profile])
    args.seeds = args.seeds if args.seeds is not None else ([0] if args.profile == "smoke" else list(range(5)))
    args.modes = args.modes or (["single", "unaffected"] if args.profile == "smoke" else list(MODES))
    if (not all(math.isfinite(v) for v in (args.solve_seconds, args.initial_seconds, args.wall_seconds, args.overall_seconds, args.disruption_fraction))
            or args.solve_seconds < 0 or args.initial_seconds < 0 or args.wall_seconds <= 0 or args.overall_seconds <= 0
            or not 0 < args.disruption_fraction <= 1 or not 256 <= args.memory_mib <= 8192 or not 1 <= args.repeats <= 20
            or len(args.seeds) > 100 or len(set(args.seeds)) != len(args.seeds)
            or len(set(args.modes)) != len(args.modes) or len(set(args.sizes)) != len(args.sizes)):
        parser.error("invalid limits, duplicate workload arguments or disruption fraction")
    try:
        manifest = run(args)
    except (ValueError, OSError) as error:
        parser.exit(2, f"error: {error}\n")
    return 0 if manifest["state"] == "finished" else 1
