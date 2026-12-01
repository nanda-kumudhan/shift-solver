import asyncio
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from shift_solver.api import application
from shift_solver.api.application import create_app
from shift_solver.api.config import ApiSettings
from shift_solver.db_models import PlanningPeriodRow, ScheduleVersionRow
from shift_solver.persistence import update_problem
from shift_solver.models import Assignment, SchedulingProblem

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
async def client(db_engine, asgi_client):
    async with asgi_client(create_app(engine=db_engine)) as client:
        yield client


async def create(client, problem):
    response = await client.post("/planning-periods", json={"name": "fictional API period", "problem": problem.model_dump(mode="json")})
    assert response.status_code == 201, response.text
    return response.json()


async def proposal(client, period):
    response = await client.post(f"/planning-periods/{period['id']}/schedule-proposals",
                                 json={"expected_input_revision": period["input_revision"]})
    assert response.status_code == 201, response.text
    return response.json()


async def approve(client, version):
    return await client.post(f"/schedule-versions/{version['id']}/approval", json={
        "expected_input_revision": version["input_revision"],
        "expected_approval_revision": version["base_approval_revision"]})


async def disruption_and_recovery(client, source, *, reduction=False, time_limit=10):
    assignment = source["result"]["assignments"][0]
    shift = next(item for item in source["problem"]["shifts"] if item["id"] == assignment["shift_id"])
    disruption = ({"availability_reductions": [{"worker_id": assignment["worker_id"], "availability": []}]}
                  if reduction else {"absences": [{"worker_id": assignment["worker_id"],
                                                   "start": shift["start"], "end": shift["end"]}]})
    response = await client.post(f"/schedule-versions/{source['id']}/disruptions", json={
        "expected_input_revision": source["input_revision"], "expected_approval_revision": source["base_approval_revision"] + 1,
        "disruption": disruption})
    assert response.status_code == 201, response.text
    saved = response.json()
    assert (await client.get(f"/disruptions/{saved['id']}")).json() == saved
    response = await client.post(f"/disruptions/{saved['id']}/recovery-proposals", json={
        "expected_input_revision": source["input_revision"], "time_limit_seconds": time_limit})
    assert response.status_code == 201, response.text
    return response.json()


async def test_complete_api_workflow_and_history(client, replacement_request):
    period = await create(client, replacement_request.original_problem)
    assert period["input_revision"] == period["approval_revision"] == 0
    assert (await client.get(f"/planning-periods/{period['id']}")).json() == period
    assert (await client.get("/planning-periods")).json() == [{key: value for key, value in period.items() if key != "problem"}]
    assert (await client.get("/ready")).status_code == 200
    assert (await client.get(f"/planning-periods/{period['id']}/active-schedule")).json() is None
    initial = await proposal(client, period)
    from datetime import datetime
    assert datetime.fromisoformat(initial["created_at"]).utcoffset().total_seconds() == 0
    assert initial["kind"] == "initial" and initial["approval_status"] == "proposal"
    assert initial["result"]["status"] == "optimal"
    assert (await approve(client, initial)).status_code == 200
    recovery = await disruption_and_recovery(client, initial)
    assert recovery["kind"] == "recovery" and recovery["source_version_id"] == initial["id"]
    assert recovery["result"]["coverage"]["filled_positions"] == 1
    assert len(recovery["result"]["changes"]["removed"]) == len(recovery["result"]["changes"]["added"]) == 1
    assert recovery["result"]["coverage_proven_optimal"] and recovery["result"]["retention_proven_optimal"]
    assert (await client.get(f"/planning-periods/{period['id']}/active-schedule")).json()["id"] == initial["id"]
    stale = await disruption_and_recovery(client, initial)
    assert (await approve(client, recovery)).status_code == 200
    response = await approve(client, stale)
    assert response.status_code == 409 and response.json()["error"]["code"] == "stale_proposal"
    history = (await client.get(f"/planning-periods/{period['id']}/versions")).json()
    assert len(history) == 3 and sum(item["active"] for item in history) == 1
    assert history[0]["problem"] == initial["problem"] and history[0]["result"] == initial["result"]
    assert history[0]["created_at"] == initial["created_at"]
    assert history[0]["approval_status"] == "historical"


async def test_partial_coverage_is_success_and_unknown_is_unapprovable(client, problem):
    data = problem.model_dump(mode="json")
    data["shifts"][0]["required_workers"] = 2
    period = await create(client, SchedulingProblem.model_validate(data))
    version = await proposal(client, period)
    assert version["result"]["coverage"]["uncovered_positions"] == 1
    assert (await approve(client, version)).status_code == 200
    response = await client.post(f"/planning-periods/{period['id']}/schedule-proposals",
                                 json={"expected_input_revision": 0, "time_limit_seconds": 0})
    assert response.status_code == 201
    unknown = response.json()
    assert unknown["result"]["status"] == "unknown" and unknown["result"]["coverage"] is None
    assert (await approve(client, unknown)).status_code == 409


