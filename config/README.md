# Configuration

Runtime configuration that is not tied to a Python package lives here.

```text
config/
  source_registry.yaml   # the one source list: backend, source check, crawler and discovery
```

`source_registry.yaml` is generated from `docs/source_registry.md` by
`scripts/import_source_registry.py`; verified feeds (`rss_urls`) and
`discovery_queries` are kept across rebuilds. `SOURCE_REGISTRY_PATH` overrides
the path the crawler reads.

### Syncing sources into the database

`python -m scripts.sync_sources [--registry PATH]` upserts every entry into the
`sources` table by its `id` (stored as `registry_id`). It never deletes: an
entry removed from the YAML is disabled. It never re-enables a source that is
disabled in the database (by an operator or by the worker after a robots block);
re-enable one on purpose with `--enable <id>`. Renaming an entry onto a name
another source holds fails before anything is written. The whole file is validated first, and
one bad entry means nothing is written.

Optional per-entry fields (kept across `import_source_registry.py` rebuilds):

| Field | Default | Meaning |
|---|---|---|
| `scope` | `WATCHLIST` | `WORLDWIDE` sources are polled continuously and shown to every signed-in user |
| `adapter` | `preferred_adapter`, lower case | a key of `backend/app/collectors/registry.py` `ADAPTERS`; `WATCHLIST` sources may also use `web`, `http`, `api` |
| `url` | first of `rss_urls` | the adapter endpoint (API adapters) |
| `poll_interval_s` | `600` | seconds between polls, at least 60 |
| `options` | `{}` | adapter options, merged into the source `config` |

Entries with `scope: WORLDWIDE` that are not in `docs/source_registry.md` are
kept when the YAML is rebuilt. Add a worldwide source only after
`python -m scripts.verify_worldwide_sources` shows it delivering items.

Every endpoint must be on `allowed_domains` (subdomains count). Its exact host
is added to the stored allowlist, because the SSRF guard matches exact hosts.

Package code should read these files through explicit paths or environment variables, not by assuming config lives inside `services/`.
