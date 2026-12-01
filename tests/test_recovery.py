from copy import deepcopy
from datetime import datetime, timedelta, timezone
from itertools import combinations, product
from random import Random

import pytest
from ortools.sat.python import cp_model

from shift_solver import recovery
from shift_solver.baseline import greedy_schedule
from shift_solver.disruptions import apply_disruption
from shift_solver.models import Assignment, SchedulingProblem, SolverStatus
from shift_solver.recovery_models import Disruption, OriginalSchedule, RecoveryConfig, RecoveryRequest
from shift_solver.recovery_validation import validate_recovery
from shift_solver.solver import solve_schedule
from shift_solver.validation import validate_schedule


def checked(request, coverage, retained):
    before = deepcopy(request)
    result = recovery.recover_schedule(request)
    assert request == before
    assert result.status == "optimal"
    assert result.coverage_proven_optimal and result.retention_proven_optimal
    assert result.coverage.filled_positions == coverage
    assert len(result.changes.retained) == retained
    assert result.coverage_stage.status == result.retention_stage.status == "optimal"
    assert validate_recovery(request, result, input_snapshot=before).valid
    return result


def test_available_replacement(replacement_request):
    result = checked(replacement_request, 1, 0)
    assert result.assignments == (Assignment(worker_id="worker-b", shift_id="morning"),)
    assert result.changes.removed == result.changes.directly_lost == replacement_request.original_schedule.assignments
    assert result.changes.displaced == ()
    assert result.changes.added == result.assignments
    assert result.changes.affected_workers == ("worker-a", "worker-b")
    assert result.changes.retention_fraction == 0


def test_insufficient_workforce_and_multiple_positions(replacement_request):
    data = replacement_request.model_dump(mode="json")
    data["original_problem"]["shifts"][0]["required_workers"] = 2
    data["original_schedule"]["assignments"].append({"worker_id": "worker-b", "shift_id": "morning"})
    result = checked(RecoveryRequest.model_validate(data), 1, 1)
    assert result.coverage.uncovered_positions == 1
    assert result.shortages[0].uncovered_positions == 1
    assert len(result.changes.removed) == 1
    assert len(result.changes.added) == 0


def test_chain_and_coverage_priority():
    workers = [{"id": name, "skills": skills, "max_working_minutes": 240,
                "availability": [{"start": "2026-12-01T09:00Z", "end": "2026-12-01T13:00Z"}]}
               for name, skills in [("a", ["x"]), ("b", ["x", "y"]),
                                    ("c", ["y", "z"]), ("d", ["z"])]]
    shifts = [{"id": name, "required_skills": [skill], "required_workers": 1,
               "start": "2026-12-01T09:00Z", "end": "2026-12-01T13:00Z"}
              for name, skill in [("one", "x"), ("two", "y"), ("three", "z")]]
    original = [Assignment(worker_id=worker, shift_id=shift)
                for worker, shift in [("a", "one"), ("b", "two"), ("c", "three")]]
    request = RecoveryRequest(original_problem=SchedulingProblem(workers=workers, shifts=shifts),
                              original_schedule=OriginalSchedule(assignments=original),
                              disruption=Disruption(absences=[{"worker_id": "a",
                                  "start": "2026-12-01T09:00Z", "end": "2026-12-01T13:00Z"}]))
    result = checked(request, 3, 0)
    assert set(result.assignments) == {Assignment(worker_id=w, shift_id=s)
                                      for w, s in [("b", "one"), ("c", "two"), ("d", "three")]}
    assert len(result.changes.directly_lost) == 1
    assert len(result.changes.displaced) == 2
    assert len(result.changes.removed) == len(result.changes.added) == 3
    # Keeping unaffected pairs is feasible, but loses coverage and must be rejected.
    survivors = original[1:]
    assert validate_schedule(result.disrupted_problem, survivors).valid
    assert len(survivors) == 2
    assert result.coverage.filled_positions > len(survivors)


