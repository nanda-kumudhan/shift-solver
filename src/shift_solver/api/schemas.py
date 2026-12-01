from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from shift_solver.models import Count, Model, SchedulingProblem, SchedulingResult
from shift_solver.recovery_models import Disruption, RecoveryResult


class ErrorDetail(Model):
    location: tuple[str | int, ...]
    message: str
    type: str


class ErrorBody(Model):
    code: str
    message: str
    details: tuple[ErrorDetail, ...] = ()


class ErrorResponse(Model):
    error: ErrorBody


class HealthResponse(Model):
    status: Literal["ok", "ready"]


class CreatePeriod(Model):
    name: Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]
    problem: SchedulingProblem


class InputUpdate(Model):
    expected_input_revision: Count
    problem: SchedulingProblem


class PlanningPeriodSummary(Model):
    id: UUID
    name: str
    input_revision: Count
    approval_revision: Count
    active_version_id: UUID | None


class PlanningPeriodDocument(PlanningPeriodSummary):
    problem: SchedulingProblem


class SolveRequest(Model):
    expected_input_revision: Count
    time_limit_seconds: Annotated[float, Field(strict=True, ge=0, le=60, allow_inf_nan=False)] | None = None


class ApprovalRequest(Model):
    expected_input_revision: Count
    expected_approval_revision: Count


class SubmitDisruption(ApprovalRequest):
    disruption: Disruption


class DisruptionResponse(Model):
    id: UUID
    period_id: UUID
    source_version_id: UUID
    disruption: Disruption


class VersionMetadata(Model):
    id: UUID
    period_id: UUID
    number: int
    source_version_id: UUID | None
    disruption_id: UUID | None
    input_revision: Count
    base_approval_revision: Count
    approval_status: Literal["proposal", "active", "historical"]
    approved_at: datetime | None
    active: bool
    problem: SchedulingProblem


class InitialVersion(VersionMetadata):
    kind: Literal["initial"] = "initial"
    result: SchedulingResult


class RecoveryVersion(VersionMetadata):
    kind: Literal["recovery"] = "recovery"
    result: RecoveryResult


VersionResponse = Annotated[InitialVersion | RecoveryVersion, Field(discriminator="kind")]
