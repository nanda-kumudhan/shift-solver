"""Independent recovery reporting and validation; no CP-SAT imports."""

from collections.abc import Sequence

from shift_solver.models import Assignment, SchedulingProblem, SolverStatus
from shift_solver.recovery_models import AssignmentChanges, RecoveryRequest, RecoveryResult
from shift_solver.validation import ValidationReport, validate_schedule


def calculate_changes(
    original: Sequence[Assignment], revised: Sequence[Assignment], disrupted: SchedulingProblem,
) -> AssignmentChanges:
    """Set metrics for validated schedules, independent of either solver objective."""
    before, after = set(original), set(revised)
    workers = {worker.id: worker for worker in disrupted.workers}
    shifts = {shift.id: shift for shift in disrupted.shifts}
    directly_lost = {
        assignment for assignment in before
        if not any(window.start <= shifts[assignment.shift_id].start
                   and shifts[assignment.shift_id].end <= window.end
                   for window in workers[assignment.worker_id].availability)
    }
    removed, added = before - after, after - before

    def ordered(items: set[Assignment]) -> tuple[Assignment, ...]:
        return tuple(sorted(items, key=lambda item: (item.worker_id, item.shift_id)))

    return AssignmentChanges(
        retained=ordered(before & after), removed=ordered(removed), added=ordered(added),
        directly_lost=ordered(directly_lost), displaced=ordered(removed - directly_lost),
        affected_workers=tuple(sorted({item.worker_id for item in removed | added})),
        retention_fraction=len(before & after) / len(before) if before else 1.0,
    )


def _disrupted_problem_errors(request: RecoveryRequest, changed: SchedulingProblem) -> list[str]:
    """Check availability by endpoint membership, independently of interval subtraction."""
    original = request.original_problem
    errors = []
    if changed.shifts != original.shifts:
        errors.append("disruption changed shifts")
    workers = {worker.id: worker for worker in changed.workers}
    if set(workers) != {worker.id for worker in original.workers}:
        return [*errors, "disruption changed worker identifiers"]
    reductions = {item.worker_id: item.availability for item in request.disruption.availability_reductions}
    for worker in original.workers:
        actual = workers[worker.id]
        if actual.skills != worker.skills or actual.max_working_minutes != worker.max_working_minutes:
            errors.append(f"disruption changed worker qualifications or working limit: {worker.id}")
        remaining = reductions.get(worker.id, worker.availability)
        absences = [item for item in request.disruption.absences if item.worker_id == worker.id]
        windows = (*worker.availability, *remaining, *absences, *actual.availability)
        points = sorted({point for window in windows for point in (window.start, window.end)})
        for start, _ in zip(points, points[1:]):
            expected = (any(window.start <= start < window.end for window in worker.availability)
                        and any(window.start <= start < window.end for window in remaining)
                        and not any(window.start <= start < window.end for window in absences))
            available = any(window.start <= start < window.end for window in actual.availability)
            if available != expected:
                errors.append(f"disrupted availability mismatch: {worker.id}")
                break
    return errors


def validate_recovery(
    request: RecoveryRequest, result: RecoveryResult, *, input_snapshot: RecoveryRequest | None = None,
) -> ValidationReport:
    """Validate feasibility and reported metrics, not optimisation optimality.

    Callers can supply a deep pre-execution snapshot to check input immutability.
    Frozen domain models also prevent ordinary in-place mutation.
    """
    errors: list[str] = []
    if input_snapshot is not None and input_snapshot != request:
        errors.append("recovery input changed")
    original = validate_schedule(request.original_problem, request.original_schedule.assignments)
    if not original.valid:
        return ValidationReport(errors=(*errors, *original.errors))
    try:
        request.disruption.validate_for(request.original_problem)
    except ValueError as error:
        return ValidationReport(errors=(*errors, str(error)))
    errors.extend(_disrupted_problem_errors(request, result.disrupted_problem))
    if errors:
        return ValidationReport(errors=tuple(errors))
    revised = validate_schedule(result.disrupted_problem, result.assignments)
    if not revised.valid:
        return ValidationReport(errors=revised.errors)
    if result.original_coverage != original.coverage:
        errors.append("reported original coverage does not match original assignments")
    if result.coverage != revised.coverage:
        errors.append("reported revised coverage does not match revised assignments")
    expected_shortages = {item.shift_id: item.uncovered_positions for item in revised.shortages}
    actual_shortages = {item.shift_id: item.uncovered_positions for item in result.shortages}
    if actual_shortages != expected_shortages or len(actual_shortages) != len(result.shortages):
        errors.append("reported recovery shortages do not match revised assignments")
    expected_changes = calculate_changes(request.original_schedule.assignments,
                                         result.assignments, result.disrupted_problem)
    for field in ("retained", "removed", "added", "directly_lost", "displaced", "affected_workers"):
        expected, actual = getattr(expected_changes, field), getattr(result.changes, field)
        if set(actual) != set(expected) or len(actual) != len(set(actual)):
            errors.append(f"reported {field} does not match assignment changes")
    if result.changes.retention_fraction != expected_changes.retention_fraction:
        errors.append("reported retention fraction does not match assignment changes")
    # These checks establish consistency of proof metadata, not proof independently.
    first, second = result.coverage_stage, result.retention_stage
    if result.coverage_proven_optimal and not (
        first.status == SolverStatus.OPTIMAL and first.solution_valid is True
        and first.filled_positions == revised.coverage.filled_positions
    ):
        errors.append("coverage proof flag lacks matching optimal stage evidence")
    if result.retention_proven_optimal and not (
        second.status == SolverStatus.OPTIMAL and second.solution_valid is True
        and second.filled_positions == revised.coverage.filled_positions
        and second.retained_assignments == len(expected_changes.retained)
    ):
        errors.append("retention proof flag lacks matching optimal stage evidence")
    expected_status = (SolverStatus.OPTIMAL if result.coverage_proven_optimal
                       and result.retention_proven_optimal else SolverStatus.FEASIBLE)
    if result.status != expected_status:
        errors.append("overall status does not match optimisation proof flags")
    if result.time_limit_seconds != request.config.time_limit_seconds:
        errors.append("reported recovery time limit differs from configuration")
    return ValidationReport(errors=tuple(errors), coverage=revised.coverage, shortages=revised.shortages)
