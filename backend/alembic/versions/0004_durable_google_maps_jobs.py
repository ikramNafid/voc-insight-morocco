"""Add durable leases and Apify resume metadata for Google Maps jobs."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("import_jobs", sa.Column("google_maps_sync_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_import_jobs_google_maps_sync_id", "import_jobs", "google_maps_syncs",
        ["google_maps_sync_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index("ix_import_jobs_google_maps_sync_id", "import_jobs", ["google_maps_sync_id"])
    op.add_column("import_jobs", sa.Column("lease_token", sa.String(36), nullable=True))
    op.add_column("import_jobs", sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("import_jobs", sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"))
    op.create_index("ix_import_jobs_lease_expires_at", "import_jobs", ["lease_expires_at"])
    op.add_column("google_maps_syncs", sa.Column("active_job_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_google_maps_syncs_active_job_id", "google_maps_syncs", "import_jobs",
        ["active_job_id"], ["id"], ondelete="SET NULL",
    )
    op.add_column("google_maps_syncs", sa.Column("last_review_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("google_maps_syncs", sa.Column("run_uncertain", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("import_jobs", sa.Column("apify_start_uncertain", sa.Boolean(), nullable=False, server_default=sa.false()))
    # Old automatic runs did not persist their Apify run ID. Fail closed instead
    # of launching a new Actor after upgrade while one of those runs may be active.
    op.execute(sa.text("""
        UPDATE google_maps_syncs
        SET running = false, run_started_at = NULL, run_token = NULL,
            run_uncertain = true, last_status = 'failed',
            last_error = 'État Apify incertain après mise à jour. Vérifiez les runs Apify avant une nouvelle synchronisation.',
            next_run_at = NULL
        WHERE running = true
    """))
    # The old manual API stored apify_run_id in report before handing work to BackgroundTasks.
    op.execute(sa.text("""
        UPDATE import_jobs
        SET lease_expires_at = CURRENT_TIMESTAMP
        WHERE file_type = 'google_maps' AND status = 'processing'
    """))


def downgrade() -> None:
    op.drop_column("google_maps_syncs", "last_review_at")
    op.drop_column("google_maps_syncs", "run_uncertain")
    op.drop_column("import_jobs", "apify_start_uncertain")
    op.drop_constraint("fk_google_maps_syncs_active_job_id", "google_maps_syncs", type_="foreignkey")
    op.drop_column("google_maps_syncs", "active_job_id")
    op.drop_index("ix_import_jobs_lease_expires_at", table_name="import_jobs")
    op.drop_column("import_jobs", "attempt_count")
    op.drop_column("import_jobs", "lease_expires_at")
    op.drop_column("import_jobs", "lease_token")
    op.drop_index("ix_import_jobs_google_maps_sync_id", table_name="import_jobs")
    op.drop_constraint("fk_import_jobs_google_maps_sync_id", "import_jobs", type_="foreignkey")
    op.drop_column("import_jobs", "google_maps_sync_id")