@pytest.mark.parametrize("reduction,limit", [(True, 10), (False, 0)])
async def test_reduction_and_feasible_only_recovery(client, replacement_request, reduction, limit):
    period = await create(client, replacement_request.original_problem)
    source = await proposal(client, period)
    assert (await approve(client, source)).status_code == 200
    recovered = await disruption_and_recovery(client, source, reduction=reduction, time_limit=limit)
    assert recovered["result"]["status"] == ("feasible" if limit == 0 else "optimal")
    assert recovered["result"]["coverage_proven_optimal"] == (limit != 0)


async def test_input_edits_are_revision_protected_and_history_is_immutable(client, replacement_request):
    problem = replacement_request.original_problem
    period = await create(client, problem)
    version = await proposal(client, period)
    changed = problem.model_dump(mode="json")
    changed["workers"] = []
    response = await client.put(f"/planning-periods/{period['id']}/inputs", json={"expected_input_revision": 0, "problem": changed})
    assert response.status_code == 200 and response.json()["input_revision"] == 1
    conflict = await client.put(f"/planning-periods/{period['id']}/inputs", json={"expected_input_revision": 0, "problem": changed})
    assert conflict.status_code == 409
    assert (await approve(client, version)).status_code == 409
    historic = (await client.get(f"/schedule-versions/{version['id']}")).json()
    assert historic["problem"] == version["problem"] and historic["result"] == version["result"]


@pytest.mark.parametrize("bad", ["interval", "worker", "expansion"])
async def test_invalid_disruptions(client, problem, bad):
    period = await create(client, problem)
    source = await proposal(client, period)
    await approve(client, source)
    disruption = {"absences": [{"worker_id": "missing" if bad == "worker" else "worker-a",
                    "start": "2026-12-01T09:00Z", "end": "2026-12-01T08:00Z" if bad == "interval" else "2026-12-01T10:00Z"}]}
    if bad == "expansion":
        disruption = {"availability_reductions": [{"worker_id": "worker-a", "availability": [
            {"start": "2026-12-01T00:00Z", "end": "2026-12-02T00:00Z"}]}]}
    response = await client.post(f"/schedule-versions/{source['id']}/disruptions", json={
        "expected_input_revision": 0, "expected_approval_revision": 1, "disruption": disruption})
    assert response.status_code == 422


@pytest.mark.parametrize("problem_change", ["duplicate", "interval", "staffing"])
async def test_invalid_planning_inputs(client, problem, problem_change):
    data = problem.model_dump(mode="json")
    if problem_change == "duplicate":
        data["workers"].append(data["workers"][0])
    elif problem_change == "interval":
        data["shifts"][0]["end"] = data["shifts"][0]["start"]
    else:
        data["shifts"][0]["required_workers"] = 0
    response = await client.post("/planning-periods", json={"name": "invalid", "problem": data})
    assert response.status_code == 422 and response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize("path", ["/planning-periods/{id}", "/schedule-versions/{id}", "/disruptions/{id}"])
async def test_unknown_resources(client, path):
    response = await client.get(path.format(id=uuid4()))
    assert response.status_code == 404


async def test_concurrent_http_approvals(client, problem):
    period = await create(client, problem)
    first, second = await proposal(client, period), await proposal(client, period)
    responses = await asyncio.gather(approve(client, first), approve(client, second))
    assert sorted(response.status_code for response in responses) == [200, 409]
    history = (await client.get(f"/planning-periods/{period['id']}/versions")).json()
    assert sum(version["active"] for version in history) == 1


async def test_no_transaction_during_solve_and_aba_changes_reject_result(client, db_engine, problem, monkeypatch):
    period = await create(client, problem)
    real_solve = application.solve_schedule

    def solve(inputs, **kwargs):
        assert db_engine.pool.checkedout() == 0
        from uuid import UUID
        with Session(db_engine) as session, session.begin():
            update_problem(session, UUID(period["id"]), SchedulingProblem(workers=[], shifts=[]), expected_input_revision=0)
            update_problem(session, UUID(period["id"]), inputs, expected_input_revision=1)
        return real_solve(inputs, **kwargs)

    monkeypatch.setattr(application, "solve_schedule", solve)
    response = await client.post(f"/planning-periods/{period['id']}/schedule-proposals", json={"expected_input_revision": 0})
    assert response.status_code == 409
    assert (await client.get(f"/planning-periods/{period['id']}/versions")).json() == []


@pytest.mark.parametrize("failure", [RuntimeError, KeyError])
async def test_solver_failure_is_safe_and_does_not_persist(client, db_engine, problem, monkeypatch, failure):
    period = await create(client, problem)
    def fail(*args, **kwargs):
        raise failure("private_password SELECT secret")
    monkeypatch.setattr(application, "solve_schedule", fail)
    response = await client.post(f"/planning-periods/{period['id']}/schedule-proposals", json={"expected_input_revision": 0},
                                 headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 500
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "private_password" not in response.text and "SELECT" not in response.text
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(ScheduleVersionRow)) == 0


