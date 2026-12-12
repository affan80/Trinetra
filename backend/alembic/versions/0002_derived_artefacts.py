"""Derived artefacts linked to original evidence (issue #45).

Additive: creates one table. Downgrade drops it, and with it every derived artefact *record*. The derived bytes
remain in the content-addressed object store, and the originals are untouched.
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_derived_artefacts"
down_revision = "0001_layer1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "derived_artefacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("artefact_id", sa.String(length=40), nullable=False),
        sa.Column("raw_object_id", sa.Uuid(), nullable=False),
        sa.Column("parent_artefact_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("processor", sa.String(length=100), nullable=False),
        sa.Column("processor_version", sa.String(length=40), nullable=False),
        sa.Column("parameters", sa.JSON(), nullable=False),
        sa.Column("object_uri", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("content_type", sa.String(length=150), nullable=False),
        sa.Column("content_length", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["parent_artefact_id"], ["derived_artefacts.id"]),
        sa.ForeignKeyConstraint(["raw_object_id"], ["raw_objects.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("artefact_id"),
    )
    op.create_index(op.f("ix_derived_artefacts_raw_object_id"), "derived_artefacts", ["raw_object_id"], unique=False)
    op.create_index(op.f("ix_derived_artefacts_sha256"), "derived_artefacts", ["sha256"], unique=False)


def downgrade():
    op.drop_index(op.f("ix_derived_artefacts_sha256"), table_name="derived_artefacts")
    op.drop_index(op.f("ix_derived_artefacts_raw_object_id"), table_name="derived_artefacts")
    op.drop_table("derived_artefacts")
