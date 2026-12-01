import argparse
import json
from pathlib import Path

from pydantic import ValidationError

from shift_solver.models import SchedulingProblem
from shift_solver.solver import solve_schedule
from shift_solver.validation import validate_result


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate and validate a proposed workforce schedule")
    parser.add_argument("problem", type=Path, help="JSON scheduling problem")
    parser.add_argument("--time-limit", type=float, default=10.0, metavar="SECONDS")
    args = parser.parse_args()
    try:
        problem = SchedulingProblem.model_validate_json(args.problem.read_text(encoding="utf-8"))
        result = solve_schedule(problem, time_limit_seconds=args.time_limit)
    except (OSError, UnicodeError, ValidationError, ValueError) as error:
        parser.error(str(error))
    report = validate_result(problem, result) if result.assignments is not None else None
    print(json.dumps({
        "result": result.model_dump(mode="json"),
        "validation": {"valid": report.valid, "errors": report.errors} if report else None,
    }, indent=2))
    return 0 if report is not None and report.valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
