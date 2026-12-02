"""Synchronous HTTP routes use a worker thread, with short caller-owned transactions."""

from contextlib import asynccontextmanager, contextmanager
from dataclasses import asdict
from importlib.metadata import version as package_version
import logging
import os
from threading import BoundedSemaphore
from uuid import UUID

from fastapi import FastAPI, Query
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, OperationalError, TimeoutError as DatabaseTimeout
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException

from shift_solver import persistence
from shift_solver.api.config import ApiSettings
from shift_solver.api.schemas import (
    ApprovalRequest, CreatePeriod, DisruptionResponse, ErrorBody, ErrorDetail, ErrorResponse,
    HealthResponse, InitialVersion, InputUpdate, PlanningPeriodDocument, PlanningPeriodSummary,
    RecoveryVersion, SolveRequest, SubmitDisruption, VersionResponse,
)
from shift_solver.database import database_engine
from shift_solver.db_models import DisruptionRow
from shift_solver.models import SchedulingProblem
from shift_solver.recovery import recover_schedule
from shift_solver.recovery_models import Disruption, OriginalSchedule, RecoveryConfig, RecoveryRequest
from shift_solver.solver import solve_schedule
from shift_solver.validation import validate_result
from shift_solver.recovery_validation import validate_recovery

logger = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def error_response(status: int, code: str, message: str, details=()) -> JSONResponse:
    return JSONResponse(status_code=status, content=ErrorResponse(
        error=ErrorBody(code=code, message=message, details=details)).model_dump(mode="json"))


class BodyLimitMiddleware:
    """Bound actual bytes, including chunked requests, before JSON parsing."""
    def __init__(self, app, limit: int):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > self.limit:
                return await error_response(413, "request_too_large", "Request body exceeds the configured byte limit.")(scope, receive, send)
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        delivered = False

        async def buffered_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, buffered_receive, send)


