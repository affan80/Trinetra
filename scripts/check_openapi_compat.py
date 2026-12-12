"""Report breaking changes between two OpenAPI documents (issue #41).

    python -m scripts.check_openapi_compat OLD.json NEW.json

Within one API major version only additive changes are allowed
(docs/architecture/compatibility-and-versioning.md). This flags:

- a removed operation (path + method);
- a parameter that is new and required, or that changed from optional to required;
- a request body that became required.

Response-shape changes are not detected yet: most /api/v1 responses are untyped in the OpenAPI document.
Typed response models are added per domain as each one is refactored (see the domain boundaries doc).
"""
import json
import sys

METHODS = {"get", "put", "post", "delete", "patch", "options", "head", "trace"}


def _operations(spec):
    for path, item in (spec.get("paths") or {}).items():
        for method, operation in item.items():
            if method in METHODS:
                yield f"{method.upper()} {path}", operation or {}


def _params(operation):
    return {(p.get("name"), p.get("in")): bool(p.get("required")) for p in operation.get("parameters", [])}


def breaking_changes(old: dict, new: dict) -> list[str]:
    new_ops = dict(_operations(new))
    problems = []
    for key, old_op in _operations(old):
        if key not in new_ops:
            problems.append(f"removed operation: {key}")
            continue
        new_op = new_ops[key]
        old_params = _params(old_op)
        for (name, location), required in _params(new_op).items():
            if required and not old_params.get((name, location), False):
                problems.append(f"parameter {name} ({location}) on {key} is now required")
        old_body = bool((old_op.get("requestBody") or {}).get("required"))
        new_body = bool((new_op.get("requestBody") or {}).get("required"))
        if new_body and not old_body:
            problems.append(f"request body on {key} is now required")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8") as old_file, open(argv[1], encoding="utf-8") as new_file:
        problems = breaking_changes(json.load(old_file), json.load(new_file))
    for problem in problems:
        print(problem)
    print(f"{len(problems)} breaking change(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
