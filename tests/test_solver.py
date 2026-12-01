from copy import deepcopy
from datetime import datetime, timedelta, timezone
from itertools import combinations, product
from random import Random

import pytest
from ortools.sat.python import cp_model

from shift_solver import solver
from shift_solver.baseline import greedy_schedule
from shift_solver.models import Assignment, SchedulingProblem, Shortage, SolverStatus
from shift_solver.validation import validate_result


def checked_solve(problem, expected):
    result = solver.solve_schedule(problem, time_limit_seconds=5)
    assert result.status == SolverStatus.OPTIMAL
    assert result.coverage.filled_positions == expected
    assert validate_result(problem, result).valid
    pairs = [(item.worker_id, item.shift_id) for item in result.assignments]
    assert len(pairs) == len(set(pairs))
    assert result.time_limit_seconds == 5
    assert result.solve_duration_seconds >= 0
    return result


def test_full_coverage(problem):
    result = checked_solve(problem, 1)
    assert result.assignments == (Assignment(worker_id="worker-a", shift_id="morning"),)
    assert result.coverage.fraction == 1
    assert result.shortages == ()


@pytest.mark.parametrize("change", [
    {"skills": []}, {"skills": ["unrelated"]}, {"availability": []},
    {"availability": [{"start": "2026-12-01T09:01Z", "end": "2026-12-01T18:00Z"}]},
    {"availability": [{"start": "2026-12-01T08:00Z", "end": "2026-12-01T12:59Z"}]},
    {"max_working_minutes": 239}, {"max_working_minutes": 0},
    {"availability": [
        {"start": "2026-12-01T08:00Z", "end": "2026-12-01T11:00Z"},
        {"start": "2026-12-01T11:01Z", "end": "2026-12-01T18:00Z"},
    ]},
])
def test_ineligible_worker_cannot_be_assigned(problem_data, change):
    problem_data["workers"][0].update(change)
    result = checked_solve(SchedulingProblem.model_validate(problem_data), 0)
    assert result.shortages == (Shortage(shift_id="morning", uncovered_positions=1),)


def test_all_required_skills_are_needed(problem_data):
    problem_data["shifts"][0]["required_skills"].append("lifting")
    checked_solve(SchedulingProblem.model_validate(problem_data), 0)


@pytest.mark.parametrize("needed,expected", [(1, 1), (2, 2), (3, 2)])
def test_staffing_cap_multiple_workers_and_shortages(problem_data, needed, expected):
    second = deepcopy(problem_data["workers"][0])
    second["id"] = "worker-b"
    problem_data["workers"].append(second)
    problem_data["shifts"][0]["required_workers"] = needed
    result = checked_solve(SchedulingProblem.model_validate(problem_data), expected)
    assert result.coverage.uncovered_positions == needed - expected
    assert sum(item.uncovered_positions for item in result.shortages) == needed - expected


@pytest.mark.parametrize("start,end,expected", [
    ("12:00", "16:00", 1), ("10:00", "11:00", 1), ("13:00", "17:00", 2),
])
def test_overlap_and_exact_boundaries(problem_data, start, end, expected):
    second = deepcopy(problem_data["shifts"][0])
    second.update(id="second", start=f"2026-12-01T{start}Z", end=f"2026-12-01T{end}Z")
    problem_data["shifts"].append(second)
    checked_solve(SchedulingProblem.model_validate(problem_data), expected)


@pytest.mark.parametrize("budget,expected", [(479, 1), (480, 2), (2**63 - 1, 2)])
def test_total_working_minutes(problem_data, budget, expected):
    problem_data["workers"][0]["max_working_minutes"] = budget
    second = deepcopy(problem_data["shifts"][0])
    second.update(id="later", start="2026-12-01T13:00Z", end="2026-12-01T17:00Z")
    problem_data["shifts"].append(second)
    checked_solve(SchedulingProblem.model_validate(problem_data), expected)


def test_adjacent_availability_and_different_offsets(problem_data):
    problem_data["workers"][0]["availability"] = [
        {"start": "2026-12-01T10:00+01:00", "end": "2026-12-01T12:00+01:00"},
        {"start": "2026-12-01T11:00Z", "end": "2026-12-01T13:00Z"},
    ]
    checked_solve(SchedulingProblem.model_validate(problem_data), 1)


@pytest.mark.parametrize("workers,shifts,expected", [(False, True, 0), (True, False, 0), (False, False, 0)])
def test_empty_inputs(problem_data, workers, shifts, expected):
    if not workers:
        problem_data["workers"] = []
    if not shifts:
        problem_data["shifts"] = []
    checked_solve(SchedulingProblem.model_validate(problem_data), expected)