def test_preserves_unaffected_assignments_and_touching_absence(replacement_request):
    data = replacement_request.model_dump(mode="json")
    data["disruption"]["absences"][0].update(start="2026-12-01T13:00Z", end="2026-12-01T14:00Z")
    result = checked(RecoveryRequest.model_validate(data), 1, 1)
    assert result.changes.removed == result.changes.added == result.changes.directly_lost == ()
    assert result.changes.affected_workers == ()


def test_multiple_absences_and_overlapping_intervals(replacement_request):
    data = replacement_request.model_dump(mode="json")
    data["disruption"]["absences"].extend([
        {"worker_id": "worker-a", "start": "2026-12-01T09:00Z", "end": "2026-12-01T11:00Z"},
        {"worker_id": "worker-b", "start": "2026-12-01T12:00Z", "end": "2026-12-01T14:00Z"},
    ])
    result = checked(RecoveryRequest.model_validate(data), 0, 0)
    assert result.coverage.uncovered_positions == 1


@pytest.mark.parametrize("use_reduction", [False, True])
def test_partial_absence_only_changes_selected_shifts(replacement_request, use_reduction):
    data = replacement_request.model_dump(mode="json")
    later = {**data["original_problem"]["shifts"][0], "id": "later",
             "start": "2026-12-01T13:00Z", "end": "2026-12-01T17:00Z"}
    data["original_problem"]["shifts"].append(later)
    data["original_schedule"]["assignments"].append({"worker_id": "worker-a", "shift_id": "later"})
    data["disruption"] = ({"availability_reductions": [{"worker_id": "worker-a", "availability": [
        {"start": "2026-12-01T13:00Z", "end": "2026-12-01T18:00Z"}]}]}
        if use_reduction else {"absences": [{"worker_id": "worker-a",
            "start": "2026-12-01T10:00Z", "end": "2026-12-01T11:00Z"}]})
    result = checked(RecoveryRequest.model_validate(data), 2, 1)
    assert result.changes.retained == (Assignment(worker_id="worker-a", shift_id="later"),)
    assert result.changes.directly_lost == (Assignment(worker_id="worker-a", shift_id="morning"),)


def test_empty_schedule_and_empty_problem():
    request = RecoveryRequest(original_problem=SchedulingProblem(workers=[], shifts=[]),
                              original_schedule=OriginalSchedule(assignments=[]), disruption=Disruption())
    result = checked(request, 0, 0)
    assert result.changes.retention_fraction == result.coverage.fraction == 1
    assert result.changes.affected_workers == ()


def test_original_shortages_can_gain_coverage(replacement_request):
    data = replacement_request.model_dump(mode="json")
    data["original_schedule"]["assignments"] = []
    result = checked(RecoveryRequest.model_validate(data), 1, 0)
    assert result.original_coverage.filled_positions == 0
    assert len(result.changes.added) == 1 and len(result.changes.removed) == 0
    assert result.changes.retention_fraction == 1


def test_zero_budget_returns_valid_survivors_without_proof(replacement_request):
    request = replacement_request.model_copy(update={"config": RecoveryConfig(time_limit_seconds=0)})
    result = recovery.recover_schedule(request)
    assert result.status == "feasible"
    assert not result.coverage_proven_optimal and not result.retention_proven_optimal
    assert result.coverage_stage.status is result.retention_stage.status is None
    assert result.selected_source == "original_survivors"
    assert result.assignments == ()
    assert validate_recovery(request, result).valid


