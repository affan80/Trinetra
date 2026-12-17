"""Worldwide sources and plan-less collection jobs (live news map, Task 2; refs #67 #69).

Additive for ``sources``: five columns with server defaults, so existing rows read ``scope = 'WATCHLIST'``.
``collection_jobs.plan_id`` and ``profile_id`` become nullable, because a worldwide poll belongs to no watchlist plan.

Downgrade restores NOT NULL. It refuses, and changes nothing, while any plan-less job exists: those jobs are evidence
lineage (raw objects point at them) and are never deleted to make a downgrade fit.
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_worldwide_sources"
down_revision = "0002_derived_artefacts"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("sources") as batch:
        batch.add_column(sa.Column("scope", sa.String(length=20), server_default="WATCHLIST", nullable=False))
        batch.add_column(sa.Column("registry_id", sa.String(length=120), nullable=True))
        batch.add_column(sa.Column("poll_interval_s", sa.Integer(), server_default="600", nullable=False))
        batch.add_column(sa.Column("next_poll_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("consecutive_failures", sa.Integer(), server_default="0", nullable=False))
        batch.create_unique_constraint("uq_sources_registry_id", ["registry_id"])
    with op.batch_alter_table("collection_jobs") as batch:
        batch.alter_column("plan_id", existing_type=sa.Uuid(), nullable=True)
        batch.alter_column("profile_id", existing_type=sa.Uuid(), nullable=True)


def downgrade():
    planless = op.get_bind().execute(
        sa.text("SELECT count(*) FROM collection_jobs WHERE plan_id IS NULL OR profile_id IS NULL")
    ).scalar()
    if planless:
        raise RuntimeError(
            f"Cannot downgrade below 0003_worldwide_sources: {planless} plan-less collection jobs exist "
            "(worldwide polls). They are evidence lineage and are not deleted automatically."
        )
    with op.batch_alter_table("collection_jobs") as batch:
        batch.alter_column("profile_id", existing_type=sa.Uuid(), nullable=False)
        batch.alter_column("plan_id", existing_type=sa.Uuid(), nullable=False)
    with op.batch_alter_table("sources") as batch:
        batch.drop_constraint("uq_sources_registry_id", type_="unique")
        batch.drop_column("consecutive_failures")
        batch.drop_column("next_poll_at")
        batch.drop_column("poll_interval_s")
        batch.drop_column("registry_id")
        batch.drop_column("scope")