def test_cp_sat_improves_on_greedy(problem_data):
    problem_data["workers"][0]["max_working_minutes"] = 240
    general = deepcopy(problem_data["workers"][0])
    general.update(id="worker-b", skills=[])
    problem_data["workers"].append(general)
    specialist = deepcopy(problem_data["shifts"][0])
    specialist.update(id="specialist", start="2026-12-01T13:00Z", end="2026-12-01T17:00Z")
    problem_data["shifts"][0]["required_skills"] = []
    problem_data["shifts"].append(specialist)
    problem = SchedulingProblem.model_validate(problem_data)
    assert len(greedy_schedule(problem)) == 1
    result = checked_solve(problem, 2)
    assert set(result.assignments) == {
        Assignment(worker_id="worker-b", shift_id="morning"),
        Assignment(worker_id="worker-a", shift_id="specialist"),
    }


@pytest.mark.parametrize("limit", [-1, float("nan"), float("inf"), True, "5"])
def test_invalid_time_limit(problem, limit):
    with pytest.raises(ValueError, match="finite non-negative"):
        solver.solve_schedule(problem, time_limit_seconds=limit)


def test_real_zero_time_limit_returns_unknown(problem):
    result = solver.solve_schedule(problem, time_limit_seconds=0)
    assert result.status == SolverStatus.UNKNOWN
    assert result.assignments is None
    assert result.coverage is None
    assert result.shortages is None
    assert not validate_result(problem, result).valid


@pytest.mark.parametrize("mode,expected", [
    ("infeasible", SolverStatus.INFEASIBLE), ("invalid", SolverStatus.INVALID),
])
def test_real_backend_failure_statuses(problem, monkeypatch, mode, expected):
    # Valid scheduling inputs always allow the empty schedule. Exercise backend
    # failures with deliberately contradictory/invalid CP models, not fake statuses.
    model = cp_model.CpModel()
    if mode == "infeasible":
        model.add(False)
    else:
        model.new_int_var(2, 1, "empty-domain")
    monkeypatch.setattr(solver, "_build_model", lambda _: (model, {}))
    result = solver.solve_schedule(problem)
    assert result.status == expected
    assert result.assignments is result.coverage is result.shortages is None
    assert result.status_detail


def test_real_feasible_status_is_not_labelled_optimal(problem, monkeypatch):
    model = cp_model.CpModel()
    variables = [model.new_bool_var(f"x{i}") for i in range(10)]
    model.maximize(sum(variables))
    model.add_decision_strategy(variables, cp_model.CHOOSE_FIRST, cp_model.SELECT_MIN_VALUE)
    backend = cp_model.CpSolver()
    backend.parameters.cp_model_presolve = False
    backend.parameters.stop_after_first_solution = True
    backend.parameters.search_branching = cp_model.FIXED_SEARCH
    backend.parameters.linearization_level = 0
    monkeypatch.setattr(solver, "_build_model", lambda _: (model, {}))
    monkeypatch.setattr(solver.cp_model, "CpSolver", lambda: backend)
    result = solver.solve_schedule(problem)
    assert result.status == SolverStatus.FEASIBLE
    assert backend.objective_value < backend.best_objective_bound
    assert result.assignments == ()
    assert validate_result(problem, result).valid


def exhaustive_coverage(problem):
    """Enumerate every pair, including ineligible ones; no solver/validator reuse."""
    pairs = list(product(problem.workers, problem.shifts))
    best = 0
    for mask in product((False, True), repeat=len(pairs)):
        chosen = [pair for pair, selected in zip(pairs, mask) if selected]
        if len(chosen) <= best:
            continue
        if any(not shift.required_skills.issubset(worker.skills) or not any(
            window.start <= shift.start and window.end >= shift.end for window in worker.availability
        ) for worker, shift in chosen):
            continue
        if any(sum(shift.id == duty.id for _, duty in chosen) > shift.required_workers
               for shift in problem.shifts):
            continue
        valid = True
        for worker in problem.workers:
            duties = [shift for person, shift in chosen if person.id == worker.id]
            minutes = sum(int((shift.end - shift.start).total_seconds()) // 60 for shift in duties)
            if minutes > worker.max_working_minutes or any(
                max(a.start, b.start) < min(a.end, b.end) for a, b in combinations(duties, 2)
            ):
                valid = False
                break
        if valid:
            best = len(chosen)
    return best


@pytest.mark.parametrize("seed", range(30))
def test_matches_exhaustive_optimum(seed):
    rng = Random(seed)
    origin = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
    workers = [{
        "id": f"worker-{i}", "skills": ["first-aid"] if rng.choice([False, True]) else [],
        "max_working_minutes": rng.choice([0, 60, 120, 240]),
        "availability": [{"start": origin + timedelta(minutes=rng.choice([0, 60])),
                          "end": origin + timedelta(minutes=rng.choice([180, 240]))}],
    } for i in range(rng.randint(1, 3))]
    shifts = []
    for i in range(rng.randint(1, 3)):
        start = origin + timedelta(minutes=rng.choice([0, 30, 60, 120]))
        shifts.append({"id": f"shift-{i}", "start": start,
                       "end": start + timedelta(minutes=rng.choice([30, 60, 120])),
                       "required_skills": ["first-aid"] if rng.choice([False, True]) else [],
                       "required_workers": rng.choice([1, 2])})
    problem = SchedulingProblem(workers=workers, shifts=shifts)
    checked_solve(problem, exhaustive_coverage(problem))