@pytest.mark.parametrize("failure", ["unknown", "invalid", "infeasible", "invalid_schedule"])
def test_secondary_failure_keeps_independently_validated_primary(replacement_request, monkeypatch, failure):
    real_run = recovery._solve_model
    calls = []

    def run(problem, model, decisions, *, time_limit_seconds):
        calls.append(time_limit_seconds)
        if len(calls) == 1:
            return real_run(problem, model, decisions, time_limit_seconds=time_limit_seconds)
        if failure == "invalid_schedule":
            bad = solve_schedule(problem)
            return bad.model_copy(update={"assignments": replacement_request.original_schedule.assignments})
        if failure == "unknown":
            return real_run(problem, model, decisions, time_limit_seconds=0)
        bad_model = cp_model.CpModel()
        if failure == "invalid":
            bad_model.new_int_var(2, 1, "bad-domain")
        else:
            bad_model.add(False)
        return real_run(problem, bad_model, {}, time_limit_seconds=time_limit_seconds)

    monkeypatch.setattr(recovery, "_solve_model", run)
    result = recovery.recover_schedule(replacement_request)
    assert len(calls) == 2
    assert result.coverage.filled_positions == 1
    assert result.coverage_proven_optimal and not result.retention_proven_optimal
    assert result.status == "feasible"
    assert result.selected_source == "coverage"
    assert validate_recovery(replacement_request, result).valid
    assert result.retention_stage.status == ("optimal" if failure == "invalid_schedule" else failure)
    assert result.retention_stage.solution_valid is not True


def test_real_feasible_primary_does_not_prove_global_coverage(replacement_request, monkeypatch):
    request = replacement_request.model_copy(update={"disruption": Disruption()})
    backend_factory = cp_model.CpSolver
    calls = 0

    def factory():
        nonlocal calls
        calls += 1
        backend = backend_factory()
        if calls == 1:
            backend.parameters.cp_model_presolve = False
            backend.parameters.stop_after_first_solution = True
            backend.parameters.search_branching = cp_model.FIXED_SEARCH
            backend.parameters.linearization_level = 0
        return backend

    real_build = recovery._build_model

    def build(problem):
        model, decisions = real_build(problem)
        model.add_decision_strategy(list(decisions.values()), cp_model.CHOOSE_FIRST, cp_model.SELECT_MIN_VALUE)
        return model, decisions

    monkeypatch.setattr(recovery, "_build_model", build)
    monkeypatch.setattr(cp_model, "CpSolver", factory)
    result = recovery.recover_schedule(request)
    assert result.coverage_stage.status == "feasible"
    assert result.coverage_stage.filled_positions == 0
    assert result.coverage.filled_positions == 1  # Keep a better known survivor schedule.
    assert len(result.changes.retained) == 1
    assert not result.coverage_proven_optimal
    assert result.retention_stage.status == "optimal"
    assert result.retention_proven_optimal  # Only conditional on this achieved coverage.
    assert result.status == "feasible"
    assert validate_recovery(request, result).valid


def test_unknown_primary_keeps_survivors(replacement_request, monkeypatch):
    request = replacement_request.model_copy(update={"disruption": Disruption()})
    real_run = recovery._solve_model

    def run(*args, **kwargs):
        return real_run(*args, time_limit_seconds=0)

    monkeypatch.setattr(recovery, "_solve_model", run)
    result = recovery.recover_schedule(request)
    assert result.coverage_stage.status == "unknown"
    assert result.retention_stage.status is None
    assert result.assignments == request.original_schedule.assignments
    assert not result.coverage_proven_optimal and not result.retention_proven_optimal
    assert result.selected_source == "original_survivors"
    assert validate_recovery(request, result).valid


def test_real_feasible_secondary_does_not_prove_retention(replacement_request, monkeypatch):
    data = replacement_request.model_dump(mode="json")
    for worker_id in ("worker-c", "worker-d"):
        data["original_problem"]["workers"].append({
            **data["original_problem"]["workers"][1], "id": worker_id})
    data["original_problem"]["shifts"].append({**data["original_problem"]["shifts"][0], "id": "second"})
    data["original_schedule"]["assignments"].append({"worker_id": "worker-b", "shift_id": "second"})
    request = RecoveryRequest.model_validate(data)
    backend_factory = cp_model.CpSolver
    calls = 0

    def factory():
        nonlocal calls
        calls += 1
        backend = backend_factory()
        backend.parameters.cp_model_presolve = False
        backend.parameters.search_branching = cp_model.FIXED_SEARCH
        backend.parameters.linearization_level = 0
        if calls == 2:
            backend.parameters.stop_after_first_solution = True
        return backend

    real_build = recovery._build_model

    def build(problem):
        model, decisions = real_build(problem)
        model.add_decision_strategy(list(decisions.values()), cp_model.CHOOSE_FIRST, cp_model.SELECT_MIN_VALUE)
        return model, decisions

    monkeypatch.setattr(recovery, "_build_model", build)
    monkeypatch.setattr(cp_model, "CpSolver", factory)
    result = recovery.recover_schedule(request)
    assert result.coverage_stage.status == "optimal"
    assert result.retention_stage.status == "feasible"
    assert result.coverage_proven_optimal and not result.retention_proven_optimal
    assert result.status == "feasible"
    assert result.coverage.filled_positions == 2
    assert len(result.changes.retained) == 0
    assert validate_recovery(request, result).valid


