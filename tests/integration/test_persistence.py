from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import func, insert, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from shift_solver.db_models import AssignmentRow, PlanningPeriodRow, ScheduleVersionRow, WorkerRow
from shift_solver import persistence
from shift_solver.models import Assignment, Worker
from shift_solver.persistence import (
    StaleProposalError, approve_proposal, get_active_version, get_disruption, get_problem,
    get_version, get_worker, list_versions, save_disruption, save_initial_proposal,
    save_problem, save_recovery_proposal, save_shift, save_worker,
)
from shift_solver.recovery import recover_schedule
from shift_solver.recovery_models import Disruption, OriginalSchedule, RecoveryConfig, RecoveryRequest
from shift_solver.solver import solve_schedule

pytestmark = pytest.mark.integration


@pytest.fixture
def initial(db_engine, replacement_request):
    problem = replacement_request.original_problem
    result = solve_schedule(problem)
    with Session(db_engine) as session, session.begin():
        period_id = save_problem(session, problem, name="fictional period")
        version_id = save_initial_proposal(session, period_id, problem, result)
    return period_id, version_id, problem, result


@pytest.fixture
def approved(db_engine, initial):
    with Session(db_engine) as session, session.begin():
        approve_proposal(session, initial[1])
    return initial


def recovery_proposal(engine, source_id, *, zero_budget=False):
    with Session(engine) as session:
        source = get_version(session, source_id)
    assignment = source.result.assignments[0]
    shift = next(shift for shift in source.problem.shifts if shift.id == assignment.shift_id)
    disruption = Disruption(absences=[{"worker_id": assignment.worker_id, "start": shift.start, "end": shift.end}])
    with Session(engine) as session, session.begin():
        disruption_id = save_disruption(session, source_id, disruption)
    request = RecoveryRequest(original_problem=source.problem,
                              original_schedule=OriginalSchedule(assignments=source.result.assignments),
                              disruption=disruption, config=RecoveryConfig(time_limit_seconds=0 if zero_budget else 10))
    result = recover_schedule(request)
    with Session(engine) as session, session.begin():
        version_id = save_recovery_proposal(session, source_id, disruption_id, request, result)
    return version_id, disruption_id, request, result


def test_workforce_and_problem_round_trip(db_engine, problem):
    with Session(db_engine) as session, session.begin():
        period_id = save_problem(session, problem, name="round trip")
    with Session(db_engine) as session:
        assert get_problem(session, period_id) == problem
        assert get_worker(session, period_id, "worker-a") == problem.workers[0]
        assert session.scalar(text("select pg_typeof(skills)::text from workers limit 1")) == "text[]"
        assert session.scalar(text("select extract(timezone from starts_at) from worker_availability limit 1")) == 0
    changed = Worker(id="worker-a", skills=["x", "y"], availability=problem.workers[0].availability,
                     max_working_minutes=2**63 - 1)
    with Session(db_engine) as session, session.begin():
        save_worker(session, period_id, changed)
    with Session(db_engine) as session:
        assert get_worker(session, period_id, "worker-a") == changed


def test_initial_is_only_a_proposal_and_round_trips_status(db_engine, initial):
    period_id, version_id, problem, result = initial
    with Session(db_engine) as session:
        stored = get_version(session, version_id)
        assert stored.result == result and stored.problem == problem
        assert stored.number == 1 and stored.source_version_id is None
        assert not stored.active and stored.approved_at is None
        assert get_active_version(session, period_id) is None
        assert len(list_versions(session, period_id)) == 1


def test_recovery_lineage_explicit_approval_and_history(db_engine, approved):
    period_id, source_id, problem, original_result = approved
    version_id, disruption_id, request, recovered = recovery_proposal(db_engine, source_id)
    with Session(db_engine) as session:
        assert get_active_version(session, period_id).id == source_id
        proposal = get_version(session, version_id)
        assert proposal.result == recovered and proposal.recovery_request == request
        assert proposal.source_version_id == source_id and proposal.disruption_id == disruption_id
        assert proposal.number == 2 and proposal.approved_at is None
    with Session(db_engine) as session, session.begin():
        assert approve_proposal(session, version_id).active
    with Session(db_engine) as session:
        history = list_versions(session, period_id)
        assert [version.number for version in history] == [1, 2]
        assert sum(version.active for version in history) == 1
        assert all(version.approved_at is not None for version in history)
        assert history[0].problem == problem and history[0].result == original_result
        assert history[1].result.coverage == recovered.coverage
        assert history[1].result.coverage_proven_optimal and history[1].result.retention_proven_optimal
        assert get_disruption(session, disruption_id) == request.disruption


