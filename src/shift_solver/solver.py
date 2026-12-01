"""Maximum position coverage using binary worker-to-shift decisions."""

from itertools import combinations
from math import isfinite
from time import perf_counter

from ortools.sat.python import cp_model

from shift_solver.models import (
    Assignment, Coverage, SchedulingProblem, SchedulingResult, Shortage, SolverStatus,
)


def _build_model(
    problem: SchedulingProblem,
) -> tuple[cp_model.CpModel, dict[tuple[str, str], cp_model.IntVar]]:
    model = cp_model.CpModel()
    decisions: dict[tuple[str, str], cp_model.IntVar] = {}
    for worker_index, worker in enumerate(problem.workers):
        eligible = []
        for shift_index, shift in enumerate(problem.shifts):
            available = any(window.start <= shift.start and shift.end <= window.end
                            for window in worker.availability)
            if shift.required_skills <= worker.skills and available:
                variable = model.new_bool_var(f"assign_{worker_index}_{shift_index}")
                decisions[worker.id, shift.id] = variable
                eligible.append((shift, variable))
        minutes = sum(shift.duration_minutes * variable for shift, variable in eligible)
        # Capping a redundant limit avoids extreme int64 bounds in the CP model.
        budget = min(worker.max_working_minutes,
                     sum(shift.duration_minutes for shift, _ in eligible))
        model.add(minutes <= budget)
        for (first, first_var), (second, second_var) in combinations(eligible, 2):
            if first.start < second.end and second.start < first.end:
                model.add(first_var + second_var <= 1)

    for shift in problem.shifts:
        positions = [decisions[worker.id, shift.id] for worker in problem.workers
                     if (worker.id, shift.id) in decisions]
        model.add(sum(positions) <= min(shift.required_workers, len(positions)))
    model.maximize(sum(decisions.values()))
    return model, decisions


def solve_schedule(
    problem: SchedulingProblem, *, time_limit_seconds: float = 10.0,
) -> SchedulingResult:
    """Return a proposed schedule; a zero-second limit permits an UNKNOWN result.

    The limit applies to CP-SAT search. Measured duration surrounds the solver
    call and excludes model construction. No schedule is returned without an
    actual feasible solution, even though the empty schedule is always allowed.
    """
    if (isinstance(time_limit_seconds, bool)
            or not isinstance(time_limit_seconds, (int, float))
            or not isfinite(time_limit_seconds) or time_limit_seconds < 0):
        raise ValueError("time_limit_seconds must be a finite non-negative number")
    model, decisions = _build_model(problem)
    return _solve_model(problem, model, decisions, time_limit_seconds=time_limit_seconds)


def _solve_model(
    problem: SchedulingProblem, model: cp_model.CpModel,
    decisions: dict[tuple[str, str], cp_model.IntVar], *, time_limit_seconds: float,
) -> SchedulingResult:
    """Run either objective over the shared constraints and extract assignments.

    OPTIMAL describes this model's current objective; recovery interprets it
    separately for coverage and retention.
    """
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    started = perf_counter()
    raw_status = solver.solve(model)
    duration = perf_counter() - started
    status = {
        cp_model.OPTIMAL: SolverStatus.OPTIMAL,
        cp_model.FEASIBLE: SolverStatus.FEASIBLE,
        cp_model.INFEASIBLE: SolverStatus.INFEASIBLE,
        cp_model.MODEL_INVALID: SolverStatus.INVALID,
        cp_model.UNKNOWN: SolverStatus.UNKNOWN,
    }[raw_status]
    common = dict(status=status, time_limit_seconds=time_limit_seconds,
                  solve_duration_seconds=duration, status_detail=solver.solution_info() or None)
    if status not in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE):
        return SchedulingResult(**common, assignments=None, coverage=None, shortages=None)

    assignments = tuple(Assignment(worker_id=worker_id, shift_id=shift_id)
                        for (worker_id, shift_id), variable in decisions.items()
                        if solver.value(variable))
    staffing = {shift.id: 0 for shift in problem.shifts}
    for assignment in assignments:
        staffing[assignment.shift_id] += 1
    required = sum(shift.required_workers for shift in problem.shifts)
    shortages = tuple(
        Shortage(shift_id=shift.id, uncovered_positions=shift.required_workers - staffing[shift.id])
        for shift in problem.shifts if staffing[shift.id] < shift.required_workers
    )
    return SchedulingResult(
        **common, assignments=assignments, shortages=shortages,
        coverage=Coverage(required_positions=required, filled_positions=len(assignments),
                          uncovered_positions=required - len(assignments)),
    )
