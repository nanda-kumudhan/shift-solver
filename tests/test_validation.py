from copy import deepcopy

import pytest

from shift_solver.baseline import greedy_schedule
from shift_solver.models import Assignment, Coverage, SchedulingProblem, SchedulingResult, Shortage
from shift_solver.validation import validate_result, validate_schedule


def assignment(worker="worker-a", shift="morning"):
    return Assignment(worker_id=worker, shift_id=shift)


def test_valid_schedule_and_empty_schedule(problem):
    report = validate_schedule(problem, [assignment()])
    assert report.valid
    assert report.coverage.filled_positions == 1
    assert report.shortages == ()
    empty = validate_schedule(problem, [])
    assert empty.valid
    assert empty.coverage.filled_positions == 0
    assert empty.shortages == (Shortage(shift_id="morning", uncovered_positions=1),)


@pytest.mark.parametrize("assignments,error", [
    ([assignment(worker="missing")], "unknown worker"),
    ([assignment(shift="missing")], "unknown shift"),
    ([assignment(), assignment()], "duplicate assignment"),
])
def test_bad_references_and_duplicates(problem, assignments, error):
    report = validate_schedule(problem, assignments)
    assert not report.valid
    assert any(error in item for item in report.errors)
    assert report.coverage is None


@pytest.mark.parametrize("change,error", [
    ({"skills": []}, "unqualified"),
    ({"availability": []}, "unavailable"),
    ({"availability": [{"start": "2026-12-01T10:00Z", "end": "2026-12-01T18:00Z"}]}, "unavailable"),
    ({"availability": [{"start": "2026-12-01T08:00Z", "end": "2026-12-01T12:00Z"}]}, "unavailable"),
    ({"max_working_minutes": 239}, "working-minute limit"),
])
def test_worker_constraints(problem_data, change, error):
    problem_data["workers"][0].update(change)
    report = validate_schedule(SchedulingProblem.model_validate(problem_data), [assignment()])
    assert not report.valid
    assert any(error in item for item in report.errors)


def test_overstaffing(problem_data):
    second = deepcopy(problem_data["workers"][0])
    second["id"] = "worker-b"
    problem_data["workers"].append(second)
    report = validate_schedule(SchedulingProblem.model_validate(problem_data),
                               [assignment(), assignment(worker="worker-b")])
    assert not report.valid
    assert "overstaffed shift: morning" in report.errors


@pytest.mark.parametrize("start,end,valid", [
    ("12:00", "14:00", False), ("10:00", "11:00", False), ("13:00", "14:00", True),
])
def test_overlap_and_touching_boundaries(problem_data, start, end, valid):
    second = deepcopy(problem_data["shifts"][0])
    second.update(id="later", start=f"2026-12-01T{start}Z", end=f"2026-12-01T{end}Z")
    problem_data["shifts"].append(second)
    problem = SchedulingProblem.model_validate(problem_data)
    report = validate_schedule(problem, [assignment(), assignment(shift="later")])
    assert report.valid == valid
    if not valid:
        assert any("overlapping" in item for item in report.errors)


def test_cumulative_work_limit(problem_data):
    later = deepcopy(problem_data["shifts"][0])
    later.update(id="later", start="2026-12-01T13:00Z", end="2026-12-01T18:00Z")
    problem_data["shifts"].append(later)
    report = validate_schedule(SchedulingProblem.model_validate(problem_data),
                               [assignment(), assignment(shift="later")])
    assert report.errors == ("working-minute limit exceeded: worker-a",)


def test_reported_coverage_and_shortages_are_verified(problem):
    result = SchedulingResult(status="optimal", time_limit_seconds=5, solve_duration_seconds=0.01,
                              assignments=[], shortages=[], coverage=Coverage(
                                  required_positions=1, filled_positions=1, uncovered_positions=0))
    report = validate_result(problem, result)
    assert not report.valid
    assert len(report.errors) == 2
    assert report.coverage.uncovered_positions == 1


def test_shortage_duplicates_are_rejected(problem):
    shortage = Shortage(shift_id="morning", uncovered_positions=1)
    result = SchedulingResult(status="feasible", time_limit_seconds=5, solve_duration_seconds=0.01,
                              assignments=[], shortages=[shortage, shortage], coverage=Coverage(
                                  required_positions=1, filled_positions=0, uncovered_positions=1))
    assert not validate_result(problem, result).valid


def test_greedy_baseline_is_valid_but_not_guaranteed_optimal(problem_data):
    # The flexible worker is consumed by a shift the general worker could cover.
    problem_data["workers"][0]["max_working_minutes"] = 240
    second = deepcopy(problem_data["workers"][0])
    second.update(id="worker-b", skills=[])
    problem_data["workers"].append(second)
    later = deepcopy(problem_data["shifts"][0])
    later.update(id="specialist", start="2026-12-01T13:00Z", end="2026-12-01T17:00Z")
    problem_data["shifts"][0]["required_skills"] = []
    problem_data["shifts"].append(later)
    problem = SchedulingProblem.model_validate(problem_data)
    greedy = greedy_schedule(problem)
    assert len(greedy) == 1
    assert validate_schedule(problem, greedy).valid
    manual = [assignment(worker="worker-b"), assignment(shift="specialist")]
    assert validate_schedule(problem, manual).valid
    assert len(manual) == 2


def test_multiple_positions_and_shortage_totals(problem_data):
    problem_data["shifts"][0]["required_workers"] = 3
    problem = SchedulingProblem.model_validate(problem_data)
    report = validate_schedule(problem, greedy_schedule(problem))
    assert report.valid
    assert report.coverage == Coverage(required_positions=3, filled_positions=1, uncovered_positions=2)
    assert report.shortages == (Shortage(shift_id="morning", uncovered_positions=2),)
