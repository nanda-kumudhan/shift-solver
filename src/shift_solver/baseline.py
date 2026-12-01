"""Small reference baseline: first available worker, in chronological shift order."""

from shift_solver.models import Assignment, SchedulingProblem
from shift_solver.validation import validate_schedule


def greedy_schedule(problem: SchedulingProblem) -> tuple[Assignment, ...]:
    assignments: list[Assignment] = []
    for shift in sorted(problem.shifts, key=lambda item: (item.start, item.id)):
        filled = 0
        for worker in problem.workers:
            candidate = Assignment(worker_id=worker.id, shift_id=shift.id)
            if validate_schedule(problem, [*assignments, candidate]).valid:
                assignments.append(candidate)
                filled += 1
                if filled == shift.required_workers:
                    break
    return tuple(assignments)