class SafeServerErrorsMiddleware:
    """Handle failures inside CORS and avoid logging exception strings containing data."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def tracked_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception as exc:
            logger.error("API request failed (%s)", type(exc).__name__)
            if started:
                raise  # A response already on the wire cannot be replaced.
            await error_response(500, "internal_error", "An unexpected server error occurred.")(scope, receive, send)


def check_problem_limits(problem: SchedulingProblem, settings: ApiSettings) -> None:
    if (len(problem.workers) > settings.max_workers or len(problem.shifts) > settings.max_shifts
            or len(problem.workers) * len(problem.shifts) > settings.max_candidate_pairs
            or sum(len(worker.availability) for worker in problem.workers) > settings.max_intervals):
        raise ApiError(422, "request_limit", "Planning problem exceeds configured size limits.")
    for item in (*problem.workers, *problem.shifts):
        skills = item.skills if hasattr(item, "skills") else item.required_skills
        if len(item.id) > 128 or len(skills) > 50 or any(len(skill) > 128 for skill in skills):
            raise ApiError(422, "request_limit", "Identifiers or skills exceed API limits.")
    if any(shift.required_workers > 1000 for shift in problem.shifts):
        raise ApiError(422, "request_limit", "A shift can request at most 1000 workers through this API.")


def check_disruption_limits(disruption: Disruption, settings: ApiSettings) -> None:
    intervals = len(disruption.absences) + sum(len(item.availability) for item in disruption.availability_reductions)
    if intervals > settings.max_intervals or len(disruption.availability_reductions) > settings.max_workers:
        raise ApiError(422, "request_limit", "Disruption exceeds configured size limits.")


def version_response(version: persistence.StoredVersion) -> InitialVersion | RecoveryVersion:
    values = asdict(version)
    # asdict leaves Pydantic objects intact; only public domain fields are returned.
    values.pop("recovery_request")
    values["approval_status"] = "active" if version.active else "historical" if version.approved_at else "proposal"
    schema = RecoveryVersion if version.recovery_request is not None else InitialVersion
    values["kind"] = "recovery" if version.recovery_request is not None else "initial"
    return schema.model_validate(values)


def create_app(*, settings: ApiSettings | None = None, engine: Engine | None = None) -> FastAPI:
    settings = settings or ApiSettings.from_env()

    @asynccontextmanager
    async def lifespan(app):
        owned = engine is None and bool(os.environ.get("DATABASE_URL"))
        app.state.engine = database_engine() if owned else engine
        try:
            yield
        finally:
            if owned:
                app.state.engine.dispose()

    errors = {status: {"model": ErrorResponse, "description": description} for status, description in (
        (404, "Resource not found"), (409, "Stale proposal or conflicting revisions"),
        (413, "Request byte limit exceeded"), (422, "Invalid request or configured limit exceeded"),
        (500, "Internal computation or persistence error"), (503, "Database unavailable or solver capacity exhausted"))}
    app = FastAPI(title="ShiftSolver", version=package_version("shift-solver"), lifespan=lifespan, responses=errors,
                  description="Local single-organisation demonstration API. Synchronous bounded solves; no authentication.")
    app.state.engine = engine
    app.state.solve_slots = BoundedSemaphore(settings.max_concurrent_solves)
    app.add_middleware(BodyLimitMiddleware, limit=settings.max_body_bytes)
    app.add_middleware(SafeServerErrorsMiddleware)
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_credentials=False,
                       allow_methods=["GET", "POST", "PUT"], allow_headers=["Content-Type"])

    @app.exception_handler(ApiError)
    async def api_error(request, exc):
        return error_response(exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        details = [ErrorDetail(location=item["loc"], message=item["msg"], type=item["type"]) for item in exc.errors()]
        return error_response(422, "validation_error", "Request validation failed.", details)

    @app.exception_handler(persistence.PlanningRevisionError)
    async def revision_conflict(request, exc):
        return error_response(409, "revision_conflict", "Planning revisions changed; reload the planning period.")

    @app.exception_handler(persistence.StaleProposalError)
    async def stale_proposal(request, exc):
        return error_response(409, "stale_proposal", "The proposal or recovery source is stale; generate a new proposal.")

    @app.exception_handler(persistence.ResourceNotFoundError)
    async def not_found(request, exc):
        return error_response(404, "not_found", "Requested resource was not found.")

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return error_response(exc.status_code, "http_error", "HTTP request could not be processed.")

    async def database_error(request, exc):
        logger.error("Database request failed (%s)", type(exc).__name__)
        return error_response(503, "database_unavailable", "Database is unavailable or not ready.")

    app.add_exception_handler(OperationalError, database_error)
    app.add_exception_handler(DatabaseTimeout, database_error)

    @contextmanager
    def transaction():
        if app.state.engine is None:
            raise ApiError(503, "database_unavailable", "Database is not configured.")
        with Session(app.state.engine) as session, session.begin():
            session.execute(text("set local statement_timeout = '5s'"))
            yield session

    def document(session, period_id):
        period = persistence.get_planning_period(session, period_id)
        return PlanningPeriodDocument(**asdict(period), problem=persistence.get_problem(session, period_id))

    def solve_limit(body: SolveRequest) -> float:
        limit = body.time_limit_seconds if body.time_limit_seconds is not None else settings.default_solve_seconds
        if limit > settings.max_solve_seconds:
            raise ApiError(422, "request_limit", "Solve time exceeds the configured maximum.")
        return limit

    @contextmanager
    def solve_slot():
        if not app.state.solve_slots.acquire(blocking=False):
            raise ApiError(503, "solver_busy", "Solver capacity is busy; retry later.")
        try:
            yield
        finally:
            app.state.solve_slots.release()

    @app.get("/health", response_model=HealthResponse, tags=["service"])
    def health():
        return HealthResponse(status="ok")

    @app.get("/ready", response_model=HealthResponse, tags=["service"])
    def ready():
        try:
            with transaction() as session:
                if session.scalar(text("select version_num from alembic_version")) != "0002":
                    raise ApiError(503, "database_unavailable", "Database migrations are not current.")
        except DBAPIError:
            raise ApiError(503, "database_unavailable", "Database is unavailable or not migrated.") from None
        return HealthResponse(status="ready")

    @app.post("/planning-periods", response_model=PlanningPeriodDocument, status_code=201, tags=["planning"])
    def create_period(body: CreatePeriod):
        check_problem_limits(body.problem, settings)
        with transaction() as session:
            period_id = persistence.save_problem(session, body.problem, name=body.name)
            return document(session, period_id)

    @app.get("/planning-periods", response_model=list[PlanningPeriodSummary], tags=["planning"])
    def periods(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
        with transaction() as session:
            return [PlanningPeriodSummary(**asdict(item)) for item in persistence.list_planning_periods(session, offset=offset, limit=limit)]

    @app.get("/planning-periods/{period_id}", response_model=PlanningPeriodDocument, tags=["planning"])
    def planning_inputs(period_id: UUID):
        with transaction() as session:
            return document(session, period_id)

    @app.put("/planning-periods/{period_id}/inputs", response_model=PlanningPeriodDocument, tags=["planning"])
    def edit_inputs(period_id: UUID, body: InputUpdate):
        check_problem_limits(body.problem, settings)
        with transaction() as session:
            persistence.update_problem(session, period_id, body.problem, expected_input_revision=body.expected_input_revision)
            return document(session, period_id)

    @app.post("/planning-periods/{period_id}/schedule-proposals", response_model=VersionResponse, status_code=201, tags=["schedules"])
    def initial_proposal(period_id: UUID, body: SolveRequest):
        limit = solve_limit(body)
        with solve_slot():
            with transaction() as session:
                period = persistence.check_revisions(session, period_id, body.expected_input_revision)
                problem = persistence.get_problem(session, period_id)
            check_problem_limits(problem, settings)
            result = solve_schedule(problem, time_limit_seconds=limit)
            if result.assignments is not None and not validate_result(problem, result).valid:
                raise ApiError(500, "invalid_solver_result", "Solver result failed independent validation.")
            with transaction() as session:
                version_id = persistence.save_initial_proposal(session, period_id, problem, result,
                    expected_input_revision=period.input_revision, expected_approval_revision=period.approval_revision)
                return version_response(persistence.get_version(session, version_id))

    @app.get("/planning-periods/{period_id}/active-schedule", response_model=VersionResponse | None, tags=["schedules"])
    def active_schedule(period_id: UUID):
        with transaction() as session:
            version = persistence.get_active_version(session, period_id)
            return version_response(version) if version is not None else None

    @app.get("/planning-periods/{period_id}/versions", response_model=list[VersionResponse], tags=["schedules"])
    def history(period_id: UUID, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
        with transaction() as session:
            return [version_response(item) for item in persistence.list_versions(session, period_id, offset=offset, limit=limit)]

    @app.get("/schedule-versions/{version_id}", response_model=VersionResponse, tags=["schedules"])
    def version(version_id: UUID):
        with transaction() as session:
            return version_response(persistence.get_version(session, version_id))

    @app.post("/schedule-versions/{version_id}/approval", response_model=VersionResponse, tags=["schedules"])
    def approve(version_id: UUID, body: ApprovalRequest):
        with transaction() as session:
            version = persistence.get_version(session, version_id)
            if version.approved_at is not None:
                raise ApiError(409, "already_approved", "Schedule version was already approved.")
            if version.result.assignments is None:
                raise ApiError(409, "no_schedule", "This solver result contains no approvable schedule.")
            return version_response(persistence.approve_proposal(session, version_id,
                expected_input_revision=body.expected_input_revision, expected_approval_revision=body.expected_approval_revision))

    @app.post("/schedule-versions/{version_id}/disruptions", response_model=DisruptionResponse, status_code=201, tags=["recovery"])
    def submit_disruption(version_id: UUID, body: SubmitDisruption):
        check_disruption_limits(body.disruption, settings)
        with transaction() as session:
            source = persistence.get_version(session, version_id)
            persistence.check_revisions(session, source.period_id, body.expected_input_revision, body.expected_approval_revision)
            try:
                body.disruption.validate_for(source.problem)
            except ValueError:
                raise ApiError(422, "invalid_disruption", "Disruption is invalid for the source schedule.") from None
            disruption_id = persistence.save_disruption(session, version_id, body.disruption)
            return DisruptionResponse(id=disruption_id, period_id=source.period_id, source_version_id=source.id, disruption=body.disruption)

    def read_disruption(session, disruption_id):
        row = session.get(DisruptionRow, disruption_id)
        if row is None:
            raise persistence.ResourceNotFoundError("unknown disruption")
        return DisruptionResponse(id=row.id, period_id=row.period_id, source_version_id=row.source_version_id,
                                   disruption=persistence.get_disruption(session, disruption_id))

    @app.get("/disruptions/{disruption_id}", response_model=DisruptionResponse, tags=["recovery"])
    def disruption(disruption_id: UUID):
        with transaction() as session:
            return read_disruption(session, disruption_id)

    @app.post("/disruptions/{disruption_id}/recovery-proposals", response_model=RecoveryVersion, status_code=201, tags=["recovery"])
    def recovery_proposal(disruption_id: UUID, body: SolveRequest):
        limit = solve_limit(body)
        with solve_slot():
            with transaction() as session:
                saved = read_disruption(session, disruption_id)
                period = persistence.check_revisions(session, saved.period_id, body.expected_input_revision)
                source = persistence.get_version(session, saved.source_version_id)
                if not source.active or source.input_revision != period.input_revision:
                    raise persistence.StaleProposalError("recovery source is stale")
            check_problem_limits(source.problem, settings)
            check_disruption_limits(saved.disruption, settings)
            request = RecoveryRequest(original_problem=source.problem,
                original_schedule=OriginalSchedule(assignments=source.result.assignments), disruption=saved.disruption,
                config=RecoveryConfig(time_limit_seconds=limit))
            result = recover_schedule(request)
            if not validate_recovery(request, result).valid:
                raise ApiError(500, "invalid_solver_result", "Recovery result failed independent validation.")
            with transaction() as session:
                version_id = persistence.save_recovery_proposal(session, source.id, disruption_id, request, result,
                    expected_input_revision=period.input_revision, expected_approval_revision=period.approval_revision)
                return version_response(persistence.get_version(session, version_id))

    return app
