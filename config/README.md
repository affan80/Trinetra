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

Package code should read these files through explicit paths or environment variables, not by assuming config lives inside `services/`.
