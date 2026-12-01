"""Track planning edits independently of approval and preserve retired identifiers."""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("planning_periods", sa.Column("input_revision", sa.BigInteger(), nullable=False, server_default="0"))
    op.create_check_constraint("input_revision_nonnegative", "planning_periods", "input_revision >= 0")
    op.add_column("schedule_versions", sa.Column("input_revision", sa.BigInteger(), nullable=False, server_default="0"))
    op.create_check_constraint("version_input_revision_nonnegative", "schedule_versions", "input_revision >= 0")
    for table, singular in (("workers", "worker"), ("shifts", "shift")):
        op.add_column(table, sa.Column("included", sa.Boolean(), nullable=False, server_default="true"))
        # Document order can change while stable historical identifiers remain.
        op.drop_constraint(f"uq_{singular}_position", table, type_="unique")
        op.create_index(f"ix_{singular}_position", table, ["period_id", "position"])


def downgrade():
    for table, singular in (("workers", "worker"), ("shifts", "shift")):
        op.drop_index(f"ix_{singular}_position", table_name=table)
        op.create_unique_constraint(f"uq_{singular}_position", table, ["period_id", "position"])
        op.drop_column(table, "included")
    op.drop_constraint("version_input_revision_nonnegative", "schedule_versions", type_="check")
    op.drop_column("schedule_versions", "input_revision")
    op.drop_constraint("input_revision_nonnegative", "planning_periods", type_="check")
    op.drop_column("planning_periods", "input_revision")
