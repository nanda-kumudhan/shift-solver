"""add planning inputs and schedule versions"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('planning_periods',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('approval_revision', sa.BigInteger(), server_default='0', nullable=False),
        sa.Column('active_version_id', sa.Uuid(), nullable=True),
        sa.CheckConstraint("btrim(name) <> ''", name='period_name_not_blank'),
        sa.CheckConstraint('approval_revision >= 0', name='approval_revision_nonnegative'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('schedule_versions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('period_id', sa.Uuid(), nullable=False),
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('kind', sa.Text(), nullable=False),
        sa.Column('source_version_id', sa.Uuid(), nullable=True),
        sa.Column('disruption_id', sa.Uuid(), nullable=True),
        sa.Column('base_revision', sa.BigInteger(), nullable=False),
        sa.Column('input_snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('result_snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('recovery_request_snapshot', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
        sa.Column('sealed', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("(kind = 'initial' AND source_version_id IS NULL AND disruption_id IS NULL AND recovery_request_snapshot IS NULL) OR (kind = 'recovery' AND source_version_id IS NOT NULL AND disruption_id IS NOT NULL AND recovery_request_snapshot IS NOT NULL)", name='version_lineage_valid'),
        sa.CheckConstraint("jsonb_typeof(input_snapshot) = 'object' AND jsonb_typeof(result_snapshot) = 'object'", name='version_snapshots_objects'),
        sa.CheckConstraint('approved_at IS NULL OR sealed', name='approved_version_sealed'),
        sa.CheckConstraint('number > 0 AND base_revision >= 0', name='version_numbers_valid'),
        sa.ForeignKeyConstraint(['period_id', 'source_version_id'], ['schedule_versions.period_id', 'schedule_versions.id'], name='fk_version_source'),
        sa.ForeignKeyConstraint(['period_id'], ['planning_periods.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('period_id', 'id', name='uq_version_period_id'),
        sa.UniqueConstraint('period_id', 'number', name='uq_version_number')
    )
    op.create_index(op.f('ix_schedule_versions_source_version_id'), 'schedule_versions', ['source_version_id'], unique=False)
    op.create_table('shifts',
        sa.Column('period_id', sa.Uuid(), nullable=False),
        sa.Column('id', sa.Text(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('required_skills', postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column('required_workers', sa.BigInteger(), nullable=False),
        sa.CheckConstraint("btrim(id) <> ''", name='shift_id_not_blank'),
        sa.CheckConstraint("date_trunc('minute', starts_at AT TIME ZONE 'UTC') = starts_at AT TIME ZONE 'UTC' AND date_trunc('minute', ends_at AT TIME ZONE 'UTC') = ends_at AT TIME ZONE 'UTC'", name='shift_whole_minutes'),
        sa.CheckConstraint('ends_at > starts_at', name='shift_interval_order'),
        sa.CheckConstraint('position >= 0', name='shift_position_nonnegative'),
        sa.CheckConstraint('required_workers > 0', name='staffing_positive'),
        sa.ForeignKeyConstraint(['period_id'], ['planning_periods.id'], ),
        sa.PrimaryKeyConstraint('period_id', 'id'),
        sa.UniqueConstraint('period_id', 'position', name='uq_shift_position')
    )
    op.create_table('workers',
        sa.Column('period_id', sa.Uuid(), nullable=False),
        sa.Column('id', sa.Text(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('skills', postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column('max_working_minutes', sa.BigInteger(), nullable=False),
        sa.CheckConstraint("btrim(id) <> ''", name='worker_id_not_blank'),
        sa.CheckConstraint('max_working_minutes >= 0', name='working_minutes_nonnegative'),
        sa.CheckConstraint('position >= 0', name='worker_position_nonnegative'),
        sa.ForeignKeyConstraint(['period_id'], ['planning_periods.id'], ),
        sa.PrimaryKeyConstraint('period_id', 'id'),
        sa.UniqueConstraint('period_id', 'position', name='uq_worker_position')
    )
    op.create_table('assignments',
        sa.Column('version_id', sa.Uuid(), nullable=False),
        sa.Column('worker_id', sa.Text(), nullable=False),
        sa.Column('shift_id', sa.Text(), nullable=False),
        sa.Column('period_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['period_id', 'shift_id'], ['shifts.period_id', 'shifts.id'], ),
        sa.ForeignKeyConstraint(['period_id', 'version_id'], ['schedule_versions.period_id', 'schedule_versions.id'], ),
        sa.ForeignKeyConstraint(['period_id', 'worker_id'], ['workers.period_id', 'workers.id'], ),
        sa.PrimaryKeyConstraint('version_id', 'worker_id', 'shift_id')
    )
    op.create_index(op.f('ix_assignments_period_id'), 'assignments', ['period_id'], unique=False)
    op.create_table('disruptions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('period_id', sa.Uuid(), nullable=False),
        sa.Column('source_version_id', sa.Uuid(), nullable=False),
        sa.Column('definition_snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("jsonb_typeof(definition_snapshot) = 'object'", name='disruption_snapshot_object'),
        sa.ForeignKeyConstraint(['period_id', 'source_version_id'], ['schedule_versions.period_id', 'schedule_versions.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('period_id', 'id', 'source_version_id', name='uq_disruption_source')
    )
    op.create_index(op.f('ix_disruptions_source_version_id'), 'disruptions', ['source_version_id'], unique=False)
    op.create_table('worker_availability',
        sa.Column('period_id', sa.Uuid(), nullable=False),
        sa.Column('worker_id', sa.Text(), nullable=False),
        sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("date_trunc('minute', starts_at AT TIME ZONE 'UTC') = starts_at AT TIME ZONE 'UTC' AND date_trunc('minute', ends_at AT TIME ZONE 'UTC') = ends_at AT TIME ZONE 'UTC'", name='availability_whole_minutes'),
        sa.CheckConstraint('ends_at > starts_at', name='availability_interval_order'),
        sa.ForeignKeyConstraint(['period_id', 'worker_id'], ['workers.period_id', 'workers.id'], ),
        sa.PrimaryKeyConstraint('period_id', 'worker_id', 'starts_at')
    )


    # Add these after both sides exist: the active pointer and disruption lineage
    # deliberately form foreign-key cycles.
    op.create_foreign_key('fk_period_active_version', 'planning_periods', 'schedule_versions',
                          ['id', 'active_version_id'], ['period_id', 'id'])
    op.create_foreign_key('fk_version_disruption', 'schedule_versions', 'disruptions',
                          ['period_id', 'disruption_id', 'source_version_id'],
                          ['period_id', 'id', 'source_version_id'])
    op.execute("""
        CREATE FUNCTION ss_guard_version() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'schedule versions cannot be deleted';
            END IF;
            IF OLD.sealed AND (
                (to_jsonb(NEW) - 'approved_at') IS DISTINCT FROM (to_jsonb(OLD) - 'approved_at')
                OR OLD.approved_at IS NOT NULL OR NEW.approved_at IS NULL
            ) THEN
                RAISE EXCEPTION 'sealed schedule content is immutable';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("CREATE TRIGGER guard_version BEFORE UPDATE OR DELETE ON schedule_versions "
               "FOR EACH ROW EXECUTE FUNCTION ss_guard_version()")
    op.execute("""
        CREATE FUNCTION ss_guard_assignment() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                IF EXISTS (SELECT 1 FROM schedule_versions WHERE id = OLD.version_id AND sealed) THEN
                    RAISE EXCEPTION 'sealed assignments are immutable';
                END IF;
            END IF;
            IF TG_OP <> 'DELETE' THEN
                IF EXISTS (SELECT 1 FROM schedule_versions WHERE id = NEW.version_id AND sealed) THEN
                    RAISE EXCEPTION 'sealed assignments are immutable';
                END IF;
                RETURN NEW;
            END IF;
            RETURN OLD;
        END $$
    """)
    op.execute("CREATE TRIGGER guard_assignment BEFORE INSERT OR UPDATE OR DELETE ON assignments "
               "FOR EACH ROW EXECUTE FUNCTION ss_guard_assignment()")
    op.execute("""
        CREATE FUNCTION ss_guard_disruption() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'disruption snapshots are immutable';
        END $$
    """)
    op.execute("CREATE TRIGGER guard_disruption BEFORE UPDATE OR DELETE ON disruptions "
               "FOR EACH ROW EXECUTE FUNCTION ss_guard_disruption()")
    op.execute("""
        CREATE FUNCTION ss_guard_active_version() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.active_version_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM schedule_versions WHERE id = NEW.active_version_id
                AND period_id = NEW.id AND sealed AND approved_at IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'active version must be sealed and explicitly approved';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("CREATE TRIGGER guard_active_version BEFORE UPDATE OF active_version_id ON planning_periods "
               "FOR EACH ROW EXECUTE FUNCTION ss_guard_active_version()")


def downgrade():
    op.drop_constraint('fk_period_active_version', 'planning_periods', type_='foreignkey')
    op.drop_constraint('fk_version_disruption', 'schedule_versions', type_='foreignkey')
    op.drop_table('worker_availability')
    op.drop_index(op.f('ix_disruptions_source_version_id'), table_name='disruptions')
    op.drop_table('disruptions')
    op.drop_index(op.f('ix_assignments_period_id'), table_name='assignments')
    op.drop_table('assignments')
    op.drop_table('workers')
    op.drop_table('shifts')
    op.drop_index(op.f('ix_schedule_versions_source_version_id'), table_name='schedule_versions')
    op.drop_table('schedule_versions')
    op.drop_table('planning_periods')
    for name in ('ss_guard_version', 'ss_guard_assignment', 'ss_guard_disruption', 'ss_guard_active_version'):
        op.execute(f'DROP FUNCTION {name}()')
