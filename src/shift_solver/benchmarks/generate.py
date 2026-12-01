"""Fictional fixed-site facilities workloads; no planted solution in random cases."""

from datetime import datetime, timedelta, timezone
from math import ceil
from random import Random
from typing import Literal

from pydantic import Field, model_validator

from shift_solver.models import Assignment, Interval, Model, SchedulingProblem, Shift, Worker
from shift_solver.recovery_models import AvailabilityReduction, Disruption, WorkerAbsence
from shift_solver.validation import validate_schedule

ORIGIN = datetime(2027, 1, 4, tzinfo=timezone.utc)
MODES = ("single", "multiple", "partial", "reduced", "scarce", "unaffected")
SIZES = {"small": (10, 20), "medium": (30, 100), "large": (100, 300), "stress": (250, 1000)}


class GeneratorConfig(Model):
    workers: int = Field(default=10, strict=True, ge=1, le=500)
    shifts: int = Field(default=20, strict=True, ge=0, le=2000)
    days: int = Field(default=7, strict=True, ge=1, le=28)
    min_staff: int = Field(default=1, strict=True, ge=1, le=20)
    max_staff: int = Field(default=2, strict=True, ge=1, le=20)
    skills: tuple[str, ...] = ("floor", "washroom", "glass", "secure")
    skill_probability: float = Field(default=0.6, ge=0, le=1)
    scarce_probability: float = Field(default=0.08, ge=0, le=1)
    qualification_demand: float = Field(default=0.25, ge=0, le=1)
    availability_probability: float = Field(default=0.75, ge=0, le=1)
    minutes_per_day: int = Field(default=240, strict=True, ge=0, le=1440)
    overlap_probability: float = Field(default=0.3, ge=0, le=1)
    shift_minutes: int = Field(default=180, strict=True, ge=1, le=600)

    @model_validator(mode="after")
    def consistent(self):
        if self.min_staff > self.max_staff:
            raise ValueError("min_staff exceeds max_staff")
        if len(self.skills) < 2 or len(set(self.skills)) != len(self.skills) or any(not s.strip() for s in self.skills):
            raise ValueError("provide at least two distinct nonblank skill identifiers")
        return self


def workload(size: str, regime: Literal["easy", "constrained"]) -> GeneratorConfig:
    workers, shifts = SIZES[size]
    common = dict(workers=workers, shifts=shifts, days=14 if size == "stress" else 7)
    if regime == "easy":
        return GeneratorConfig(**common, skill_probability=1, scarce_probability=1,
                               availability_probability=1, minutes_per_day=480, overlap_probability=0)
    return GeneratorConfig(**common)


def generate_problem(config: GeneratorConfig, seed: int) -> SchedulingProblem:
    rng = Random(seed)
    workers = []
    for i in range(config.workers):
        skills = [skill for skill in config.skills
                  if rng.random() < (config.scarce_probability if skill == config.skills[-1]
                                     else config.skill_probability)]
        windows = [Interval(start=ORIGIN + timedelta(days=day, hours=8),
                            end=ORIGIN + timedelta(days=day, hours=20))
                   for day in range(config.days) if rng.random() < config.availability_probability]
        workers.append(Worker(id=f"cleaner-{i:03}", skills=skills, availability=windows,
                              max_working_minutes=config.days * config.minutes_per_day))
    shifts = []
    for i in range(config.shifts):
        day = rng.randrange(config.days)
        hour = rng.choice((9, 13))
        if rng.random() < config.overlap_probability:
            hour = 11
        start = ORIGIN + timedelta(days=day, hours=hour)
        skill = config.skills[-1] if rng.random() < config.qualification_demand else rng.choice(config.skills[:-1])
        shifts.append(Shift(id=f"site-duty-{i:04}", start=start,
                            end=start + timedelta(minutes=config.shift_minutes),
                            required_skills=[skill], required_workers=rng.randint(config.min_staff, config.max_staff)))
    return SchedulingProblem(workers=workers, shifts=shifts)


def generate_disruption(problem: SchedulingProblem, assignments: tuple[Assignment, ...], *,
                        seed: int, mode: str, fraction: float = 0.2) -> Disruption:
    """Target actual assigned workers; scarce means the least-supported assigned qualification.

    Random scenarios do not promise a reassignment chain. Constructed fixtures do.
    Empty original schedules produce an explicit no-impact disruption.
    """
    if mode not in MODES or not 0 < fraction <= 1:
        raise ValueError("unknown disruption mode or invalid worker fraction")
    report = validate_schedule(problem, assignments)
    if not report.valid:
        raise ValueError("disruptions require a valid original schedule")
    if not assignments:
        return Disruption()
    rng = Random(seed)
    start = min(s.start for s in problem.shifts)
    end = max(s.end for s in problem.shifts)
    assigned_ids = sorted({a.worker_id for a in assignments})
    count = min(len(assigned_ids), max(1, ceil(len(problem.workers) * fraction)))
    selected = rng.sample(assigned_ids, 1 if mode in ("single", "scarce", "unaffected") else count)
    if mode == "scarce":
        shifts = {s.id: s for s in problem.shifts}
        suppliers = {skill: sum(skill in w.skills for w in problem.workers)
                     for skill in sorted({skill for s in problem.shifts for skill in s.required_skills})}
        ranked = sorted(assignments, key=lambda a: (min(
            (suppliers[s] for s in shifts[a.shift_id].required_skills), default=len(problem.workers)),
            a.worker_id, a.shift_id))
        selected = [ranked[0].worker_id]
    absences, reductions = [], []
    for worker_id in selected:
        if mode == "unaffected":
            absences.append(WorkerAbsence(worker_id=worker_id, start=end + timedelta(days=1),
                                          end=end + timedelta(days=2)))
        elif mode in ("single", "multiple", "scarce"):
            absences.append(WorkerAbsence(worker_id=worker_id, start=start, end=end))
        else:
            duties = sorted((s for s in problem.shifts if any(a.worker_id == worker_id and a.shift_id == s.id
                                                            for a in assignments)), key=lambda s: (s.start, s.id))
            duty = rng.choice(duties)
            if mode == "partial":
                absences.append(WorkerAbsence(worker_id=worker_id, start=duty.start,
                                              end=duty.start + timedelta(minutes=max(1, duty.duration_minutes // 2))))
            else:
                worker = next(w for w in problem.workers if w.id == worker_id)
                remaining = tuple(window for window in worker.availability
                                  if not (window.start <= duty.start and duty.end <= window.end))
                reductions.append(AvailabilityReduction(worker_id=worker_id, availability=remaining))
    result = Disruption(absences=absences, availability_reductions=reductions)
    result.validate_for(problem)
    return result
