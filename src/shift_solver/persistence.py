"""Persistence functions flush changes; callers own Session.begin() transactions.

Solving happens outside this module and outside database transactions. Version
snapshots, rather than editable workforce rows, define historical schedules.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from shift_solver.db_models import (
    AssignmentRow, AvailabilityRow, DisruptionRow, PlanningPeriodRow, ScheduleVersionRow, ShiftRow, WorkerRow,
)
from shift_solver.models import Assignment, Interval, SchedulingProblem, SchedulingResult, Shift, Worker
from shift_solver.recovery_models import Disruption, RecoveryRequest, RecoveryResult
from shift_solver.recovery_validation import validate_recovery
from shift_solver.validation import validate_result


class StaleProposalError(ValueError):
    """The approved schedule changed after this proposal was based on it."""


class ResourceNotFoundError(LookupError):
    """A requested persistence resource does not exist."""


class PlanningRevisionError(ValueError):
    """An edit or computation used an outdated planning revision."""


@dataclass(frozen=True)
class PlanningPeriod:
    id: UUID
    name: str
    input_revision: int
    approval_revision: int
    active_version_id: UUID | None


@dataclass(frozen=True)
class StoredVersion:
    id: UUID
    period_id: UUID
    number: int
    source_version_id: UUID | None
    disruption_id: UUID | None
    approved_at: datetime | None
    active: bool
    problem: SchedulingProblem
    result: SchedulingResult | RecoveryResult
    recovery_request: RecoveryRequest | None
    created_at: datetime
    input_revision: int = 0
    base_approval_revision: int = 0


def _period(session: Session, period_id: UUID, *, lock: bool = False) -> PlanningPeriodRow:
    query = select(PlanningPeriodRow).where(PlanningPeriodRow.id == period_id)
    if lock:
        query = query.with_for_update()
    row = session.scalar(query.execution_options(populate_existing=True))
    if row is None:
        raise ResourceNotFoundError("unknown planning period")
    return row


def save_problem(session: Session, problem: SchedulingProblem, *, name: str) -> UUID:
    if not name.strip():
        raise ValueError("planning period name must not be blank")
    row = PlanningPeriodRow(name=name.strip())
    session.add(row)
    session.flush()
    for worker in problem.workers:
        save_worker(session, row.id, worker)
    for shift in problem.shifts:
        save_shift(session, row.id, shift)
    row.input_revision = 0
    session.flush()
    return row.id


def save_worker(session: Session, period_id: UUID, worker: Worker) -> None:
    period = _period(session, period_id, lock=True)
    row = session.get(WorkerRow, (period_id, worker.id))
    if row is None:
        position = session.scalar(select(func.coalesce(func.max(WorkerRow.position), -1)).where(WorkerRow.period_id == period_id)) + 1
        row = WorkerRow(period_id=period_id, id=worker.id, position=position)
        session.add(row)
    row.skills, row.max_working_minutes = sorted(worker.skills), worker.max_working_minutes
    row.included = True
    session.flush()
    session.execute(delete(AvailabilityRow).where(AvailabilityRow.period_id == period_id,
                                                 AvailabilityRow.worker_id == worker.id))
    session.add_all(AvailabilityRow(period_id=period_id, worker_id=worker.id,
                                    starts_at=window.start, ends_at=window.end) for window in worker.availability)
    period.input_revision += 1
    session.flush()


def get_worker(session: Session, period_id: UUID, worker_id: str) -> Worker:
    _period(session, period_id, lock=True)
    row = session.get(WorkerRow, (period_id, worker_id))
    if row is None or not row.included:
        raise ResourceNotFoundError("unknown worker in planning period")
    windows = session.scalars(select(AvailabilityRow).where(AvailabilityRow.period_id == period_id,
                              AvailabilityRow.worker_id == worker_id).order_by(AvailabilityRow.starts_at))
    return Worker(id=row.id, skills=row.skills, max_working_minutes=row.max_working_minutes,
                  availability=[Interval(start=item.starts_at, end=item.ends_at) for item in windows])


def save_shift(session: Session, period_id: UUID, shift: Shift) -> None:
    period = _period(session, period_id, lock=True)
    if shift.required_workers > 2**63 - 1:
        raise ValueError("stored staffing counts must fit a PostgreSQL bigint")
    row = session.get(ShiftRow, (period_id, shift.id))
    if row is None:
        position = session.scalar(select(func.coalesce(func.max(ShiftRow.position), -1)).where(ShiftRow.period_id == period_id)) + 1
        row = ShiftRow(period_id=period_id, id=shift.id, position=position)
        session.add(row)
    row.starts_at, row.ends_at = shift.start, shift.end
    row.required_skills, row.required_workers = sorted(shift.required_skills), shift.required_workers
    row.included = True
    period.input_revision += 1
    session.flush()


def get_problem(session: Session, period_id: UUID) -> SchedulingProblem:
    _period(session, period_id, lock=True)
    workers = session.scalars(select(WorkerRow).where(WorkerRow.period_id == period_id, WorkerRow.included).order_by(WorkerRow.position))
    shifts = session.scalars(select(ShiftRow).where(ShiftRow.period_id == period_id, ShiftRow.included).order_by(ShiftRow.position))
    return SchedulingProblem(
        workers=[get_worker(session, period_id, row.id) for row in workers],
        shifts=[Shift(id=row.id, start=row.starts_at, end=row.ends_at,
                      required_skills=row.required_skills, required_workers=row.required_workers) for row in shifts],
    )


def get_planning_period(session: Session, period_id: UUID) -> PlanningPeriod:
    row = _period(session, period_id, lock=True)
    return PlanningPeriod(row.id, row.name, row.input_revision, row.approval_revision, row.active_version_id)


def list_planning_periods(session: Session, *, offset: int = 0, limit: int = 50) -> tuple[PlanningPeriod, ...]:
    rows = session.scalars(select(PlanningPeriodRow).order_by(PlanningPeriodRow.name, PlanningPeriodRow.id)
                           .offset(offset).limit(limit))
    return tuple(PlanningPeriod(row.id, row.name, row.input_revision, row.approval_revision, row.active_version_id)
                 for row in rows)


def check_revisions(session: Session, period_id: UUID, input_revision: int,
                    approval_revision: int | None = None) -> PlanningPeriod:
    period = get_planning_period(session, period_id)
    if period.input_revision != input_revision or (approval_revision is not None
                                                  and period.approval_revision != approval_revision):
        raise PlanningRevisionError("planning revisions changed")
    return period


def update_problem(session: Session, period_id: UUID, problem: SchedulingProblem, *, expected_input_revision: int) -> None:
    check_revisions(session, period_id, expected_input_revision)
    session.execute(update(WorkerRow).where(WorkerRow.period_id == period_id).values(included=False))
    session.execute(update(ShiftRow).where(ShiftRow.period_id == period_id).values(included=False))
    for position, worker in enumerate(problem.workers):
        save_worker(session, period_id, worker)
        session.get(WorkerRow, (period_id, worker.id)).position = position
    for position, shift in enumerate(problem.shifts):
        save_shift(session, period_id, shift)
        session.get(ShiftRow, (period_id, shift.id)).position = position
    _period(session, period_id, lock=True).input_revision = expected_input_revision + 1
    session.flush()


def _version_row(session: Session, version_id: UUID) -> ScheduleVersionRow:
    row = session.scalar(select(ScheduleVersionRow).where(ScheduleVersionRow.id == version_id)
                         .execution_options(populate_existing=True))
    if row is None:
        raise ResourceNotFoundError("unknown schedule version")
    return row


def get_version(session: Session, version_id: UUID) -> StoredVersion:
    row = _version_row(session, version_id)
    # Approval and input edits take this lock too. Refresh after waiting so the
    # timestamp and active pointer come from one coherent state under READ COMMITTED.
    _period(session, row.period_id, lock=True)
    row = _version_row(session, version_id)
    if not row.sealed:
        raise ValueError("schedule version is incomplete")
    problem = SchedulingProblem.model_validate(row.input_snapshot)
    request = None
    if row.kind == "initial":
        result = SchedulingResult.model_validate(row.result_snapshot)
        report = validate_result(problem, result) if result.assignments is not None else None
    else:
        request = RecoveryRequest.model_validate(row.recovery_request_snapshot)
        result = RecoveryResult.model_validate(row.result_snapshot)
        report = validate_recovery(request, result)
        if result.disrupted_problem != problem:
            raise ValueError("recovery input snapshot does not match its result")
    if report is not None and not report.valid:
        raise ValueError("stored result failed independent validation: " + "; ".join(report.errors))
    pairs = set(session.execute(select(AssignmentRow.worker_id, AssignmentRow.shift_id)
                                 .where(AssignmentRow.version_id == row.id)).all())
    expected = {(item.worker_id, item.shift_id) for item in result.assignments or ()}
    if pairs != expected:
        raise ValueError("stored assignment rows do not match the result snapshot")
    active_id = session.scalar(select(PlanningPeriodRow.active_version_id).where(PlanningPeriodRow.id == row.period_id))
    return StoredVersion(row.id, row.period_id, row.number, row.source_version_id, row.disruption_id,
                         row.approved_at, active_id == row.id, problem, result, request, row.created_at,
                         row.input_revision, row.base_revision)


def list_versions(session: Session, period_id: UUID, *, offset: int = 0, limit: int | None = None) -> tuple[StoredVersion, ...]:
    _period(session, period_id, lock=True)
    ids = session.scalars(select(ScheduleVersionRow.id).where(ScheduleVersionRow.period_id == period_id)
                          .order_by(ScheduleVersionRow.number).offset(offset).limit(limit)).all()
    return tuple(get_version(session, version_id) for version_id in ids)


def get_active_version(session: Session, period_id: UUID) -> StoredVersion | None:
    row = _period(session, period_id, lock=True)
    return get_version(session, row.active_version_id) if row.active_version_id else None


def _save_version(
    session: Session, period: PlanningPeriodRow, problem: SchedulingProblem,
    result: SchedulingResult | RecoveryResult, *, source_id: UUID | None = None,
    disruption_id: UUID | None = None, request: RecoveryRequest | None = None,
) -> UUID:
    number = session.scalar(select(func.coalesce(func.max(ScheduleVersionRow.number), 0))
                             .where(ScheduleVersionRow.period_id == period.id)) + 1
    row = ScheduleVersionRow(
        period_id=period.id, number=number, kind="recovery" if request else "initial",
        input_revision=period.input_revision,
        source_version_id=source_id, disruption_id=disruption_id, base_revision=period.approval_revision,
        input_snapshot=problem.model_dump(mode="json"), result_snapshot=result.model_dump(mode="json"),
        recovery_request_snapshot=request.model_dump(mode="json") if request else None,
    )
    session.add(row)
    session.flush()
    session.add_all(AssignmentRow(period_id=period.id, version_id=row.id, worker_id=item.worker_id,
                                 shift_id=item.shift_id) for item in result.assignments or ())
    session.flush()
    row.sealed = True
    session.flush()
    return row.id


def save_initial_proposal(
    session: Session, period_id: UUID, problem: SchedulingProblem, result: SchedulingResult,
    *, expected_input_revision: int | None = None, expected_approval_revision: int | None = None,
) -> UUID:
    period = _period(session, period_id, lock=True)
    if expected_input_revision is not None:
        check_revisions(session, period_id, expected_input_revision, expected_approval_revision)
    if get_problem(session, period_id) != problem:
        raise ValueError("initial proposal inputs differ from the current planning period")
    result = SchedulingResult.model_validate(result.model_dump())
    if result.assignments is not None:
        report = validate_result(problem, result)
        if not report.valid:
            raise ValueError("invalid initial schedule: " + "; ".join(report.errors))
    return _save_version(session, period, problem, result)


def save_disruption(session: Session, source_version_id: UUID, disruption: Disruption) -> UUID:
    source = get_version(session, source_version_id)
    period = _period(session, source.period_id, lock=True)
    if (source.approved_at is None or period.active_version_id != source.id
            or source.input_revision != period.input_revision):
        raise StaleProposalError("disruption source is not the active approved schedule")
    disruption.validate_for(source.problem)
    row = DisruptionRow(period_id=source.period_id, source_version_id=source.id,
                        definition_snapshot=disruption.model_dump(mode="json"))
    session.add(row)
    session.flush()
    return row.id


def get_disruption(session: Session, disruption_id: UUID) -> Disruption:
    row = session.get(DisruptionRow, disruption_id)
    if row is None:
        raise ResourceNotFoundError("unknown disruption")
    disruption = Disruption.model_validate(row.definition_snapshot)
    disruption.validate_for(get_version(session, row.source_version_id).problem)
    return disruption


def save_recovery_proposal(
    session: Session, source_version_id: UUID, disruption_id: UUID,
    request: RecoveryRequest, result: RecoveryResult,
    *, expected_input_revision: int | None = None, expected_approval_revision: int | None = None,
) -> UUID:
    source = get_version(session, source_version_id)
    period = _period(session, source.period_id, lock=True)
    if expected_input_revision is not None:
        check_revisions(session, period.id, expected_input_revision, expected_approval_revision)
    if (source.approved_at is None or period.active_version_id != source.id
            or source.input_revision != period.input_revision):
        raise StaleProposalError("recovery source is no longer the active schedule")
    disruption_row = session.get(DisruptionRow, disruption_id)
    if disruption_row is None:
        raise ResourceNotFoundError("unknown disruption")
    if disruption_row.source_version_id != source.id or disruption_row.period_id != period.id:
        raise ValueError("disruption belongs to another source schedule")
    if (request.original_problem != source.problem
            or set(request.original_schedule.assignments) != set(source.result.assignments or ())
            or request.disruption != get_disruption(session, disruption_id)):
        raise ValueError("recovery request differs from its stored source or disruption")
    report = validate_recovery(request, result)
    if not report.valid:
        raise ValueError("invalid recovery result: " + "; ".join(report.errors))
    return _save_version(session, period, result.disrupted_problem, result,
                         source_id=source.id, disruption_id=disruption_id, request=request)


def approve_proposal(session: Session, version_id: UUID, *, expected_input_revision: int | None = None,
                     expected_approval_revision: int | None = None) -> StoredVersion:
    version = _version_row(session, version_id)
    period = _period(session, version.period_id, lock=True)
    if version.approved_at is not None:
        raise ValueError("schedule version was already approved")
    if version.base_revision != period.approval_revision or version.input_revision != period.input_revision:
        raise StaleProposalError("active schedule changed since proposal creation")
    if expected_input_revision is not None:
        check_revisions(session, period.id, expected_input_revision, expected_approval_revision)
    if version.kind == "recovery" and version.source_version_id != period.active_version_id:
        raise StaleProposalError("recovery source is no longer active")
    stored = get_version(session, version_id)
    if stored.result.assignments is None:
        raise ValueError("cannot approve a solver result without a schedule")
    version.approved_at = datetime.now(timezone.utc)
    session.flush()  # The active-pointer trigger must see the approved timestamp.
    period.active_version_id = version.id
    period.approval_revision += 1
    session.flush()
    return get_version(session, version_id)
