"""Persist Google Maps synchronization schedules and status."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        "google_maps_syncs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("url", sa.String(2000), nullable=False),
        sa.Column("max_reviews", sa.Integer(), nullable=False, server_default="99999"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("next_run_at", sa.DateTime(timezone=True)),
        sa.Column("last_run_at", sa.DateTime(timezone=True)),
        sa.Column("last_status", sa.String(20), nullable=False, server_default="disabled"),
        sa.Column("last_imported", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_duplicates", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(500)),
        sa.Column("running", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("run_started_at", sa.DateTime(timezone=True)),
        sa.Column("run_token", sa.String(36)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_google_maps_syncs_company_id", "google_maps_syncs", ["company_id"])
    op.create_index("ix_google_maps_syncs_enabled", "google_maps_syncs", ["enabled"])
    op.create_index("ix_google_maps_syncs_next_run_at", "google_maps_syncs", ["next_run_at"])
    op.create_index("ix_google_maps_syncs_running", "google_maps_syncs", ["running"])

def downgrade() -> None:
    op.drop_table("google_maps_syncs")
