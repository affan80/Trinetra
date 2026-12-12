"""Baseline schema: every table as of the first real migration (issue #45; replaces the create_all stub).

Revision id kept as 0001_layer1 so a database already stamped by the old stub stays on the same chain.
An existing database created by Base.metadata.create_all at this schema is adopted with
alembic -c backend/alembic.ini stamp 0001_layer1 (see docs/architecture/evidence/operations.md).
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_layer1"
down_revision = None
branch_labels = None
depends_on = None

ADOPT_HINT = (
    "This database already has TRINETRA tables but no Alembic version: it was created by create_all at startup. "
    "Adopt it once with `alembic -c backend/alembic.ini stamp 0001_layer1`, then run "
    "`alembic -c backend/alembic.ini upgrade head`. See docs/architecture/evidence/operations.md."
)
ADOPT_CURRENT_HINT = (
    "This database already has the current TRINETRA schema (including derived_artefacts) but no Alembic version: "
    "it was created by create_all at startup. Adopt it once with `alembic -c backend/alembic.ini stamp head`. "
    "See docs/architecture/evidence/operations.md."
)

ENUM_TYPES = ['entitytype', 'role', 'priority', 'watchliststatus', 'keywordkind', 'clusterstatus', 'qualitystatus']


def upgrade():
    # Stop with instructions instead of failing halfway on "table already exists".
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if "derived_artefacts" in existing:
        raise RuntimeError(ADOPT_CURRENT_HINT)
    if {"users", "watchlists", "raw_objects"} & existing:
        raise RuntimeError(ADOPT_HINT)
    op.create_table('collection_policies',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('max_attempts', sa.Integer(), nullable=False),
    sa.Column('backoff_seconds', sa.Integer(), nullable=False),
    sa.Column('max_jobs_per_run', sa.Integer(), nullable=False),
    sa.Column('config', sa.JSON(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.create_table('collector_workers',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('worker_name', sa.String(length=150), nullable=False),
    sa.Column('adapter_names', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('last_heartbeat_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('worker_name')
    )
    op.create_table('entities',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('type', sa.Enum('PERSON', 'ORGANISATION', 'LOCATION', 'ASSET', 'FACILITY', 'SYSTEM', 'EVENT', 'OTHER', name='entitytype'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('locations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('country', sa.String(length=100), nullable=False),
    sa.Column('region', sa.String(length=100), nullable=False),
    sa.Column('city', sa.String(length=100), nullable=False),
    sa.Column('latitude', sa.Float(), nullable=True),
    sa.Column('longitude', sa.Float(), nullable=True),
    sa.Column('location_type', sa.String(length=40), nullable=False),
    sa.Column('precision', sa.String(length=40), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('sources',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('source_class', sa.String(length=40), nullable=False),
    sa.Column('adapter_name', sa.String(length=100), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('allowed_domains', sa.JSON(), nullable=False),
    sa.Column('config', sa.JSON(), nullable=False),
    sa.Column('rate_limit_per_minute', sa.Integer(), nullable=False),
    sa.Column('cooldown_seconds', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.create_table('users',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('password_hash', sa.String(length=512), nullable=False),
    sa.Column('role', sa.Enum('ADMIN', 'ANALYST', 'VIEWER', name='role'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_users_email'), 'users', ['email'], unique=True)
    op.create_table('entity_aliases',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('entity_id', sa.Uuid(), nullable=False),
    sa.Column('value', sa.String(length=255), nullable=False),
    sa.ForeignKeyConstraint(['entity_id'], ['entities.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('robots_cache',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('source_id', sa.Uuid(), nullable=False),
    sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('allowed', sa.Boolean(), nullable=False),
    sa.Column('raw_hash', sa.String(length=64), nullable=False),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('source_id')
    )
    op.create_table('source_checkpoints',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('source_id', sa.Uuid(), nullable=False),
    sa.Column('cursor', sa.JSON(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('source_id')
    )
    op.create_table('source_health',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('source_id', sa.Uuid(), nullable=False),
    sa.Column('state', sa.String(length=30), nullable=False),
    sa.Column('consecutive_failures', sa.Integer(), nullable=False),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('last_checked_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('source_id')
    )
    op.create_table('watchlists',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('objective', sa.Text(), nullable=False),
    sa.Column('priority', sa.Enum('LOW', 'MEDIUM', 'HIGH', 'CRITICAL', name='priority'), nullable=False),
    sa.Column('status', sa.Enum('DRAFT', 'VALIDATED', 'ACTIVE', 'PAUSED', 'ERROR', 'ARCHIVED', name='watchliststatus'), nullable=False),
    sa.Column('refresh_interval_minutes', sa.Integer(), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('alert_rules',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('watchlist_id', sa.Uuid(), nullable=False),
    sa.Column('type', sa.String(length=60), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('threshold', sa.Float(), nullable=True),
    sa.Column('config', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('audit_logs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('event_type', sa.String(length=80), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=True),
    sa.Column('watchlist_id', sa.Uuid(), nullable=True),
    sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False),
    sa.Column('old_value', sa.JSON(), nullable=True),
    sa.Column('new_value', sa.JSON(), nullable=True),
    sa.Column('metadata_json', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('canonical_records',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('record_id', sa.String(length=80), nullable=False),
    sa.Column('evidence_id', sa.String(length=80), nullable=False),
    sa.Column('source_id', sa.Uuid(), nullable=True),
    sa.Column('watchlist_id', sa.Uuid(), nullable=True),
    sa.Column('record_type', sa.String(length=40), nullable=False),
    sa.Column('canonical_url', sa.Text(), nullable=True),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('plain_text', sa.Text(), nullable=False),
    sa.Column('primary_language', sa.String(length=12), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('retrieved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('sha256', sa.String(length=64), nullable=True),
    sa.Column('processing_quality', sa.JSON(), nullable=False),
    sa.Column('content_blocks', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], ),
    sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_canonical_records_record_id'), 'canonical_records', ['record_id'], unique=True)
    op.create_index(op.f('ix_canonical_records_sha256'), 'canonical_records', ['sha256'], unique=False)
    op.create_table('monitoring_profiles',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('watchlist_id', sa.Uuid(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.Column('generated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('watchlist_id', 'version')
    )
    op.create_table('watchlist_entities',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('watchlist_id', sa.Uuid(), nullable=False),
    sa.Column('entity_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['entity_id'], ['entities.id'], ),
    sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('watchlist_keywords',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('watchlist_id', sa.Uuid(), nullable=False),
    sa.Column('value', sa.String(length=255), nullable=False),
    sa.Column('kind', sa.Enum('INCLUDE', 'EXCLUDE', name='keywordkind'), nullable=False),
    sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('watchlist_languages',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('watchlist_id', sa.Uuid(), nullable=False),
    sa.Column('code', sa.String(length=10), nullable=False),
    sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('watchlist_locations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('watchlist_id', sa.Uuid(), nullable=False),
    sa.Column('location_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ),
    sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('watchlist_sources',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('watchlist_id', sa.Uuid(), nullable=False),
    sa.Column('source_class', sa.String(length=40), nullable=False),
    sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('watchlist_subjects',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('watchlist_id', sa.Uuid(), nullable=False),
    sa.Column('value', sa.String(length=255), nullable=False),
    sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('collection_plans',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('profile_id', sa.Uuid(), nullable=False),
    sa.Column('source_id', sa.Uuid(), nullable=False),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('policy', sa.JSON(), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['profile_id'], ['monitoring_profiles.id'], ),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('duplicate_clusters',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('cluster_type', sa.String(length=40), nullable=False),
    sa.Column('representative_record_id', sa.String(length=80), nullable=False),
    sa.Column('member_count', sa.Integer(), nullable=False),
    sa.Column('status', sa.Enum('ACTIVE', 'MERGED', 'SPLIT', name='clusterstatus'), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('explanation', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['representative_record_id'], ['canonical_records.record_id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('duplicate_overrides',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('record_a_id', sa.String(length=80), nullable=False),
    sa.Column('record_b_id', sa.String(length=80), nullable=False),
    sa.Column('override_type', sa.String(length=40), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['record_a_id'], ['canonical_records.record_id'], ),
    sa.ForeignKeyConstraint(['record_b_id'], ['canonical_records.record_id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('generated_queries',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('profile_id', sa.Uuid(), nullable=False),
    sa.Column('query', sa.Text(), nullable=False),
    sa.Column('language', sa.String(length=10), nullable=False),
    sa.Column('method', sa.String(length=80), nullable=False),
    sa.Column('generated_from', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['profile_id'], ['monitoring_profiles.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('record_fingerprints',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('record_id', sa.String(length=80), nullable=False),
    sa.Column('raw_sha256', sa.String(length=64), nullable=True),
    sa.Column('normalized_text_hash', sa.String(length=64), nullable=False),
    sa.Column('language', sa.String(length=12), nullable=True),
    sa.Column('fingerprint_version', sa.String(length=40), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['record_id'], ['canonical_records.record_id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_record_fingerprints_normalized_text_hash'), 'record_fingerprints', ['normalized_text_hash'], unique=False)
    op.create_index(op.f('ix_record_fingerprints_raw_sha256'), 'record_fingerprints', ['raw_sha256'], unique=False)
    op.create_index(op.f('ix_record_fingerprints_record_id'), 'record_fingerprints', ['record_id'], unique=True)
    op.create_table('record_quality',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('record_id', sa.String(length=80), nullable=False),
    sa.Column('status', sa.Enum('VALID', 'LOW_CONTENT', 'EMPTY', 'BOILERPLATE', 'ERROR_PAGE', 'CAPTCHA', 'LOGIN_REQUIRED', 'CORRUPT', 'PARTIAL', 'UNSUPPORTED', name='qualitystatus'), nullable=False),
    sa.Column('quality_score', sa.Float(), nullable=False),
    sa.Column('quality_version', sa.String(length=40), nullable=False),
    sa.Column('components', sa.JSON(), nullable=False),
    sa.Column('flags', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['record_id'], ['canonical_records.record_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('record_id')
    )
    op.create_table('record_similarities',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('record_a_id', sa.String(length=80), nullable=False),
    sa.Column('record_b_id', sa.String(length=80), nullable=False),
    sa.Column('similarity_type', sa.String(length=40), nullable=False),
    sa.Column('similarity_score', sa.Float(), nullable=False),
    sa.Column('signals', sa.JSON(), nullable=False),
    sa.Column('decision', sa.String(length=40), nullable=False),
    sa.Column('decision_version', sa.String(length=40), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['record_a_id'], ['canonical_records.record_id'], ),
    sa.ForeignKeyConstraint(['record_b_id'], ['canonical_records.record_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('record_a_id', 'record_b_id', 'decision_version')
    )
    op.create_table('collection_jobs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('profile_id', sa.Uuid(), nullable=False),
    sa.Column('source_id', sa.Uuid(), nullable=False),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('query', sa.Text(), nullable=False),
    sa.Column('language', sa.String(length=10), nullable=False),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.Column('scheduled_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('dispatched_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['plan_id'], ['collection_plans.id'], ),
    sa.ForeignKeyConstraint(['profile_id'], ['monitoring_profiles.id'], ),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_collection_jobs_fingerprint'), 'collection_jobs', ['fingerprint'], unique=True)
    op.create_table('collection_schedules',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('interval_seconds', sa.Integer(), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('next_run_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['plan_id'], ['collection_plans.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('plan_id')
    )
    op.create_table('duplicate_cluster_members',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('cluster_id', sa.Uuid(), nullable=False),
    sa.Column('record_id', sa.String(length=80), nullable=False),
    sa.Column('relationship_type', sa.String(length=40), nullable=False),
    sa.Column('similarity_score', sa.Float(), nullable=False),
    sa.Column('detection_method', sa.String(length=60), nullable=False),
    sa.Column('decision_version', sa.String(length=40), nullable=False),
    sa.Column('explanation', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['cluster_id'], ['duplicate_clusters.id'], ),
    sa.ForeignKeyConstraint(['record_id'], ['canonical_records.record_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('cluster_id', 'record_id')
    )
    op.create_table('collection_attempts',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('job_id', sa.Uuid(), nullable=False),
    sa.Column('attempt_number', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('error_code', sa.String(length=80), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['job_id'], ['collection_jobs.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('raw_objects',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('evidence_id', sa.String(length=40), nullable=False),
    sa.Column('job_id', sa.Uuid(), nullable=False),
    sa.Column('source_id', sa.Uuid(), nullable=False),
    sa.Column('watchlist_id', sa.Uuid(), nullable=True),
    sa.Column('profile_version', sa.Integer(), nullable=True),
    sa.Column('source_url', sa.Text(), nullable=False),
    sa.Column('final_url', sa.Text(), nullable=False),
    sa.Column('adapter_type', sa.String(length=40), nullable=False),
    sa.Column('object_uri', sa.Text(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('content_type', sa.String(length=150), nullable=False),
    sa.Column('content_length', sa.Integer(), nullable=False),
    sa.Column('http_status', sa.Integer(), nullable=False),
    sa.Column('etag', sa.String(length=255), nullable=True),
    sa.Column('last_modified', sa.String(length=255), nullable=True),
    sa.Column('retrieved_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('malware_status', sa.String(length=30), nullable=False),
    sa.Column('collector_version', sa.String(length=40), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['collection_jobs.id'], ),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], ),
    sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('evidence_id')
    )
    op.create_index(op.f('ix_raw_objects_sha256'), 'raw_objects', ['sha256'], unique=False)
    op.create_table('collection_provenance',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('raw_object_id', sa.Uuid(), nullable=False),
    sa.Column('job_id', sa.Uuid(), nullable=False),
    sa.Column('source_id', sa.Uuid(), nullable=False),
    sa.Column('collector_id', sa.String(length=100), nullable=False),
    sa.Column('collector_version', sa.String(length=40), nullable=False),
    sa.Column('adapter_type', sa.String(length=40), nullable=False),
    sa.Column('requested_url', sa.Text(), nullable=False),
    sa.Column('final_url', sa.Text(), nullable=False),
    sa.Column('redirect_chain', sa.JSON(), nullable=False),
    sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('http_headers_sanitized', sa.JSON(), nullable=False),
    sa.Column('collection_method', sa.String(length=40), nullable=False),
    sa.Column('checkpoint_before', sa.JSON(), nullable=False),
    sa.Column('checkpoint_after', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['collection_jobs.id'], ),
    sa.ForeignKeyConstraint(['raw_object_id'], ['raw_objects.id'], ),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], ),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade():
    op.drop_table('collection_provenance')
    op.drop_index(op.f('ix_raw_objects_sha256'), table_name='raw_objects')
    op.drop_table('raw_objects')
    op.drop_table('collection_attempts')
    op.drop_table('duplicate_cluster_members')
    op.drop_table('collection_schedules')
    op.drop_index(op.f('ix_collection_jobs_fingerprint'), table_name='collection_jobs')
    op.drop_table('collection_jobs')
    op.drop_table('record_similarities')
    op.drop_table('record_quality')
    op.drop_index(op.f('ix_record_fingerprints_record_id'), table_name='record_fingerprints')
    op.drop_index(op.f('ix_record_fingerprints_raw_sha256'), table_name='record_fingerprints')
    op.drop_index(op.f('ix_record_fingerprints_normalized_text_hash'), table_name='record_fingerprints')
    op.drop_table('record_fingerprints')
    op.drop_table('generated_queries')
    op.drop_table('duplicate_overrides')
    op.drop_table('duplicate_clusters')
    op.drop_table('collection_plans')
    op.drop_table('watchlist_subjects')
    op.drop_table('watchlist_sources')
    op.drop_table('watchlist_locations')
    op.drop_table('watchlist_languages')
    op.drop_table('watchlist_keywords')
    op.drop_table('watchlist_entities')
    op.drop_table('monitoring_profiles')
    op.drop_index(op.f('ix_canonical_records_sha256'), table_name='canonical_records')
    op.drop_index(op.f('ix_canonical_records_record_id'), table_name='canonical_records')
    op.drop_table('canonical_records')
    op.drop_table('audit_logs')
    op.drop_table('alert_rules')
    op.drop_table('watchlists')
    op.drop_table('source_health')
    op.drop_table('source_checkpoints')
    op.drop_table('robots_cache')
    op.drop_table('entity_aliases')
    op.drop_index(op.f('ix_users_email'), table_name='users')
    op.drop_table('users')
    op.drop_table('sources')
    op.drop_table('locations')
    op.drop_table('entities')
    op.drop_table('collector_workers')
    op.drop_table('collection_policies')
    # PostgreSQL keeps enum types after their tables are dropped.
    if op.get_bind().dialect.name == "postgresql":
        for name in ENUM_TYPES:
            sa.Enum(name=name).drop(op.get_bind(), checkfirst=True)
