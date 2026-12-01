"""Apply availability reductions and subtract half-open absence intervals."""

from shift_solver.models import Interval, SchedulingProblem, Worker
from shift_solver.recovery_models import Disruption


def apply_disruption(problem: SchedulingProblem, disruption: Disruption) -> SchedulingProblem:
    disruption.validate_for(problem)
    reductions = {item.worker_id: item.availability for item in disruption.availability_reductions}
    workers = []
    for worker in problem.workers:
        windows = list(reductions.get(worker.id, worker.availability))
        for absence in disruption.absences:
            if absence.worker_id != worker.id:
                continue
            remaining = []
            for window in windows:
                if absence.end <= window.start or window.end <= absence.start:
                    remaining.append(window)
                    continue
                if window.start < absence.start:
                    remaining.append(Interval(start=window.start, end=absence.start))
                if absence.end < window.end:
                    remaining.append(Interval(start=absence.end, end=window.end))
            windows = remaining
        workers.append(Worker.model_validate({**worker.model_dump(), "availability": windows}))
    return SchedulingProblem(workers=workers, shifts=problem.shifts)
