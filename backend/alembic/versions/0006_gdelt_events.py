"""GDELT events and actors (#95).

Two new tables. ``gdelt_events`` is keyed by GDELT's GLOBALEVENTID, so re-ingesting a slice adds nothing; each event
links to the canonical record of its article. Downgrade drops both tables: the events are derived from the export
slices, which stay preserved as raw evidence and can be parsed again.
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_gdelt_events"
down_revision = "0005_news_map_indexes"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "gdelt_actors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("country_code", sa.String(length=3), nullable=True),
        sa.Column("type_code", sa.String(length=3), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_table(
        "gdelt_events",
        sa.Column("global_event_id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("record_id", sa.String(length=80), nullable=True),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("sqldate", sa.Integer(), nullable=True),
        sa.Column("date_added", sa.DateTime(timezone=True), nullable=True),
        sa.Column("event_code", sa.String(length=8), nullable=True),
        sa.Column("event_base_code", sa.String(length=8), nullable=True),
        sa.Column("event_root_code", sa.String(length=4), nullable=True),
        sa.Column("quad_class", sa.Integer(), nullable=True),
        sa.Column("goldstein", sa.Float(), nullable=True),
        sa.Column("avg_tone", sa.Float(), nullable=True),
        sa.Column("num_mentions", sa.Integer(), nullable=True),
        sa.Column("num_sources", sa.Integer(), nullable=True),
        sa.Column("num_articles", sa.Integer(), nullable=True),
        sa.Column("actor1_id", sa.Uuid(), nullable=True),
        sa.Column("actor2_id", sa.Uuid(), nullable=True),
        sa.Column("geo_type", sa.Integer(), nullable=True),
        sa.Column("geo_fullname", sa.String(length=255), nullable=True),
        sa.Column("geo_country", sa.String(length=2), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor1_id"], ["gdelt_actors.id"]),
        sa.ForeignKeyConstraint(["actor2_id"], ["gdelt_actors.id"]),
        sa.ForeignKeyConstraint(["record_id"], ["canonical_records.record_id"]),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"]),
        sa.PrimaryKeyConstraint("global_event_id"),
    )
    op.create_index("ix_gdelt_events_record_id", "gdelt_events", ["record_id"])
    op.create_index("ix_gdelt_events_date_added", "gdelt_events", ["date_added"])
    op.create_index("ix_gdelt_events_actor1_id", "gdelt_events", ["actor1_id"])
    op.create_index("ix_gdelt_events_actor2_id", "gdelt_events", ["actor2_id"])


def downgrade():
    for name in ("actor2_id", "actor1_id", "date_added", "record_id"):
        op.drop_index(f"ix_gdelt_events_{name}", table_name="gdelt_events")
    op.drop_table("gdelt_events")
    op.drop_table("gdelt_actors")
