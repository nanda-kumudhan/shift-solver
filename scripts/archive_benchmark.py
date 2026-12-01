"""Audit and compact an experiment for documentation, preserving its original records."""

import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tarfile

from shift_solver.disruptions import apply_disruption
from shift_solver.models import Assignment, SchedulingResult
from shift_solver.recovery_models import RecoveryConfig, RecoveryRequest, RecoveryResult
from shift_solver.recovery_validation import calculate_changes, validate_recovery
from shift_solver.validation import validate_result, validate_schedule


def archive(source: Path, destination: Path):
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise ValueError("archive destination must be empty")
    data = json.loads((source / "results.json").read_text())
    with (source / "runs.csv").open() as stream:
        if len(list(csv.DictReader(stream))) != len(data["runs"]):
            raise ValueError("CSV/JSON run counts differ")
    counts = Counter()
    for row in data["runs"]:
        if not row.get("raw_file"):
            counts[row["outcome"]] += 1
            continue
        raw = json.load(gzip.open(source / row["raw_file"], "rt"))
        if not all(raw[k] == v for k, v in row.items() if k != "raw_file"):
            raise ValueError(f'raw/index mismatch: {row["raw_file"]}')
        path = source / row.get("input_file", f'inputs/{row["case_id"]}.json.gz')
        if "input_sha256" in row:
            if sha256(path.read_bytes()).hexdigest() != row["input_sha256"]:
                raise ValueError(f"input hash mismatch: {path}")
        else:
            counts["exploratory_without_input_hash"] += 1
        request = RecoveryRequest.model_validate(json.load(gzip.open(path, "rt")))
        request = request.model_copy(update={"config": RecoveryConfig(time_limit_seconds=float(row["budget_seconds"]))})
        if raw.get("assignments") is None:
            counts[raw["outcome"] + ":" + str(raw["status"])] += 1
            continue
        changed = apply_disruption(request.original_problem, request.disruption)
        assignments = tuple(Assignment.model_validate(a) for a in raw["assignments"])
        if row["algorithm"] == "recovery":
            result = RecoveryResult.model_validate({**raw["solver_result"], "disrupted_problem": changed})
            report = validate_recovery(request, result)
        elif row["algorithm"] in ("fresh", "initial"):
            target = request.original_problem if row["algorithm"] == "initial" else changed
            report = validate_result(target, SchedulingResult.model_validate(raw["solver_result"]))
        else:
            report = validate_schedule(changed, assignments)
        if report.valid:
            changes = calculate_changes(request.original_schedule.assignments, assignments, changed)
            if changes.model_dump(mode="json") != raw["changes"] or report.coverage.filled_positions != row["filled"]:
                raise ValueError(f'assignment metric mismatch: {row["raw_file"]}')
            counts["independently_valid"] += 1
        else:
            counts["invalid_schedule"] += 1
    for pattern in ("*.json", "*.csv", "*.md"):
        for path in source.glob(pattern):
            shutil.copy2(path, destination / path.name)
    if (source / "charts").exists():
        (destination / "charts").mkdir()
        for path in (source / "charts").glob("*.png"):
            shutil.copy2(path, destination / "charts" / path.name)
    # Normalise ownership; the archive contains no host username or absolute path.
    with tarfile.open(destination / "evidence.tar.gz", "w:gz") as tar:
        for folder in ("inputs", "raw"):
            for path in sorted((source / folder).glob("*.json.gz")):
                info = tar.gettarinfo(path, arcname=str(path.relative_to(source)))
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                with path.open("rb") as stream:
                    tar.addfile(info, stream)
    (destination / "audit.json").write_text(json.dumps(dict(counts), indent=2) + "\n")
    hashes = {str(p.relative_to(destination)): sha256(p.read_bytes()).hexdigest()
              for p in sorted(destination.rglob("*")) if p.is_file()}
    (destination / "sha256.json").write_text(json.dumps(hashes, indent=2) + "\n")
    print(source.name, dict(counts))
    return counts["invalid_schedule"] == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    arguments = parser.parse_args()
    raise SystemExit(0 if archive(arguments.source, arguments.destination) else 1)
