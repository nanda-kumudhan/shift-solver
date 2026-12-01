"""Relational planning inputs and immutable version records, separate from Pydantic."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, Integer, Text, UniqueConstraint, Uuid, func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class PlanningPeriodRow(Base):
    __tablename__ = "planning_periods"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(Text)
    approval_revision: Mapped[int] = mapped_column(BigInteger, server_default="0")
    input_revision: Mapped[int] = mapped_column(BigInteger, server_default="0")
    active_version_id: Mapped[UUID | None] = mapped_column(Uuid)
    __table_args__ = (
        CheckConstraint("btrim(name) <> ''", name="period_name_not_blank"),
        CheckConstraint("approval_revision >= 0", name="approval_revision_nonnegative"),
        CheckConstraint("input_revision >= 0", name="input_revision_nonnegative"),
        ForeignKeyConstraint(["id", "active_version_id"], ["schedule_versions.period_id", "schedule_versions.id"],
                             name="fk_period_active_version", use_alter=True),
    )


class WorkerRow(Base):
    __tablename__ = "workers"
    period_id: Mapped[UUID] = mapped_column(ForeignKey("planning_periods.id"), primary_key=True)
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    position: Mapped[int] = mapped_column(Integer)
    included: Mapped[bool] = mapped_column(Boolean, server_default="true")
    skills: Mapped[list[str]] = mapped_column(ARRAY(Text))
    max_working_minutes: Mapped[int] = mapped_column(BigInteger)
    __table_args__ = (
        CheckConstraint("btrim(id) <> ''", name="worker_id_not_blank"),
        CheckConstraint("position >= 0", name="worker_position_nonnegative"),
        CheckConstraint("max_working_minutes >= 0", name="working_minutes_nonnegative"),
        Index("ix_worker_position", "period_id", "position"),
    )


class AvailabilityRow(Base):
    __tablename__ = "worker_availability"
    period_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    worker_id: Mapped[str] = mapped_column(Text, primary_key=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(["period_id", "worker_id"], ["workers.period_id", "workers.id"]),
        CheckConstraint("ends_at > starts_at", name="availability_interval_order"),
        CheckConstraint("date_trunc('minute', starts_at AT TIME ZONE 'UTC') = starts_at AT TIME ZONE 'UTC' "
                        "AND date_trunc('minute', ends_at AT TIME ZONE 'UTC') = ends_at AT TIME ZONE 'UTC'",
                        name="availability_whole_minutes"),
    )


class ShiftRow(Base):
    __tablename__ = "shifts"
    period_id: Mapped[UUID] = mapped_column(ForeignKey("planning_periods.id"), primary_key=True)
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    position: Mapped[int] = mapped_column(Integer)
    included: Mapped[bool] = mapped_column(Boolean, server_default="true")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    required_skills: Mapped[list[str]] = mapped_column(ARRAY(Text))
    required_workers: Mapped[int] = mapped_column(BigInteger)
    __table_args__ = (
        CheckConstraint("btrim(id) <> ''", name="shift_id_not_blank"),
        CheckConstraint("position >= 0", name="shift_position_nonnegative"),
        CheckConstraint("required_workers > 0", name="staffing_positive"),
        CheckConstraint("ends_at > starts_at", name="shift_interval_order"),
        CheckConstraint("date_trunc('minute', starts_at AT TIME ZONE 'UTC') = starts_at AT TIME ZONE 'UTC' "
                        "AND date_trunc('minute', ends_at AT TIME ZONE 'UTC') = ends_at AT TIME ZONE 'UTC'",
                        name="shift_whole_minutes"),
        Index("ix_shift_position", "period_id", "position"),
    )


class ScheduleVersionRow(Base):
    __tablename__ = "schedule_versions"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    period_id: Mapped[UUID] = mapped_column(ForeignKey("planning_periods.id"))
    number: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    source_version_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    disruption_id: Mapped[UUID | None] = mapped_column(Uuid)
    base_revision: Mapped[int] = mapped_column(BigInteger)
    input_revision: Mapped[int] = mapped_column(BigInteger, server_default="0")
    input_snapshot: Mapped[dict] = mapped_column(JSONB)
    result_snapshot: Mapped[dict] = mapped_column(JSONB)
    recovery_request_snapshot: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    sealed: Mapped[bool] = mapped_column(Boolean, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("period_id", "id", name="uq_version_period_id"),
        UniqueConstraint("period_id", "number", name="uq_version_number"),
        ForeignKeyConstraint(["period_id", "source_version_id"], ["schedule_versions.period_id", "schedule_versions.id"],
                             name="fk_version_source"),
        ForeignKeyConstraint(["period_id", "disruption_id", "source_version_id"],
                             ["disruptions.period_id", "disruptions.id", "disruptions.source_version_id"],
                             name="fk_version_disruption", use_alter=True),
        CheckConstraint("number > 0 AND base_revision >= 0", name="version_numbers_valid"),
        CheckConstraint("input_revision >= 0", name="version_input_revision_nonnegative"),
        CheckConstraint("(kind = 'initial' AND source_version_id IS NULL AND disruption_id IS NULL "
                        "AND recovery_request_snapshot IS NULL) OR (kind = 'recovery' AND source_version_id IS NOT NULL "
                        "AND disruption_id IS NOT NULL AND recovery_request_snapshot IS NOT NULL)",
                        name="version_lineage_valid"),
        CheckConstraint("jsonb_typeof(input_snapshot) = 'object' AND jsonb_typeof(result_snapshot) = 'object'",
                        name="version_snapshots_objects"),
        CheckConstraint("approved_at IS NULL OR sealed", name="approved_version_sealed"),
    )


class AssignmentRow(Base):
    __tablename__ = "assignments"
    version_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    worker_id: Mapped[str] = mapped_column(Text, primary_key=True)
    shift_id: Mapped[str] = mapped_column(Text, primary_key=True)
    period_id: Mapped[UUID] = mapped_column(Uuid, index=True)
    __table_args__ = (
        ForeignKeyConstraint(["period_id", "version_id"], ["schedule_versions.period_id", "schedule_versions.id"]),
        ForeignKeyConstraint(["period_id", "worker_id"], ["workers.period_id", "workers.id"]),
        ForeignKeyConstraint(["period_id", "shift_id"], ["shifts.period_id", "shifts.id"]),
    )


class DisruptionRow(Base):
    __tablename__ = "disruptions"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    period_id: Mapped[UUID] = mapped_column(Uuid)
    source_version_id: Mapped[UUID] = mapped_column(Uuid, index=True)
    definition_snapshot: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("period_id", "id", "source_version_id", name="uq_disruption_source"),
        ForeignKeyConstraint(["period_id", "source_version_id"], ["schedule_versions.period_id", "schedule_versions.id"]),
        CheckConstraint("jsonb_typeof(definition_snapshot) = 'object'", name="disruption_snapshot_object"),
    )