def test_budget_rolls_unused_primary_time_into_secondary(replacement_request, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(recovery, "perf_counter", lambda: clock[0])
    real_run = recovery._solve_model
    limits = []

    def run(*args, time_limit_seconds):
        limits.append(time_limit_seconds)
        result = real_run(*args, time_limit_seconds=time_limit_seconds)
        clock[0] += 2.0
        return result

    monkeypatch.setattr(recovery, "_solve_model", run)
    result = recovery.recover_schedule(replacement_request)
    assert limits == [5.0, 8.0]
    assert result.duration_seconds == 4.0


def test_no_secondary_run_after_budget_exhausted(replacement_request, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(recovery, "perf_counter", lambda: clock[0])
    real_run = recovery._solve_model

    def run(*args, **kwargs):
        result = real_run(*args, **kwargs)
        clock[0] = 10.0
        return result

    monkeypatch.setattr(recovery, "_solve_model", run)
    result = recovery.recover_schedule(replacement_request)
    assert result.coverage_proven_optimal and not result.retention_proven_optimal
    assert result.retention_stage.status is None
    assert result.coverage.filled_positions == 1


def exhaustive_recovery(problem, original):
    """Independent enumeration of every worker/shift pair, including ineligible pairs."""
    pairs = list(product(problem.workers, problem.shifts))
    original_pairs = {(item.worker_id, item.shift_id) for item in original}
    best = (0, 0)
    for mask in product((False, True), repeat=len(pairs)):
        chosen = [pair for pair, selected in zip(pairs, mask) if selected]
        ids = {(worker.id, shift.id) for worker, shift in chosen}
        score = len(chosen), len(ids & original_pairs)
        if score <= best:
            continue
        if any(not shift.required_skills <= worker.skills or not any(
            window.start <= shift.start and shift.end <= window.end for window in worker.availability
        ) for worker, shift in chosen):
            continue
        if any(sum(duty.id == shift.id for _, duty in chosen) > shift.required_workers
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
            best = score
    return best


@pytest.mark.parametrize("seed", range(30))
def test_recovery_matches_exhaustive_lexicographic_optimum(seed):
    rng = Random(seed)
    origin = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
    workers = [{"id": f"worker-{i}", "skills": ["x"] if rng.randrange(2) else [],
                "max_working_minutes": rng.choice([30, 60, 120]),
                "availability": [{"start": origin, "end": origin + timedelta(hours=4)}]}
               for i in range(rng.randint(1, 3))]
    shifts = []
    for i in range(rng.randint(1, 3)):
        start = origin + timedelta(minutes=rng.choice([0, 30, 90]))
        shifts.append({"id": f"shift-{i}", "start": start,
                       "end": start + timedelta(minutes=rng.choice([30, 60, 120])),
                       "required_workers": rng.choice([1, 2]),
                       "required_skills": ["x"] if rng.randrange(2) else []})
    problem = SchedulingProblem(workers=workers, shifts=shifts)
    original = greedy_schedule(problem)
    disruption = Disruption(absences=[{"worker_id": worker["id"],
        "start": origin + timedelta(minutes=rng.choice([0, 60, 180])),
        "end": origin + timedelta(hours=4)} for worker in workers if rng.randrange(2)])
    request = RecoveryRequest(original_problem=problem, original_schedule=OriginalSchedule(assignments=original),
                              disruption=disruption)
    disrupted = apply_disruption(problem, disruption)
    expected = exhaustive_recovery(disrupted, original)
    checked(request, *expected)