def test_historical_snapshots_survive_current_workforce_and_shift_edits(db_engine, approved):
    period_id, version_id, problem, result = approved
    with Session(db_engine) as session, session.begin():
        for worker in problem.workers:
            save_worker(session, period_id, Worker(id=worker.id, skills=[], availability=[], max_working_minutes=0))
        changed_shift = problem.shifts[0].model_copy(update={"required_workers": 3, "required_skills": frozenset()})
        save_shift(session, period_id, changed_shift)
    with Session(db_engine) as session:
        assert get_problem(session, period_id) != problem
        old = get_version(session, version_id)
        assert old.problem == problem and old.result == result and old.active


def test_feasible_recovery_proof_flags_are_preserved(db_engine, approved):
    version_id, _, _, result = recovery_proposal(db_engine, approved[1], zero_budget=True)
    with Session(db_engine) as session:
        stored = get_version(session, version_id)
        assert stored.result == result
        assert stored.result.status == "feasible"
        assert not stored.result.coverage_proven_optimal and not stored.result.retention_proven_optimal
        assert stored.result.coverage_stage.status is None
    with Session(db_engine) as session, session.begin():
        assert approve_proposal(session, version_id).active


def test_unknown_solver_result_is_stored_but_not_approvable(db_engine, initial):
    period_id, _, problem, _ = initial
    result = solve_schedule(problem, time_limit_seconds=0)
    with Session(db_engine) as session, session.begin():
        version_id = save_initial_proposal(session, period_id, problem, result)
    with Session(db_engine) as session:
        assert get_version(session, version_id).result == result
        assert result.status == "unknown" and result.assignments is None
    with pytest.raises(ValueError, match="without a schedule"):
        with Session(db_engine) as session, session.begin():
            approve_proposal(session, version_id)


def test_stale_recovery_approval_leaves_active_and_history_unchanged(db_engine, approved):
    first, _, _, _ = recovery_proposal(db_engine, approved[1])
    stale, _, _, _ = recovery_proposal(db_engine, approved[1])
    with Session(db_engine) as session, session.begin():
        approve_proposal(session, first)
    with pytest.raises(StaleProposalError):
        with Session(db_engine) as session, session.begin():
            approve_proposal(session, stale)
    with Session(db_engine) as session:
        assert get_active_version(session, approved[0]).id == first
        assert get_version(session, stale).approved_at is None
        assert get_version(session, approved[1]).result == approved[3]
        assert session.get(PlanningPeriodRow, approved[0]).approval_revision == 2


@pytest.mark.parametrize("recovery_mode", [False, True])
def test_concurrent_approval_has_exactly_one_winner(db_engine, initial, recovery_mode):
    period_id, first, problem, result = initial
    if recovery_mode:
        with Session(db_engine) as session, session.begin():
            approve_proposal(session, first)
        first = recovery_proposal(db_engine, first)[0]
        second = recovery_proposal(db_engine, initial[1])[0]
    else:
        with Session(db_engine) as session, session.begin():
            second = save_initial_proposal(session, period_id, problem, result)
    barrier = Barrier(2)

    def approve(version_id):
        barrier.wait(timeout=10)
        try:
            with Session(db_engine) as session, session.begin():
                session.execute(text("set local lock_timeout = '5s'"))
                approve_proposal(session, version_id)
            return "approved"
        except StaleProposalError:
            return "stale"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(approve, (first, second)))
    assert sorted(outcomes) == ["approved", "stale"]
    with Session(db_engine) as session:
        assert sum(version.active for version in list_versions(session, period_id)) == 1
        assert get_active_version(session, period_id).id in (first, second)
        assert sum(get_version(session, value).approved_at is not None for value in (first, second)) == 1


def test_approval_rolls_back_timestamp_pointer_and_revision(db_engine, approved):
    version_id, _, _, _ = recovery_proposal(db_engine, approved[1])
    with pytest.raises(RuntimeError, match="abort"):
        with Session(db_engine) as session, session.begin():
            approve_proposal(session, version_id)
            raise RuntimeError("abort transaction for regression test")
    with Session(db_engine) as session:
        assert get_active_version(session, approved[0]).id == approved[1]
        assert get_version(session, version_id).approved_at is None
        assert session.get(PlanningPeriodRow, approved[0]).approval_revision == 1
    with Session(db_engine) as session, session.begin():
        assert approve_proposal(session, version_id).active


