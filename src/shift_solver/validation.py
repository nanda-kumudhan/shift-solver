"""Check schedules from any source without importing OR-Tools or the solver."""

from collections import Counter, defaultdict
from collections.abc import Sequence

from shift_solver.models import (
    Assignment, Coverage, Model, SchedulingProblem, SchedulingResult, Shift, Shortage,
)


class ValidationReport(Model):
    errors: tuple[str, ...] = ()
    coverage: Coverage | None = None
    shortages: tuple[Shortage, ...] | None = None

    @property
    def valid(self) -> bool:
        return not self.errors


def validate_schedule(
    problem: SchedulingProblem, assignments: Sequence[Assignment],
) -> ValidationReport:
    workers = {worker.id: worker for worker in problem.workers}
    shifts = {shift.id: shift for shift in problem.shifts}
    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    assigned_shifts: dict[str, list[Shift]] = defaultdict(list)
    staffing: Counter[str] = Counter()

    for assignment in assignments:
        worker_id, shift_id = assignment.worker_id, assignment.shift_id
        pair = (worker_id, shift_id)
        if pair in seen:
            errors.append(f"duplicate assignment: {worker_id} / {shift_id}")
            continue
        seen.add(pair)
        worker, shift = workers.get(worker_id), shifts.get(shift_id)
        if worker is None:
            errors.append(f"unknown worker: {worker_id}")
        if shift is None:
            errors.append(f"unknown shift: {shift_id}")
        if worker is None or shift is None:
            continue
        if not shift.required_skills <= worker.skills:
            errors.append(f"unqualified worker: {worker_id} / {shift_id}")
        if not any(window.start <= shift.start and shift.end <= window.end
                   for window in worker.availability):
            errors.append(f"worker unavailable: {worker_id} / {shift_id}")
        assigned_shifts[worker_id].append(shift)
        staffing[shift_id] += 1

    for worker_id, duties in assigned_shifts.items():
        duties.sort(key=lambda shift: shift.start)
        # The furthest end catches nested intervals as well as adjacent overlaps.
        latest_end = duties[0].end
        for shift in duties[1:]:
            if shift.start < latest_end:
                errors.append(f"overlapping assignments: {worker_id} / {shift.id}")
            latest_end = max(latest_end, shift.end)
        minutes = sum(shift.duration_minutes for shift in duties)
        if minutes > workers[worker_id].max_working_minutes:
            errors.append(f"working-minute limit exceeded: {worker_id}")

    for shift in problem.shifts:
        if staffing[shift.id] > shift.required_workers:
            errors.append(f"overstaffed shift: {shift.id}")

    if errors:
        # Coverage on an invalid schedule would misleadingly count illegal work.
        return ValidationReport(errors=tuple(errors))
    shortages = tuple(
        Shortage(shift_id=shift.id, uncovered_positions=shift.required_workers - staffing[shift.id])
        for shift in problem.shifts if staffing[shift.id] < shift.required_workers
    )
    required = sum(shift.required_workers for shift in problem.shifts)
    filled = len(assignments)
    return ValidationReport(
        coverage=Coverage(required_positions=required, filled_positions=filled,
                          uncovered_positions=required - filled),
        shortages=shortages,
    )


def validate_result(problem: SchedulingProblem, result: SchedulingResult) -> ValidationReport:
    """Recompute coverage and compare every reported shortage against assignments."""
    if result.assignments is None:
        return ValidationReport(errors=("result has no schedule to validate",))
    report = validate_schedule(problem, result.assignments)
    if not report.valid:
        return report
    errors: list[str] = []
    if result.coverage != report.coverage:
        errors.append("reported coverage does not match assignments")
    expected = {item.shift_id: item.uncovered_positions for item in report.shortages}
    actual = {item.shift_id: item.uncovered_positions for item in result.shortages}
    if len(actual) != len(result.shortages) or actual != expected:
        errors.append("reported shortages do not match assignments")
    return ValidationReport(errors=tuple(errors), coverage=report.coverage, shortages=report.shortages)
