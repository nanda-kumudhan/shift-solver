"""Run the fictional scenarios using recovery, unchanged fresh CP-SAT and greedy."""

import argparse
from datetime import datetime, timezone
from importlib.metadata import version
import json
import platform
from pathlib import Path
from time import perf_counter

from shift_solver.baseline import greedy_schedule
from shift_solver.recovery import recover_schedule
from shift_solver.recovery_models import RecoveryRequest
from shift_solver.recovery_validation import calculate_changes, validate_recovery
from shift_solver.solver import solve_schedule
from shift_solver.validation import validate_result, validate_schedule


def compare(path: Path) -> dict:
    request = RecoveryRequest.model_validate_json(path.read_text(encoding="utf-8"))
    snapshot = request.model_copy(deep=True)
    recovered = recover_schedule(request)
    recovery_report = validate_recovery(request, recovered, input_snapshot=snapshot)
    if not recovery_report.valid:
        raise ValueError(recovery_report.errors)
    disrupted = recovered.disrupted_problem
    # The ordinary SS-001 solver receives exactly the same disrupted problem.
    fresh = solve_schedule(disrupted, time_limit_seconds=request.config.time_limit_seconds)
    fresh_report = validate_result(disrupted, fresh) if fresh.assignments is not None else None
    if fresh_report is not None and not fresh_report.valid:
        raise ValueError(fresh_report.errors)
    started = perf_counter()
    greedy = greedy_schedule(disrupted)
    greedy_duration = perf_counter() - started
    greedy_report = validate_schedule(disrupted, greedy)
    if not greedy_report.valid or request != snapshot:
        raise ValueError("invalid greedy result or modified original input")
    original = request.original_schedule.assignments
    return {
        "scenario": path.stem,
        "original_schedule": request.original_schedule.model_dump(mode="json"),
        "disruption": request.disruption.model_dump(mode="json"),
        "recovery": recovered.model_dump(mode="json", exclude={"disrupted_problem"}),
        "recovery_validation": {"valid": True, "errors": []},
        "fresh": {
            **fresh.model_dump(mode="json"),
            "changes": calculate_changes(original, fresh.assignments, disrupted).model_dump(mode="json")
            if fresh.assignments is not None else None,
            "validation": {"valid": fresh_report.valid, "errors": fresh_report.errors} if fresh_report else None,
        },
        "greedy": {
            "assignments": [item.model_dump() for item in greedy],
            "coverage": greedy_report.coverage.model_dump(),
            "shortages": [item.model_dump() for item in greedy_report.shortages],
            "changes": calculate_changes(original, greedy, disrupted).model_dump(mode="json"),
            "duration_seconds": greedy_duration,
            "validation": {"valid": True, "errors": []},
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "machine": platform.machine(),
                        "dependencies": {name: version(name) for name in ("ortools", "pydantic")}},
        "method": "identical disrupted inputs; unchanged fresh CP-SAT; one solver worker; fresh limit equals recovery budget",
        "scenarios": [compare(path) for path in sorted((Path(__file__).parent / "recovery").glob("*.json"))],
    }
    text = json.dumps(output, indent=2) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
