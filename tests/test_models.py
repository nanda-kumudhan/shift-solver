from copy import deepcopy
from datetime import timezone

import pytest
from pydantic import ValidationError

from shift_solver.models import Coverage, Interval, SchedulingProblem


@pytest.mark.parametrize("start,end", [
    ("2026-12-01T09:00Z", "2026-12-01T09:00Z"),
    ("2026-12-01T10:00Z", "2026-12-01T09:00Z"),
    ("2026-12-01T09:00", "2026-12-01T10:00Z"),
    ("2026-12-01T09:00:01Z", "2026-12-01T10:00Z"),
    ("2026-12-01T09:00:00.1Z", "2026-12-01T10:00Z"),
    (1796115600, "2026-12-01T10:00Z"),
])
def test_invalid_intervals(start, end):
    with pytest.raises(ValidationError):
        Interval(start=start, end=end)


def test_offsets_normalise_to_utc():
    interval = Interval(start="2026-12-01T23:30+01:00", end="2026-12-02T01:00+01:00")
    assert interval.start.tzinfo == timezone.utc
    assert interval.start.hour == 22
    assert interval.duration_minutes == 90


@pytest.mark.parametrize("start,end", [
    ("0001-01-01T00:00+01:00", "0001-01-01T02:00+01:00"),
    ("9999-12-31T22:00-01:00", "9999-12-31T23:00-01:00"),
])
def test_utc_normalisation_outside_datetime_range_is_a_validation_error(start, end):
    with pytest.raises(ValidationError, match="UTC"):
        Interval(start=start, end=end)


@pytest.mark.parametrize("collection", ["workers", "shifts"])
def test_duplicate_identifiers(problem_data, collection):
    problem_data[collection].append(deepcopy(problem_data[collection][0]))
    with pytest.raises(ValidationError, match="duplicate"):
        SchedulingProblem.model_validate(problem_data)


@pytest.mark.parametrize("count", [0, -1, 1.5, True, "2"])
def test_invalid_staffing(problem_data, count):
    problem_data["shifts"][0]["required_workers"] = count
    with pytest.raises(ValidationError):
        SchedulingProblem.model_validate(problem_data)


@pytest.mark.parametrize("minutes", [-1, 1.5, True, "60", 2**63])
def test_invalid_work_limits(problem_data, minutes):
    problem_data["workers"][0]["max_working_minutes"] = minutes
    with pytest.raises(ValidationError):
        SchedulingProblem.model_validate(problem_data)


def test_availability_is_merged(problem_data):
    problem_data["workers"][0]["availability"] = [
        {"start": "2026-12-01T12:00Z", "end": "2026-12-01T18:00Z"},
        {"start": "2026-12-01T08:00Z", "end": "2026-12-01T12:00Z"},
        {"start": "2026-12-01T10:00Z", "end": "2026-12-01T13:00Z"},
    ]
    worker = SchedulingProblem.model_validate(problem_data).workers[0]
    assert len(worker.availability) == 1
    assert worker.availability[0].duration_minutes == 600


def test_empty_problem_and_coverage():
    assert SchedulingProblem(workers=[], shifts=[]).workers == ()
    assert Coverage(required_positions=0, filled_positions=0, uncovered_positions=0).fraction == 1
    with pytest.raises(ValidationError):
        Coverage(required_positions=2, filled_positions=1, uncovered_positions=0)


def test_identifiers_and_unknown_fields(problem_data):
    problem_data["workers"][0]["id"] = " "
    with pytest.raises(ValidationError):
        SchedulingProblem.model_validate(problem_data)
    problem_data["workers"][0]["id"] = "worker-a"
    problem_data["shifts"][0]["required_worker"] = 2
    with pytest.raises(ValidationError, match="Extra inputs"):
        SchedulingProblem.model_validate(problem_data)


def test_json_skills_are_stable_across_process_hash_seeds():
    import json
    import os
    import subprocess
    import sys

    code = '''from shift_solver.models import Worker, Shift
import json
worker = Worker(id="fictional", skills=["washroom", "floor", "waste"], max_working_minutes=60)
shift = Shift(id="fictional", required_skills=["washroom", "floor", "waste"], required_workers=1,
              start="2026-12-07T09:00Z", end="2026-12-07T10:00Z")
print(json.dumps([worker.model_dump(mode="json")["skills"], shift.model_dump(mode="json")["required_skills"]]))
'''
    for seed in ("1", "2", "41"):
        output = subprocess.check_output([sys.executable, "-c", code], env={**os.environ, "PYTHONHASHSEED": seed}, text=True)
        assert json.loads(output) == [["floor", "washroom", "waste"]] * 2
