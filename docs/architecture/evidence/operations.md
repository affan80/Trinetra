# Evidence operations

Run these from the repository root with `PYTHONPATH=.` set (the Docker image already has it). `DATABASE_URL` selects
the database. `AUTO_CREATE_SCHEMA` accepts `true/false`, `1/0`, `yes/no` or `on/off`; any other value stops startup.

## Schema migrations

The schema is created by Alembic, not by the application. The API only runs `create_all` at startup when
`AUTO_CREATE_SCHEMA` is true, which is the default for SQLite (development and tests) and false otherwise.
Docker Compose runs migrations before starting the API:

```bash
alembic -c backend/alembic.ini upgrade head      # apply all migrations
alembic -c backend/alembic.ini current           # show the database's revision
alembic -c backend/alembic.ini downgrade -1      # undo the latest migration
```

| Revision | Change | Downgrade |
|---|---|---|
| `0001_layer1` | Baseline: every table as of #45 | Drops all tables and PostgreSQL enum types (**destroys data**) |
| `0002_derived_artefacts` | Adds `derived_artefacts` | Drops the derived-artefact records. Their bytes stay in the object store, and originals are untouched |

Take a database backup before any downgrade.

### Adopting a database created before #45

Before #45, the API created tables at startup and Alembic was never run, so an existing database has tables but no
`alembic_version`. `upgrade head` stops with a message rather than failing halfway. Adopt it once:

```bash
alembic -c backend/alembic.ini stamp 0001_layer1   # record that the baseline schema is already present
alembic -c backend/alembic.ini upgrade head        # apply 0002 onwards
```

If the database was auto-created from the current models, which is likely for a SQLite development database, it
already has `derived_artefacts`. `upgrade head` then tells you to run `stamp head` instead:

```bash
alembic -c backend/alembic.ini stamp head
```

Only stamp a database that was created by this codebase's models. With Compose, run the two commands in a one-off
backend container (`docker compose run --rm backend alembic -c backend/alembic.ini stamp 0001_layer1`), then start
the stack.

## Integrity verification

```bash
python -m scripts.verify_evidence                         # uses RAW_OBJECT_ROOT, or MinIO when MINIO_ENDPOINT is set
python -m scripts.verify_evidence --object-root /var/lib/trinetra/raw
```

The command is read-only. It prints a JSON report (`checked`, `ok`, and the IDs that are `mismatch`, `missing` or
`unreadable`) and exits `1` if any object fails. Run it on a schedule and after restoring a backup.

| Result | Meaning | Action |
|---|---|---|
| `mismatch` | Stored bytes no longer match the recorded SHA-256 | Treat as tampering or storage corruption. Restore the object from backup. Never re-hash or edit the row |
| `missing` | The object is gone | Restore from backup |
| `unreadable` | The URI belongs to a different backend or volume than the one checked | Re-run against the right `--object-root` or MinIO settings |

Single item, through the API: `GET /api/v1/evidence/{evidence_id}/integrity`. Objects that cannot be read
(permissions, I/O or S3 errors) are reported as `unreadable` and logged; they do not stop the run.

### Corrupted object blocks collection

When a collection returns bytes whose object already exists but is corrupted, the store refuses to reuse it. The
collection job is marked `FAILED` and the API answers `503`. Every later collection of the same bytes fails the same
way until the object is fixed. Restore `<root>/<sha[:2]>/<sha>` (or `raw/<sha[:2]>/<sha>` in MinIO) from backup and
confirm with `python -m scripts.verify_evidence`. Do not delete the object to "unblock" collection: earlier evidence
rows point at it.

## Testing migrations against PostgreSQL

The migration tests run on SQLite by default. To also run them on PostgreSQL, point `TEST_POSTGRES_URL` at an
**empty, disposable** database. The tests drop and recreate its `public` schema.

```bash
TEST_POSTGRES_URL=postgresql+psycopg://user@localhost:5432/trinetra_test pytest backend/tests/test_migrations.py
```
