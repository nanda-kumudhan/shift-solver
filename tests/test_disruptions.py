from copy import deepcopy

import pytest
from pydantic import ValidationError

from shift_solver.disruptions import apply_disruption
from shift_solver.models import Assignment
from shift_solver.recovery_models import Disruption, OriginalSchedule, RecoveryConfig, RecoveryRequest


def absence(start="09:00", end="13:00", worker="worker-a"):
    return {"worker_id": worker, "start": f"2026-12-01T{start}Z", "end": f"2026-12-01T{end}Z"}


def request(problem, disruption=None, assignments=None):
    return RecoveryRequest(original_problem=problem, disruption=disruption or Disruption(),
                           original_schedule=OriginalSchedule(assignments=assignments if assignments is not None
                               else [Assignment(worker_id="worker-a", shift_id="morning")]))


@pytest.mark.parametrize("absences,expected", [
    ([absence("08:00", "18:00")], []),
    ([absence("10:00", "12:00")], [(8, 10), (12, 18)]),
    ([absence("10:00", "12:00"), absence("11:00", "14:00")], [(8, 10), (14, 18)]),
    ([absence("10:00", "12:00"), absence("12:00", "14:00")], [(8, 10), (14, 18)]),
    ([absence("06:00", "08:00"), absence("18:00", "20:00")], [(8, 18)]),
    ([absence("10:00", "12:00"), absence("10:00", "12:00")], [(8, 10), (12, 18)]),
])
def test_subtract_absences_without_mutation(problem, absences, expected):
    before = deepcopy(problem)
    disruption = Disruption(absences=absences)
    original_disruption = deepcopy(disruption)
    changed = apply_disruption(problem, disruption)
    assert [(window.start.hour, window.end.hour) for window in changed.workers[0].availability] == expected
    assert problem == before
    assert disruption == original_disruption
    assert changed is not problem


def test_reduction_combined_with_absence(problem):
    disruption = Disruption(absences=[absence("10:00", "12:00")], availability_reductions=[{
        "worker_id": "worker-a", "availability": [
            {"start": "2026-12-01T09:00+01:00", "end": "2026-12-01T14:00+01:00"},
        ],
    }])
    windows = apply_disruption(problem, disruption).workers[0].availability
    assert [(window.start.hour, window.end.hour) for window in windows] == [(8, 10), (12, 13)]
    empty = Disruption(availability_reductions=[{"worker_id": "worker-a", "availability": []}])
    assert apply_disruption(problem, empty).workers[0].availability == ()


@pytest.mark.parametrize("disruption", [
    {"absences": [absence(worker="unknown")]},
    {"availability_reductions": [{"worker_id": "unknown", "availability": []}]},
    {"availability_reductions": [{"worker_id": "worker-a", "availability": [
        {"start": "2026-12-01T07:00Z", "end": "2026-12-01T09:00Z"}]}]},
])
def test_unknown_workers_and_expansion_rejected(problem, disruption):
    with pytest.raises(ValueError):
        request(problem, Disruption.model_validate(disruption))
    with pytest.raises(ValueError):
        apply_disruption(problem, Disruption.model_validate(disruption))


def test_duplicate_reduction_rejected():
    reduction = {"worker_id": "worker-a", "availability": []}
    with pytest.raises(ValidationError, match="duplicate"):
        Disruption(availability_reductions=[reduction, reduction])


@pytest.mark.parametrize("start,end", [
    ("2026-12-01T10:00Z", "2026-12-01T10:00Z"),
    ("2026-12-01T11:00Z", "2026-12-01T10:00Z"),
    ("2026-12-01T09:00", "2026-12-01T10:00Z"),
    ("2026-12-01T09:00:01Z", "2026-12-01T10:00Z"),
])
def test_invalid_absence_intervals(start, end):
    with pytest.raises(ValidationError):
        Disruption(absences=[{"worker_id": "worker-a", "start": start, "end": end}])


@pytest.mark.parametrize("assignments", [
    [Assignment(worker_id="missing", shift_id="morning")],
    [Assignment(worker_id="worker-a", shift_id="morning")] * 2,
])
def test_invalid_original_schedule_rejected(problem, assignments):
    with pytest.raises(ValidationError, match="invalid original schedule"):
        request(problem, assignments=assignments)


@pytest.mark.parametrize("configuration", [
    {"time_limit_seconds": -1}, {"time_limit_seconds": float("inf")},
    {"time_limit_seconds": float("nan")}, {"time_limit_seconds": True},
    {"coverage_time_fraction": 0}, {"coverage_time_fraction": 1.1},
    {"coverage_time_fraction": float("nan")},
])
def test_invalid_recovery_configuration(configuration):
    with pytest.raises(ValidationError):
        RecoveryConfig(**configuration)