def test_persistence_failure_rolls_back_the_whole_transaction(db_engine, problem):
    with pytest.raises(IntegrityError):
        with Session(db_engine) as session, session.begin():
            period_id = save_problem(session, problem, name="must roll back")
            save_initial_proposal(session, period_id, problem, solve_schedule(problem))
            session.add(WorkerRow(period_id=period_id, id="bad", position=10, skills=[], max_working_minutes=-1))
            session.flush()
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(PlanningPeriodRow)) == 0
        assert session.scalar(select(func.count()).select_from(ScheduleVersionRow)) == 0
        assert session.scalar(select(func.count()).select_from(AssignmentRow)) == 0


@pytest.mark.parametrize("operation", ["update_version", "delete_version", "insert_assignment", "update_assignment", "delete_assignment"])
def test_sealed_history_is_database_immutable(db_engine, approved, operation):
    version_id = approved[1]
    queries = {
        "update_version": "update schedule_versions set result_snapshot = '{}' where id=:id",
        "delete_version": "delete from schedule_versions where id=:id",
        "insert_assignment": "insert into assignments select version_id, 'other', shift_id, period_id from assignments where version_id=:id",
        "update_assignment": "update assignments set worker_id='other' where version_id=:id",
        "delete_assignment": "delete from assignments where version_id=:id",
    }
    with pytest.raises(DBAPIError, match="immutable|cannot be deleted"):
        with Session(db_engine) as session, session.begin():
            session.execute(text(queries[operation]), {"id": version_id})
    with Session(db_engine) as session:
        assert get_version(session, version_id).result == approved[3]


@pytest.mark.parametrize("bad_field", ["worker_id", "shift_id", "version_id", "period_id", "duplicate"])
def test_assignment_uniqueness_and_foreign_keys(db_engine, initial, bad_field):
    period_id, _, problem, _ = initial
    with Session(db_engine) as session, session.begin():
        draft = ScheduleVersionRow(period_id=period_id, number=2, kind="initial", base_revision=0,
                                   input_snapshot={}, result_snapshot={})
        session.add(draft)
        session.flush()
        values = {"version_id": draft.id, "period_id": period_id,
                  "worker_id": problem.workers[0].id, "shift_id": problem.shifts[0].id}
        session.execute(insert(AssignmentRow).values(**values))
        if bad_field != "duplicate":
            values[bad_field] = "missing" if bad_field.endswith("_id") and bad_field in ("worker_id", "shift_id") else uuid4()
        if bad_field == "period_id":
            values["worker_id"] = problem.workers[1].id  # Avoid an unrelated primary-key collision.
        with pytest.raises(IntegrityError) as error:
            with session.begin_nested():
                session.execute(insert(AssignmentRow).values(**values))
        assert error.value.orig.sqlstate == ("23505" if bad_field == "duplicate" else "23503")


def test_invalid_result_and_missing_references_are_rejected(db_engine, initial):
    period_id, _, problem, result = initial
    invalid = result.model_copy(update={"assignments": (Assignment(worker_id="missing", shift_id="morning"),)})
    with pytest.raises(ValueError, match="invalid initial"):
        with Session(db_engine) as session, session.begin():
            save_initial_proposal(session, period_id, problem, invalid)
    with Session(db_engine) as session:
        for call in (lambda: get_version(session, uuid4()), lambda: get_problem(session, uuid4()),
                     lambda: get_disruption(session, uuid4()), lambda: get_worker(session, period_id, "missing")):
            with pytest.raises(LookupError):
                call()
        assert len(list_versions(session, period_id)) == 1


def test_invalid_recovery_request_and_result_do_not_create_versions(db_engine, approved):
    version_id, disruption_id, request, result = recovery_proposal(db_engine, approved[1])
    wrong = result.model_copy(update={"coverage_proven_optimal": False})
    with pytest.raises(ValueError, match="invalid recovery"):
        with Session(db_engine) as session, session.begin():
            save_recovery_proposal(session, approved[1], disruption_id, request, wrong)
    different = request.model_copy(update={"original_schedule": OriginalSchedule(assignments=[])})
    with pytest.raises(ValueError, match="differs"):
        with Session(db_engine) as session, session.begin():
            save_recovery_proposal(session, approved[1], disruption_id, different, result)
    with Session(db_engine) as session:
        assert len(list_versions(session, approved[0])) == 2
        assert get_version(session, version_id).result == result


