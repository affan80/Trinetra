"""Indexes for the live news map's read queries (review of plan Tasks 11-12).

- duplicate_cluster_members(record_id) and duplicate_clusters(representative_record_id): the map finds a record's
  clusters, and each cluster's representative, for every record in its window.
- canonical_records(coalesce(published_at, retrieved_at) DESC, record_id DESC): the map's newest-first order and
  keyset cursor over effective time.

Revision ID: 0005_news_map_indexes
Revises: 0004_record_placements
"""
import sqlalchemy as sa
from alembic import op

revision = "0005_news_map_indexes"
down_revision = "0004_record_placements"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_duplicate_cluster_members_record_id", "duplicate_cluster_members", ["record_id"])
    op.create_index("ix_duplicate_clusters_representative_record_id", "duplicate_clusters", ["representative_record_id"])
    op.create_index("ix_canonical_records_effective_time", "canonical_records",
                    [sa.text("coalesce(published_at, retrieved_at) DESC"), sa.text("record_id DESC")])


def downgrade():
    op.drop_index("ix_canonical_records_effective_time", table_name="canonical_records")
    op.drop_index("ix_duplicate_clusters_representative_record_id", table_name="duplicate_clusters")
    op.drop_index("ix_duplicate_cluster_members_record_id", table_name="duplicate_cluster_members")
