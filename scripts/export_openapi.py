"""Write (or check) the committed OpenAPI contract for /api/v1 (issue #41).

    python -m scripts.export_openapi           # regenerate contracts/openapi/v1.json
    python -m scripts.export_openapi --check   # exit 1 if the committed snapshot is stale
"""
import json
import os
import sys
from pathlib import Path

SNAPSHOT = Path(__file__).resolve().parent.parent / "contracts" / "openapi" / "v1.json"


def render(app) -> str:
    return json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    os.environ.setdefault("TESTING", "true")
    from backend.app.main import app

    current = render(app)
    if "--check" in argv:
        if not SNAPSHOT.exists() or SNAPSHOT.read_text(encoding="utf-8") != current:
            print(f"{SNAPSHOT} is stale: run `python -m scripts.export_openapi` and commit the diff", file=sys.stderr)
            return 1
        print("OpenAPI snapshot is current")
        return 0
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_text(current, encoding="utf-8")
    print(f"wrote {SNAPSHOT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
