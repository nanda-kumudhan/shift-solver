"""Measure unchanged algorithms and independently audit every available result."""

from time import perf_counter, process_time
import resource

from shift_solver.baseline import greedy_schedule
from shift_solver.disruptions import apply_disruption
from shift_solver.models import SchedulingProblem
from shift_solver.recovery import recover_schedule
from shift_solver.recovery_models import OriginalSchedule, RecoveryConfig, RecoveryRequest
from shift_solver.recovery_validation import calculate_changes, validate_recovery
from shift_solver.solver import _build_model, _solve_model
from shift_solver.validation import validate_result, validate_schedule


def fresh_with_overall_budget(problem: SchedulingProblem, budget: float):
    """Same SS-001 model/search, with construction deducted from the search limit.

    No hints, retention objective, solver parameters or constraints are changed.
    Like recovery, extraction/final validation can overrun this soft budget.
    The runner separately enforces a hard process wall limit.
    """
    started = perf_counter()
    model, decisions = _build_model(problem)
    construction = perf_counter() - started
    result = _solve_model(problem, model, decisions, time_limit_seconds=max(0.0, budget - construction))
    return result, construction


def measure(request: RecoveryRequest, algorithm: str, budget: float) -> dict:
    if algorithm not in ("initial", "initial-greedy", "greedy", "fresh", "recovery"):
        raise ValueError("unknown benchmark algorithm")
    before = request.model_copy(deep=True)
    prepared = perf_counter()
    problem = request.original_problem
    original = request.original_schedule.assignments
    disrupted = apply_disruption(problem, request.disruption)
    original_report = validate_schedule(problem, original)
    if not original_report.valid:
        raise ValueError("invalid original schedule")
    direct = calculate_changes(original, (), disrupted).directly_lost
    lost = set(direct)
    survivors = tuple(a for a in original if a not in lost)
    survivor_report = validate_schedule(disrupted, survivors)
    if not survivor_report.valid:
        raise ValueError("invalid surviving schedule")
    timed_request = RecoveryRequest(original_problem=problem,
        original_schedule=OriginalSchedule(assignments=original), disruption=request.disruption,
        config=RecoveryConfig(time_limit_seconds=float(budget)))
    timed_snapshot = timed_request.model_copy(deep=True)
    preparation_seconds = perf_counter() - prepared
    started, cpu_started = perf_counter(), process_time()
    construction = None
    if algorithm in ("greedy", "initial-greedy"):
        result = None
        assignments = greedy_schedule(problem if algorithm == "initial-greedy" else disrupted)
        status, solve_seconds, coverage_proof, retention_proof = "valid", None, None, None
        stages = None
    elif algorithm == "recovery":
        result = recover_schedule(timed_request)
        assignments, status = result.assignments, result.status
        solve_seconds = result.coverage_stage.solve_duration_seconds + result.retention_stage.solve_duration_seconds
        coverage_proof, retention_proof = result.coverage_proven_optimal, result.retention_proven_optimal
        stages = {"coverage": result.coverage_stage.model_dump(mode="json"),
                  "retention": result.retention_stage.model_dump(mode="json")}
    else:
        result, construction = fresh_with_overall_budget(problem if algorithm == "initial" else disrupted, budget)
        assignments, status = result.assignments, result.status
        solve_seconds, coverage_proof, retention_proof = result.solve_duration_seconds, status == "optimal", None
        stages = {"coverage": {"status": status, "time_limit_seconds": result.time_limit_seconds}}
    elapsed, cpu_seconds = perf_counter() - started, process_time() - cpu_started
    audit_started = perf_counter()
    target = problem if algorithm.startswith("initial") else disrupted
    report = None
    if assignments is not None:
        if algorithm == "recovery":
            report = validate_recovery(timed_request, result, input_snapshot=timed_snapshot)
        elif result is not None:
            report = validate_result(target, result)
        else:
            report = validate_schedule(target, assignments)
    errors = list(report.errors) if report else []
    if request != before:
        errors.append("algorithm mutated benchmark inputs")
    valid = report.valid and not errors if report else None
    changes = calculate_changes(original, assignments, disrupted) if valid else None
    coverage = report.coverage if valid else None
    return {
        "outcome": "invalid_schedule" if errors else "completed", "status": str(status),
        "worker_count": len(problem.workers), "shift_count": len(problem.shifts),
        "required_positions": sum(s.required_workers for s in problem.shifts),
        "original_filled": len(original), "surviving_filled": len(survivors),
        "filled": coverage.filled_positions if coverage else None,
        "unfilled": coverage.uncovered_positions if coverage else None,
        "coverage_fraction": coverage.fraction if coverage else None,
        "retained": len(changes.retained) if changes else None,
        "removed": len(changes.removed) if changes else None,
        "added": len(changes.added) if changes else None,
        "direct_losses": len(direct), "displaced": len(changes.displaced) if changes else None,
        "retention_fraction": changes.retention_fraction if changes else None,
        "affected_workers": list(changes.affected_workers) if changes else None,
        "coverage_proven_optimal": coverage_proof, "retention_proven_optimal": retention_proof,
        "validation_valid": valid, "validation_errors": errors,
        "solve_seconds": solve_seconds, "algorithm_seconds": elapsed, "cpu_seconds": cpu_seconds,
        "model_construction_seconds": construction,
        "non_search_seconds": max(0.0, elapsed - solve_seconds) if solve_seconds is not None else None,
        "audit_seconds": perf_counter() - audit_started, "preparation_seconds": preparation_seconds,
        "budget_seconds": budget,
        "budget_exhausted_unproven": algorithm not in ("greedy", "initial-greedy") and elapsed >= budget and not (
            coverage_proof and (retention_proof if algorithm == "recovery" else True)),
        "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        "stages": stages,
        "assignments": [a.model_dump(mode="json") for a in assignments] if assignments is not None else None,
        "shortages": [s.model_dump(mode="json") for s in report.shortages] if valid else None,
        "changes": changes.model_dump(mode="json") if changes else None,
        "solver_result": result.model_dump(mode="json", exclude={"disrupted_problem"}) if result else None,
    }
