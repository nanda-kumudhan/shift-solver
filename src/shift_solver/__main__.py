import argparse
import json
from pathlib import Path
import sys

from pydantic import ValidationError

from shift_solver.models import SchedulingProblem
from shift_solver.recovery import recover_schedule
from shift_solver.recovery_models import Disruption, OriginalSchedule, RecoveryConfig, RecoveryRequest
from shift_solver.recovery_validation import validate_recovery
from shift_solver.solver import solve_schedule
from shift_solver.validation import validate_result


def _write_output(output: dict, path: Path | None) -> None:
    text = json.dumps(output, indent=2) + "\n"
    if path is None:
        print(text, end="")
    else:
        path.write_text(text, encoding="utf-8")


def _protect_inputs(parser: argparse.ArgumentParser, output: Path | None, inputs: list[Path | None]) -> None:
    if output is None:
        return
    try:
        for path in inputs:
            if path is None:
                continue
            if (output.resolve() == path.resolve()
                    or (output.exists() and path.exists() and output.samefile(path))):
                parser.error("--output must not overwrite an input file")
    except OSError as error:
        parser.error(str(error))


def _initial_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Generate and validate a proposed workforce schedule")
    parser.add_argument("problem", type=Path, help="JSON scheduling problem")
    parser.add_argument("--time-limit", type=float, default=10.0, metavar="SECONDS")
    parser.add_argument("--output", type=Path, help="save JSON instead of printing it")
    args = parser.parse_args(argv)
    _protect_inputs(parser, args.output, [args.problem])
    try:
        problem = SchedulingProblem.model_validate_json(args.problem.read_text(encoding="utf-8"))
        result = solve_schedule(problem, time_limit_seconds=args.time_limit)
    except (OSError, UnicodeError, ValidationError, ValueError) as error:
        parser.error(str(error))
    report = validate_result(problem, result) if result.assignments is not None else None
    try:
        _write_output({
            "result": result.model_dump(mode="json"),
            "validation": {"valid": report.valid, "errors": report.errors} if report else None,
        }, args.output)
    except OSError as error:
        parser.error(str(error))
    return 0 if report is not None and report.valid else 1


def _load_schedule(path: Path) -> OriginalSchedule:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "result" in data:
        data = data["result"]
    if not isinstance(data, dict) or data.get("assignments") is None:
        raise ValueError("schedule JSON must contain assignments or a CLI result with assignments")
    # Only pairs are imported; coverage and validity are recomputed from the problem.
    return OriginalSchedule(assignments=data["assignments"])


def _recovery_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Recover a disrupted schedule, prioritising coverage")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--request", type=Path, help="complete JSON recovery request")
    source.add_argument("--problem", type=Path, help="original JSON scheduling problem")
    parser.add_argument("--schedule", type=Path, help="original assignments or saved CLI output")
    parser.add_argument("--disruption", type=Path, help="JSON absence/reduced availability definition")
    parser.add_argument("--time-limit", type=float, metavar="SECONDS", help="overall recovery budget")
    parser.add_argument("--output", type=Path, help="save JSON instead of printing it")
    args = parser.parse_args(argv)
    _protect_inputs(parser, args.output, [args.request, args.problem, args.schedule, args.disruption])
    if args.request and (args.schedule or args.disruption):
        parser.error("--schedule and --disruption belong with --problem, not --request")
    if args.problem and args.disruption is None:
        parser.error("--problem requires --disruption")
    try:
        if args.request:
            request = RecoveryRequest.model_validate_json(args.request.read_text(encoding="utf-8"))
            if args.time_limit is not None:
                config = RecoveryConfig(**{**request.config.model_dump(), "time_limit_seconds": args.time_limit})
                request = request.model_copy(update={"config": config})
        else:
            problem = SchedulingProblem.model_validate_json(args.problem.read_text(encoding="utf-8"))
            disruption = Disruption.model_validate_json(args.disruption.read_text(encoding="utf-8"))
            config = RecoveryConfig(time_limit_seconds=args.time_limit if args.time_limit is not None else 10)
            if args.schedule:
                original = _load_schedule(args.schedule)
            else:
                generated = solve_schedule(problem, time_limit_seconds=config.time_limit_seconds)
                if generated.assignments is None:
                    raise ValueError(f"no original schedule generated: {generated.status}; supply --schedule")
                original = OriginalSchedule(assignments=generated.assignments)
            request = RecoveryRequest(original_problem=problem, original_schedule=original,
                                      disruption=disruption, config=config)
        result = recover_schedule(request)
        report = validate_recovery(request, result)
        _write_output({
            "original_schedule": request.original_schedule.model_dump(mode="json"),
            "disruption": request.disruption.model_dump(mode="json"),
            "result": result.model_dump(mode="json"),
            "validation": {"valid": report.valid, "errors": report.errors},
        }, args.output)
    except (OSError, UnicodeError, ValidationError, ValueError) as error:
        parser.error(str(error))
    return 0 if report.valid else 1


def main() -> int:
    argv = sys.argv[1:]
    return _recovery_main(argv[1:]) if argv[:1] == ["recover"] else _initial_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
