import pytest

from shift_solver.models import Assignment, Coverage
from shift_solver.recovery import recover_schedule
from shift_solver.recovery_validation import validate_recovery


@pytest.mark.parametrize("field", [
    "retained", "removed", "added", "directly_lost", "displaced", "affected_workers", "retention_fraction",
])
def test_corrupt_metrics_are_rejected(replacement_request, field):
    result = recover_schedule(replacement_request)
    value = ((Assignment(worker_id="worker-b", shift_id="morning"),)
             if field in ("retained", "displaced") else () if field != "retention_fraction" else 1)
    changes = result.changes.model_copy(update={field: value})
    report = validate_recovery(replacement_request, result.model_copy(update={"changes": changes}))
    assert not report.valid


@pytest.mark.parametrize("field", ["coverage", "original_coverage", "shortages"])
def test_corrupt_coverage_is_rejected(replacement_request, field):
    result = recover_schedule(replacement_request)
    wrong = Coverage(required_positions=1, filled_positions=0, uncovered_positions=1)
    value = wrong
    if field == "shortages":
        from shift_solver.models import Shortage
        value = (Shortage(shift_id="morning", uncovered_positions=1),)
    report = validate_recovery(replacement_request, result.model_copy(update={field: value}))
    assert not report.valid


def test_absence_enforcement_is_checked_independently_of_transformation(replacement_request):
    result = recover_schedule(replacement_request)
    # Both an incorrect problem transformation and assignment could fool a check
    # that only validates the schedule against the supplied changed problem.
    corrupt = result.model_copy(update={"disrupted_problem": replacement_request.original_problem,
                                        "assignments": replacement_request.original_schedule.assignments})
    report = validate_recovery(replacement_request, corrupt)
    assert not report.valid
    assert any("availability mismatch" in error for error in report.errors)


def test_revised_absent_assignment_rejected(replacement_request):
    result = recover_schedule(replacement_request)
    corrupt = result.model_copy(update={"assignments": replacement_request.original_schedule.assignments})
    assert not validate_recovery(replacement_request, corrupt).valid


def test_original_invalidity_and_input_snapshot_are_checked(replacement_request):
    result = recover_schedule(replacement_request)
    original = replacement_request.original_schedule.model_copy(update={"assignments": (
        Assignment(worker_id="unknown", shift_id="morning"),)})
    changed_request = replacement_request.model_copy(update={"original_schedule": original})
    report = validate_recovery(changed_request, result, input_snapshot=replacement_request)
    assert not report.valid
    assert "recovery input changed" in report.errors
    assert any("unknown worker" in error for error in report.errors)


def test_inconsistent_proof_flags_are_rejected(replacement_request):
    result = recover_schedule(replacement_request)
    stage = result.coverage_stage.model_copy(update={"status": "feasible"})
    report = validate_recovery(replacement_request, result.model_copy(update={"coverage_stage": stage}))
    assert not report.valid
    assert any("coverage proof" in error for error in report.errors)


@pytest.mark.parametrize("change", [
    {"skills": frozenset()}, {"max_working_minutes": 600}, {"id": "unknown"},
])
def test_disruption_cannot_change_worker_metadata(replacement_request, change):
    result = recover_schedule(replacement_request)
    workers = list(result.disrupted_problem.workers)
    workers[1] = workers[1].model_copy(update=change)
    changed = result.disrupted_problem.model_copy(update={"workers": tuple(workers)})
    assert not validate_recovery(replacement_request, result.model_copy(update={"disrupted_problem": changed})).valid
