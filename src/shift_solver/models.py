"""Immutable input and output models; all intervals use whole UTC minutes."""

from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_serializer, field_validator, model_validator

Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Minutes = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]
Count = Annotated[int, Field(strict=True, ge=0)]
PositiveCount = Annotated[int, Field(strict=True, gt=0)]
Seconds = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Interval(Model):
    start: datetime
    end: datetime

    @field_validator("start", "end", mode="before")
    @classmethod
    def reject_numeric_timestamps(cls, value: object) -> object:
        if not isinstance(value, (str, datetime)):
            raise ValueError("use an ISO 8601 timestamp with an explicit UTC offset")
        return value

    @field_validator("start", "end")
    @classmethod
    def normalise_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a UTC offset")
        try:
            value = value.astimezone(timezone.utc)
        except OverflowError as error:
            raise ValueError("timestamp is outside the supported UTC datetime range") from error
        if value.second or value.microsecond:
            raise ValueError("timestamps must align to whole UTC minutes")
        return value

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self

    @property
    def duration_minutes(self) -> int:
        delta = self.end - self.start
        return delta.days * 1440 + delta.seconds // 60


class Worker(Model):
    id: Identifier
    skills: frozenset[Identifier] = frozenset()
    availability: tuple[Interval, ...] = ()
    max_working_minutes: Minutes

    @field_serializer("skills", when_used="json")
    def serialise_skills(self, values: frozenset[str]):
        # Sets retain their domain semantics; JSON order must survive API restarts.
        return sorted(values)

    @field_validator("availability")
    @classmethod
    def merge_availability(cls, intervals: tuple[Interval, ...]) -> tuple[Interval, ...]:
        # Adjacent windows provide continuous availability, including across midnight.
        merged: list[Interval] = []
        for interval in sorted(intervals, key=lambda item: item.start):
            if merged and interval.start <= merged[-1].end:
                previous = merged.pop()
                interval = Interval(start=previous.start, end=max(previous.end, interval.end))
            merged.append(interval)
        return tuple(merged)


class Shift(Interval):
    id: Identifier
    required_skills: frozenset[Identifier] = frozenset()
    required_workers: PositiveCount


    @field_serializer("required_skills", when_used="json")
    def serialise_skills(self, values: frozenset[str]):
        return sorted(values)


class Assignment(Model):
    worker_id: Identifier
    shift_id: Identifier


class SchedulingProblem(Model):
    workers: tuple[Worker, ...]
    shifts: tuple[Shift, ...]

    @model_validator(mode="after")
    def unique_ids(self) -> Self:
        for name, items in (("worker", self.workers), ("shift", self.shifts)):
            ids = [item.id for item in items]
            if len(ids) != len(set(ids)):
                raise ValueError(f"duplicate {name} identifiers")
        return self


class SolverStatus(StrEnum):
    OPTIMAL = "optimal"
    FEASIBLE = "feasible"
    INFEASIBLE = "infeasible"
    INVALID = "invalid"
    UNKNOWN = "unknown"


class Coverage(Model):
    required_positions: Count
    filled_positions: Count
    uncovered_positions: Count

    @model_validator(mode="after")
    def consistent_counts(self) -> Self:
        if self.filled_positions + self.uncovered_positions != self.required_positions:
            raise ValueError("filled and uncovered positions must sum to required positions")
        return self

    @property
    def fraction(self) -> float:
        return self.filled_positions / self.required_positions if self.required_positions else 1.0


class Shortage(Model):
    shift_id: Identifier
    uncovered_positions: PositiveCount


class SchedulingResult(Model):
    status: SolverStatus
    time_limit_seconds: Seconds
    solve_duration_seconds: Seconds
    assignments: tuple[Assignment, ...] | None
    coverage: Coverage | None
    shortages: tuple[Shortage, ...] | None
    status_detail: str | None = None

    @model_validator(mode="after")
    def solution_presence(self) -> Self:
        has_solution = self.status in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE)
        outputs = (self.assignments, self.coverage, self.shortages)
        if has_solution and any(value is None for value in outputs):
            raise ValueError("a feasible or optimal result must contain schedule outputs")
        if not has_solution and any(value is not None for value in outputs):
            raise ValueError("a result without a solution must not report schedule outputs")
        return self
