"""Record placements for the live news map (plan Task 8, spec §7.3; refs #53).

A new, append-only table: many placements per canonical record, the newest shown. CHECK constraints keep every row
a valid point (both coordinates, in range) or an explicit UNPLACED row with no point.

Downgrade drops the table, so placements are lost; they are derived data and are recomputed by re-running the
placer over stored records (raw objects and records are untouched).
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_record_placements"
down_revision = "0003_worldwide_sources"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "record_placements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("record_id", sa.String(length=80), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("place_name", sa.String(length=200), nullable=True),
        sa.Column("country_code", sa.String(length=2), nullable=True),
        sa.Column("geonames_id", sa.Integer(), nullable=True),
        sa.Column("method", sa.String(length=20), nullable=False),
        sa.Column("precision", sa.String(length=10), nullable=True),
        sa.Column("evidence", sa.String(length=200), nullable=False),
        sa.Column("placer_version", sa.String(length=40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["record_id"], ["canonical_records.record_id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("method IN ('FEED_COORDINATES', 'DATELINE', 'TITLE', 'SUMMARY', 'UNPLACED')",
                           name="ck_record_placements_method"),
        sa.CheckConstraint("precision IS NULL OR precision IN ('EXACT', 'CITY', 'COUNTRY')",
                           name="ck_record_placements_precision"),
        sa.CheckConstraint("(latitude IS NULL) = (longitude IS NULL)", name="ck_record_placements_point_complete"),
        sa.CheckConstraint("latitude IS NULL OR (latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)",
                           name="ck_record_placements_point_range"),
        sa.CheckConstraint("(method = 'UNPLACED') = (latitude IS NULL)",
                           name="ck_record_placements_unplaced_has_no_point"),
    )
    op.create_index("ix_record_placements_record_id_created_at", "record_placements", ["record_id", "created_at"])


def downgrade():
    op.drop_index("ix_record_placements_record_id_created_at", table_name="record_placements")
    op.drop_table("record_placements")
