import json
from pathlib import Path
import subprocess
import sys

import pytest

from shift_solver.baseline import greedy_schedule
from shift_solver.recovery import recover_schedule
from shift_solver.recovery_models import RecoveryRequest
from shift_solver.recovery_validation import calculate_changes, validate_recovery
from shift_solver.solver import solve_schedule
from shift_solver.validation import validate_result, validate_schedule

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "recovery"
EXPECTED = {
    "replacement": (2, 1, 1, 0),
    "reassignment_chain": (3, 0, 1, 2),
    "unavoidable_shortage": (1, 1, 1, 0),
    "multiple_absences": (2, 0, 2, 0),
    "partial_absence": (2, 1, 1, 0),
    "availability_reduction": (2, 1, 1, 0),
    "unaffected_assignments": (1, 1, 0, 0),
}


@pytest.mark.parametrize("name,expected", EXPECTED.items())
def test_recovery_examples_and_fair_comparisons(name, expected):
    request = RecoveryRequest.model_validate_json((EXAMPLES / f"{name}.json").read_text())
    before = request.model_copy(deep=True)
    result = recover_schedule(request)
    assert validate_recovery(request, result, input_snapshot=before).valid
    assert result.coverage_proven_optimal and result.retention_proven_optimal
    assert (result.coverage.filled_positions, len(result.changes.retained),
            len(result.changes.directly_lost), len(result.changes.displaced)) == expected
    fresh = solve_schedule(result.disrupted_problem)
    assert fresh.status == "optimal"
    assert validate_result(result.disrupted_problem, fresh).valid
    assert fresh.coverage == result.coverage
    fresh_changes = calculate_changes(request.original_schedule.assignments, fresh.assignments,
                                      result.disrupted_problem)
    assert len(fresh_changes.retained) <= len(result.changes.retained)
    greedy = greedy_schedule(result.disrupted_problem)
    assert validate_schedule(result.disrupted_problem, greedy).valid
    assert len(greedy) <= result.coverage.filled_positions


@pytest.mark.parametrize("name", EXPECTED)
def test_cli_executes_every_recovery_example(name):
    completed = subprocess.run([sys.executable, "-m", "shift_solver", "recover", "--request",
                               str(EXAMPLES / f"{name}.json")], capture_output=True, text=True, check=True)
    output = json.loads(completed.stdout)
    assert output["validation"] == {"valid": True, "errors": []}
    assert output["result"]["status"] == "optimal"
    assert output["result"]["coverage_stage"]["status"] == "optimal"
    assert output["result"]["retention_stage"]["status"] == "optimal"
    assert completed.stderr == ""


@pytest.mark.parametrize("original_mode", ["generate", "assignments", "initial_cli", "recovery_cli"])
def test_cli_separate_inputs_and_saved_output(tmp_path, original_mode):
    request = json.loads((EXAMPLES / "replacement.json").read_text())
    problem, disruption, schedule, output = [tmp_path / name for name in (
        "problem.json", "disruption.json", "schedule.json", "output.json")]
    problem.write_text(json.dumps(request["original_problem"]))
    disruption.write_text(json.dumps(request["disruption"]))
    args = [sys.executable, "-m", "shift_solver", "recover", "--problem", str(problem),
            "--disruption", str(disruption), "--output", str(output)]
    if original_mode == "initial_cli":
        subprocess.run([sys.executable, "-m", "shift_solver", str(problem), "--output", str(schedule)], check=True)
    elif original_mode == "recovery_cli":
        subprocess.run([sys.executable, "-m", "shift_solver", "recover", "--request",
                        str(EXAMPLES / "replacement.json"), "--output", str(schedule)], check=True)
    elif original_mode == "assignments":
        schedule.write_text(json.dumps(request["original_schedule"]))
    if original_mode != "generate":
        args.extend(["--schedule", str(schedule)])
    completed = subprocess.run(args, capture_output=True, text=True, check=True)
    assert completed.stdout == ""
    saved = json.loads(output.read_text())
    assert saved["validation"]["valid"]
    assert saved["result"]["coverage"]["filled_positions"] == 2


def test_cli_zero_budget_with_original_schedule():
    completed = subprocess.run([sys.executable, "-m", "shift_solver", "recover", "--request",
                               str(EXAMPLES / "partial_absence.json"), "--time-limit", "0"],
                              capture_output=True, text=True, check=True)
    result = json.loads(completed.stdout)["result"]
    assert result["status"] == "feasible"
    assert result["coverage_stage"]["status"] is None
    assert result["coverage_proven_optimal"] is False
    assert result["changes"]["retained"] == [{"worker_id": "worker-a", "shift_id": "late"}]


@pytest.mark.parametrize("args", [
    [], ["--request", "missing.json"], ["--problem", "missing.json"],
    ["--request", str(EXAMPLES / "replacement.json"), "--disruption", "missing.json"],
    ["--request", str(EXAMPLES / "replacement.json"), "--time-limit", "nan"],
    ["--request", str(EXAMPLES / "replacement.json"), "--time-limit", "-1"],
])
def test_cli_invalid_recovery_inputs(args):
    completed = subprocess.run([sys.executable, "-m", "shift_solver", "recover", *args],
                               capture_output=True, text=True)
    assert completed.returncode == 2
    assert "error:" in completed.stderr
    assert "Traceback" not in completed.stderr


def test_cli_rejects_invalid_original_schedule(tmp_path):
    request = json.loads((EXAMPLES / "replacement.json").read_text())
    request["original_schedule"]["assignments"][0]["worker_id"] = "missing"
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(request))
    completed = subprocess.run([sys.executable, "-m", "shift_solver", "recover", "--request", str(path)],
                               capture_output=True, text=True)
    assert completed.returncode == 2
    assert "invalid original schedule" in completed.stderr


def test_comparison_runner_records_all_scenarios(tmp_path):
    output = tmp_path / "results.json"
    subprocess.run([sys.executable, str(ROOT / "examples" / "compare_recovery.py"),
                    "--output", str(output)], check=True)
    records = json.loads(output.read_text())["scenarios"]
    assert {record["scenario"] for record in records} == set(EXPECTED)
    assert all(record["recovery_validation"]["valid"] for record in records)
    assert all(record["fresh"]["validation"]["valid"] for record in records)
    assert all(record["greedy"]["validation"]["valid"] for record in records)


@pytest.mark.parametrize("recovery_mode", [True, False])
def test_cli_cannot_overwrite_input_files(tmp_path, recovery_mode):
    path = tmp_path / "input.json"
    if recovery_mode:
        contents = (EXAMPLES / "replacement.json").read_text()
        args = ["recover", "--request", str(path)]
    else:
        contents = (ROOT / "examples" / "full_coverage.json").read_text()
        args = [str(path)]
    path.write_text(contents)
    completed = subprocess.run([sys.executable, "-m", "shift_solver", *args, "--output", str(path)],
                               capture_output=True, text=True)
    assert completed.returncode == 2
    assert "must not overwrite" in completed.stderr
    assert path.read_text() == contents


def test_cli_cannot_overwrite_input_through_hard_link(tmp_path):
    path, alias = tmp_path / "problem.json", tmp_path / "alias.json"
    contents = (ROOT / "examples" / "full_coverage.json").read_text()
    path.write_text(contents)
    alias.hardlink_to(path)
    completed = subprocess.run([sys.executable, "-m", "shift_solver", str(path), "--output", str(alias)],
                               capture_output=True, text=True)
    assert completed.returncode == 2
    assert path.read_text() == contents
