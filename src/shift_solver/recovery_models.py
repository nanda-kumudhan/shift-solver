"""Recovery inputs, stage evidence and assignment-pair change metrics."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from shift_solver.models import (
    Assignment, Count, Coverage, Identifier, Interval, Model, SchedulingProblem,
    Seconds, Shortage, SolverStatus,
)


class WorkerAbsence(Interval):
    worker_id: Identifier


class AvailabilityReduction(Model):
    worker_id: Identifier
    availability: tuple[Interval, ...]


class Disruption(Model):
    absences: tuple[WorkerAbsence, ...] = ()
    availability_reductions: tuple[AvailabilityReduction, ...] = ()

    @model_validator(mode="after")
    def unique_reductions(self) -> Self:
        ids = [item.worker_id for item in self.availability_reductions]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate availability reductions for a worker")
        return self

    def validate_for(self, problem: SchedulingProblem) -> None:
        workers = {worker.id: worker for worker in problem.workers}
        for item in (*self.absences, *self.availability_reductions):
            if item.worker_id not in workers:
                raise ValueError(f"unknown disrupted worker: {item.worker_id}")
        for reduction in self.availability_reductions:
            for window in reduction.availability:
                if not any(old.start <= window.start and window.end <= old.end
                           for old in workers[reduction.worker_id].availability):
                    raise ValueError("reduced availability must be a subset of original availability")


class OriginalSchedule(Model):
    assignments: tuple[Assignment, ...]


class RecoveryConfig(Model):
    time_limit_seconds: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)] = 10.0
    coverage_time_fraction: Annotated[float, Field(strict=True, gt=0, le=1)] = 0.5


class RecoveryRequest(Model):
    original_problem: SchedulingProblem
    original_schedule: OriginalSchedule
    disruption: Disruption
    config: RecoveryConfig = RecoveryConfig()

    @model_validator(mode="after")
    def valid_original_and_disruption(self) -> Self:
        # Local import keeps the independent SS-001 validator free of recovery models.
        from shift_solver.validation import validate_schedule

        report = validate_schedule(self.original_problem, self.original_schedule.assignments)
        if not report.valid:
            raise ValueError("invalid original schedule: " + "; ".join(report.errors))
        self.disruption.validate_for(self.original_problem)
        return self


class AssignmentChanges(Model):
    retained: tuple[Assignment, ...]
    removed: tuple[Assignment, ...]
    added: tuple[Assignment, ...]
    directly_lost: tuple[Assignment, ...]
    displaced: tuple[Assignment, ...]
    affected_workers: tuple[Identifier, ...]
    retention_fraction: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class RecoveryStage(Model):
    # None means the stage was not run; UNKNOWN is an actual CP-SAT outcome.
    status: SolverStatus | None = None
    time_limit_seconds: Seconds = 0
    solve_duration_seconds: Seconds = 0
    solution_valid: bool | None = None
    filled_positions: Count | None = None
    retained_assignments: Count | None = None
    detail: str | None = None


class RecoveryResult(Model):
    status: Literal[SolverStatus.OPTIMAL, SolverStatus.FEASIBLE]
    disrupted_problem: SchedulingProblem
    assignments: tuple[Assignment, ...]
    original_coverage: Coverage
    coverage: Coverage
    shortages: tuple[Shortage, ...]
    changes: AssignmentChanges
    coverage_stage: RecoveryStage
    retention_stage: RecoveryStage
    coverage_proven_optimal: bool
    # Conditional on the returned coverage level, even if global coverage is unproven.
    retention_proven_optimal: bool
    selected_source: Literal["original_survivors", "coverage", "retention"]
    time_limit_seconds: Seconds
    duration_seconds: Seconds
