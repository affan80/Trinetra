"""NASA FIRMS fire detections (#96).

One new table. Each row is derived from a FIRMS CSV preserved as raw evidence (``evidence_id``), keyed by
``detection_key`` so a re-polled day adds nothing. Downgrade drops the table: the CSVs stay preserved as evidence and
can be parsed again.
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_fire_detections"
down_revision = "0006_gdelt_events"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "fire_detections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("detection_key", sa.String(length=80), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.String(length=40), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("satellite", sa.String(length=10), nullable=False),
        sa.Column("instrument", sa.String(length=10), nullable=True),
        sa.Column("confidence", sa.String(length=10), nullable=True),
        sa.Column("brightness", sa.Float(), nullable=True),
        sa.Column("frp", sa.Float(), nullable=True),
        sa.Column("daynight", sa.String(length=1), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180", name="ck_fire_detections_point"),
        sa.CheckConstraint("confidence IS NULL OR confidence IN ('low', 'nominal', 'high')",
                           name="ck_fire_detections_confidence"),
        sa.ForeignKeyConstraint(["evidence_id"], ["raw_objects.evidence_id"]),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("detection_key"),
    )
    op.create_index("ix_fire_detections_source_id", "fire_detections", ["source_id"])
    op.create_index("ix_fire_detections_evidence_id", "fire_detections", ["evidence_id"])
    op.create_index("ix_fire_detections_acquired_at", "fire_detections", ["acquired_at"])


def downgrade():
    for name in ("acquired_at", "evidence_id", "source_id"):
        op.drop_index(f"ix_fire_detections_{name}", table_name="fire_detections")
    op.drop_table("fire_detections")