def test_disruption_unknown_worker_and_immutable_snapshot(db_engine, approved):
    with pytest.raises(ValueError, match="unknown disrupted worker"):
        with Session(db_engine) as session, session.begin():
            save_disruption(session, approved[1], Disruption(availability_reductions=[
                {"worker_id": "unknown", "availability": []}]))
    _, disruption_id, _, _ = recovery_proposal(db_engine, approved[1])
    with pytest.raises(DBAPIError, match="immutable"):
        with Session(db_engine) as session, session.begin():
            session.execute(text("update disruptions set definition_snapshot='{}' where id=:id"), {"id": disruption_id})


def test_active_pointer_requires_explicit_approval_and_correct_period(db_engine, initial):
    with pytest.raises(DBAPIError, match="explicitly approved"):
        with Session(db_engine) as session, session.begin():
            session.execute(text("update planning_periods set active_version_id=:version where id=:period"),
                            {"version": initial[1], "period": initial[0]})
    with Session(db_engine) as session, session.begin():
        approve_proposal(session, initial[1])
        other = save_problem(session, initial[2], name="another period")
    with pytest.raises(DBAPIError):
        with Session(db_engine) as session, session.begin():
            session.execute(text("update planning_periods set active_version_id=:version where id=:period"),
                            {"version": initial[1], "period": other})


def test_initial_proposal_rejects_changed_inputs_and_repeat_approval(db_engine, approved):
    with pytest.raises(ValueError, match="already approved"):
        with Session(db_engine) as session, session.begin():
            approve_proposal(session, approved[1])
    with Session(db_engine) as session, session.begin():
        save_worker(session, approved[0], Worker(id=approved[2].workers[0].id, max_working_minutes=0))
    with pytest.raises(ValueError, match="inputs differ"):
        with Session(db_engine) as session, session.begin():
            save_initial_proposal(session, approved[0], approved[2], approved[3])


def test_recovery_creation_rejects_an_inactive_source(db_engine, approved):
    version_id, disruption_id, request, result = recovery_proposal(db_engine, approved[1])
    with Session(db_engine) as session, session.begin():
        approve_proposal(session, version_id)
    with pytest.raises(StaleProposalError):
        with Session(db_engine) as session, session.begin():
            save_recovery_proposal(session, approved[1], disruption_id, request, result)
    with pytest.raises(StaleProposalError):
        with Session(db_engine) as session, session.begin():
            save_disruption(session, approved[1], request.disruption)


def test_cross_period_lineage_and_disruptions_are_rejected(db_engine, approved):
    _, disruption_id, request, result = recovery_proposal(db_engine, approved[1])
    with Session(db_engine) as session, session.begin():
        other_period = save_problem(session, approved[2], name="other")
        other_source = save_initial_proposal(session, other_period, approved[2], approved[3])
        approve_proposal(session, other_source)
        other_disruption = save_disruption(session, other_source, request.disruption)
    with pytest.raises(ValueError, match="another source"):
        with Session(db_engine) as session, session.begin():
            save_recovery_proposal(session, approved[1], other_disruption, request, result)
    with pytest.raises(IntegrityError) as error:
        with Session(db_engine) as session, session.begin():
            session.add(ScheduleVersionRow(period_id=approved[0], number=3, kind="recovery", base_revision=1,
                        source_version_id=other_source, disruption_id=disruption_id,
                        input_snapshot={}, result_snapshot={}, recovery_request_snapshot={}))
            session.flush()
    assert error.value.orig.sqlstate == "23503"


def test_history_listing_cannot_mix_two_active_versions(db_engine, approved, monkeypatch):
    next_id = recovery_proposal(db_engine, approved[1])[0]
    real_get = persistence.get_version
    outcomes = []

    def concurrent_approval():
        try:
            with Session(db_engine) as session, session.begin():
                session.execute(text("set local lock_timeout = '200ms'"))
                approve_proposal(session, next_id)
            return "approved"
        except DBAPIError as error:
            assert error.orig.sqlstate == "55P03"
            return "blocked"

    with ThreadPoolExecutor(max_workers=1) as pool:
        def interleaved_get(session, version_id):
            version = real_get(session, version_id)
            if version_id == approved[1]:
                outcomes.append(pool.submit(concurrent_approval).result(timeout=10))
            return version

        monkeypatch.setattr(persistence, "get_version", interleaved_get)
        with Session(db_engine) as session:
            history = list_versions(session, approved[0])
            assert sum(version.active for version in history) == 1
    assert outcomes == ["blocked"]
