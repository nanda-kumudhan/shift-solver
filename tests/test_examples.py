import json
from pathlib import Path
import subprocess
import sys

import pytest

from shift_solver.baseline import greedy_schedule
from shift_solver.models import SchedulingProblem
from shift_solver.solver import solve_schedule
from shift_solver.validation import validate_result, validate_schedule

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "full_coverage": (2, 2),
    "insufficient_qualified": (1, 2),
    "conflicting_availability": (0, 1),
    "overlapping_shifts": (1, 2),
    "multiple_workers": (2, 2),
}


@pytest.mark.parametrize("name,counts", EXPECTED.items())
def test_each_example_has_manually_established_optimum(name, counts):
    problem = SchedulingProblem.model_validate_json((ROOT / "examples" / f"{name}.json").read_text())
    result = solve_schedule(problem)
    assert result.status == "optimal"
    assert (result.coverage.filled_positions, result.coverage.required_positions) == counts
    assert result.coverage.uncovered_positions == counts[1] - counts[0]
    assert validate_result(problem, result).valid
    baseline = greedy_schedule(problem)
    assert validate_schedule(problem, baseline).valid
    assert len(baseline) <= result.coverage.filled_positions


@pytest.mark.parametrize("name", EXPECTED)
def test_cli_executes_every_example(name):
    completed = subprocess.run(
        [sys.executable, "-m", "shift_solver", str(ROOT / "examples" / f"{name}.json")],
        capture_output=True, text=True, check=True,
    )
    output = json.loads(completed.stdout)
    assert output["result"]["status"] == "optimal"
    assert output["validation"] == {"valid": True, "errors": []}
    assert completed.stderr == ""


@pytest.mark.parametrize("contents", ["not JSON", '{"workers": [], "shifts": [{}]}'])
def test_cli_rejects_invalid_input(tmp_path, contents):
    path = tmp_path / "invalid.json"
    path.write_text(contents)
    completed = subprocess.run([sys.executable, "-m", "shift_solver", str(path)],
                               capture_output=True, text=True)
    assert completed.returncode == 2
    assert "error:" in completed.stderr
    assert "Traceback" not in completed.stderr
    assert completed.stdout == ""


def test_cli_missing_file(tmp_path):
    completed = subprocess.run([sys.executable, "-m", "shift_solver", str(tmp_path / "missing.json")],
                               capture_output=True, text=True)
    assert completed.returncode == 2
    assert "error:" in completed.stderr


def test_cli_unknown_status_is_not_success():
    completed = subprocess.run([
        sys.executable, "-m", "shift_solver", str(ROOT / "examples" / "full_coverage.json"),
        "--time-limit", "0",
    ], capture_output=True, text=True)
    assert completed.returncode == 1
    output = json.loads(completed.stdout)
    assert output["result"]["status"] == "unknown"
    assert output["result"]["coverage"] is None
    assert output["validation"] is None


@pytest.mark.parametrize("limit", ["-1", "nan", "inf"])
def test_cli_invalid_time_limit(limit):
    completed = subprocess.run([
        sys.executable, "-m", "shift_solver", str(ROOT / "examples" / "full_coverage.json"),
        "--time-limit", limit,
    ], capture_output=True, text=True)
    assert completed.returncode == 2
    assert "finite non-negative" in completed.stderr
