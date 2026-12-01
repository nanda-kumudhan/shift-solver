"""Two-stage recovery: maximum coverage, then maximum original-pair retention."""

from time import perf_counter

from shift_solver.disruptions import apply_disruption
from shift_solver.models import Assignment, SchedulingResult, SolverStatus
from shift_solver.recovery_models import RecoveryRequest, RecoveryResult, RecoveryStage
from shift_solver.recovery_validation import calculate_changes, validate_recovery
from shift_solver.solver import _build_model, _solve_model
from shift_solver.validation import validate_result, validate_schedule


def recover_schedule(request: RecoveryRequest) -> RecoveryResult:
    started = perf_counter()
    snapshot = request.model_copy(deep=True)
    disrupted = apply_disruption(request.original_problem, request.disruption)
    original = request.original_schedule.assignments
    original_set = set(original)
    original_report = validate_schedule(request.original_problem, original)
    if not original_report.valid:
        raise ValueError("invalid original schedule: " + "; ".join(original_report.errors))
    # Deleting unavailable assignments preserves every other hard constraint.
    best = tuple(item for item in original if validate_schedule(disrupted, [item]).valid)
    if not validate_schedule(disrupted, best).valid:
        raise ValueError("surviving original assignments failed independent validation")
    source = "original_survivors"
    first = RecoveryStage(detail="overall time budget exhausted")
    second = RecoveryStage(detail="coverage stage returned no validated solution")
    coverage_proven = retention_proven = False

    def remaining() -> float:
        return max(0.0, request.config.time_limit_seconds - (perf_counter() - started))

    def score(assignments: tuple[Assignment, ...]) -> tuple[int, int]:
        return len(assignments), len(original_set & set(assignments))

    def assess(candidate: SchedulingResult, *, target: int | None = None) -> RecoveryStage:
        report = validate_result(disrupted, candidate) if candidate.assignments is not None else None
        valid = report.valid if report else None
        detail = candidate.status_detail
        if report is not None and not report.valid:
            detail = "; ".join(report.errors)
        if valid and target is not None and report.coverage.filled_positions != target:
            valid = False
            detail = "retention stage changed the fixed coverage level"
        return RecoveryStage(
            status=candidate.status, time_limit_seconds=candidate.time_limit_seconds,
            solve_duration_seconds=candidate.solve_duration_seconds, solution_valid=valid,
            filled_positions=report.coverage.filled_positions if valid else None,
            retained_assignments=score(candidate.assignments)[1] if valid else None,
            detail=detail,
        )

    if remaining() > 0:
        model, decisions = _build_model(disrupted)
        limit = remaining() * request.config.coverage_time_fraction
        if limit > 0:
            candidate = _solve_model(disrupted, model, decisions, time_limit_seconds=limit)
            first = assess(candidate)
            if first.solution_valid:
                if score(candidate.assignments) >= score(best):
                    best, source = candidate.assignments, "coverage"
                coverage_proven = (first.status == SolverStatus.OPTIMAL
                                   and first.filled_positions == len(best))
                # Fix achieved coverage even when stage one could not prove it maximal.
                model.add(sum(decisions.values()) == len(best))
                model.maximize(sum(variable for pair, variable in decisions.items()
                                   if Assignment(worker_id=pair[0], shift_id=pair[1]) in original_set))
                best_set = set(best)
                for (worker_id, shift_id), variable in decisions.items():
                    model.add_hint(variable, int(Assignment(worker_id=worker_id, shift_id=shift_id)
                                                 in best_set))
                limit = remaining()
                second = RecoveryStage(detail="overall time budget exhausted")
                if limit > 0:
                    candidate = _solve_model(disrupted, model, decisions, time_limit_seconds=limit)
                    second = assess(candidate, target=len(best))
                    if second.solution_valid:
                        if score(candidate.assignments) >= score(best):
                            best, source = candidate.assignments, "retention"
                        retention_proven = (second.status == SolverStatus.OPTIMAL
                                            and second.retained_assignments == score(best)[1])

    report = validate_schedule(disrupted, best)
    result = RecoveryResult(
        status=SolverStatus.OPTIMAL if coverage_proven and retention_proven else SolverStatus.FEASIBLE,
        disrupted_problem=disrupted, assignments=best, original_coverage=original_report.coverage,
        coverage=report.coverage, shortages=report.shortages,
        changes=calculate_changes(original, best, disrupted),
        coverage_stage=first, retention_stage=second,
        coverage_proven_optimal=coverage_proven, retention_proven_optimal=retention_proven,
        selected_source=source, time_limit_seconds=request.config.time_limit_seconds,
        duration_seconds=perf_counter() - started,
    )
    validation = validate_recovery(request, result, input_snapshot=snapshot)
    if not validation.valid:
        raise ValueError("recovery failed independent validation: " + "; ".join(validation.errors))
    return result.model_copy(update={"duration_seconds": perf_counter() - started})