async def test_actual_database_writes_roll_back_on_failure(client, db_engine, problem, monkeypatch):
    real_save = application.persistence.save_problem
    def fail(session, inputs, **kwargs):
        real_save(session, inputs, **kwargs)
        raise RuntimeError("failure after real database writes")
    monkeypatch.setattr(application.persistence, "save_problem", fail)
    response = await client.post("/planning-periods", json={"name": "rollback", "problem": problem.model_dump(mode="json")})
    assert response.status_code == 500
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(PlanningPeriodRow)) == 0


async def test_request_solve_and_concurrency_limits(asgi_client, db_engine, replacement_request):
    settings = ApiSettings(max_workers=1, default_solve_seconds=1, max_solve_seconds=1, max_concurrent_solves=1)
    app = create_app(engine=db_engine, settings=settings)
    async with asgi_client(app) as client:
        response = await client.post("/planning-periods", json={"name": "large", "problem": replacement_request.original_problem.model_dump(mode="json")})
        assert response.status_code == 422
        small = SchedulingProblem(workers=[], shifts=[])
        period = await create(client, small)
        response = await client.post(f"/planning-periods/{period['id']}/schedule-proposals", json={"expected_input_revision": 0, "time_limit_seconds": 2})
        assert response.status_code == 422
        assert app.state.solve_slots.acquire(blocking=False)
        try:
            response = await client.post(f"/planning-periods/{period['id']}/schedule-proposals", json={"expected_input_revision": 0})
            assert response.status_code == 503 and response.json()["error"]["code"] == "solver_busy"
        finally:
            app.state.solve_slots.release()


async def test_blocked_solver_does_not_block_event_loop(client, problem, monkeypatch):
    period = await create(client, problem)
    entered, release = Event(), Event()
    real_solve = application.solve_schedule
    def solve(*args, **kwargs):
        entered.set()
        if not release.wait(timeout=10):
            raise RuntimeError("test did not release solver")
        return real_solve(*args, **kwargs)
    monkeypatch.setattr(application, "solve_schedule", solve)
    solving = asyncio.create_task(client.post(f"/planning-periods/{period['id']}/schedule-proposals", json={"expected_input_revision": 0}))
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        assert (await asyncio.wait_for(client.get("/health"), timeout=5)).status_code == 200
    finally:
        release.set()
    assert (await solving).status_code == 201


async def test_invalid_solver_output_is_not_persisted(client, problem, monkeypatch):
    period = await create(client, problem)
    real_solve = application.solve_schedule
    def invalid(*args, **kwargs):
        result = real_solve(*args, **kwargs)
        return result.model_copy(update={"assignments": (Assignment(worker_id="missing", shift_id="morning"),)})
    monkeypatch.setattr(application, "solve_schedule", invalid)
    response = await client.post(f"/planning-periods/{period['id']}/schedule-proposals", json={"expected_input_revision": 0})
    assert response.status_code == 500 and response.json()["error"]["code"] == "invalid_solver_result"
    assert (await client.get(f"/planning-periods/{period['id']}/versions")).json() == []


async def test_failed_recovery_does_not_persist_a_proposal(client, problem, monkeypatch):
    period = await create(client, problem)
    source = await proposal(client, period)
    await approve(client, source)
    response = await client.post(f"/schedule-versions/{source['id']}/disruptions", json={
        "expected_input_revision": 0, "expected_approval_revision": 1, "disruption": {}})
    def fail(*args):
        raise RuntimeError("recovery failed")
    monkeypatch.setattr(application, "recover_schedule", fail)
    response = await client.post(f"/disruptions/{response.json()['id']}/recovery-proposals", json={"expected_input_revision": 0})
    assert response.status_code == 500
    assert len((await client.get(f"/planning-periods/{period['id']}/versions")).json()) == 1


async def test_database_requires_migrations(asgi_client, postgres_url):
    from shift_solver.database import database_engine
    engine = database_engine(postgres_url)
    try:
        async with asgi_client(create_app(engine=engine)) as client:
            assert (await client.get("/health")).status_code == 200
            assert (await client.get("/ready")).status_code == 503
    finally:
        engine.dispose()


async def test_recovery_input_change_during_solve_is_rejected(client, db_engine, replacement_request, monkeypatch):
    period = await create(client, replacement_request.original_problem)
    source = await proposal(client, period)
    await approve(client, source)
    response = await client.post(f"/schedule-versions/{source['id']}/disruptions", json={
        "expected_input_revision": 0, "expected_approval_revision": 1, "disruption": {}})
    real_recover = application.recover_schedule
    def recover(request):
        assert db_engine.pool.checkedout() == 0
        from uuid import UUID
        with Session(db_engine) as session, session.begin():
            update_problem(session, UUID(period["id"]), request.original_problem, expected_input_revision=0)
        return real_recover(request)
    monkeypatch.setattr(application, "recover_schedule", recover)
    response = await client.post(f"/disruptions/{response.json()['id']}/recovery-proposals", json={"expected_input_revision": 0})
    assert response.status_code == 409
    assert (await client.get(f"/planning-periods/{period['id']}/active-schedule")).json()["id"] == source["id"]
    assert len((await client.get(f"/planning-periods/{period['id']}/versions")).json()) == 1
