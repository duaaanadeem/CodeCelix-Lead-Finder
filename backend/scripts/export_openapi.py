"""Export or verify the FastAPI OpenAPI schema against backend/docs/openapi.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402

OPENAPI_PATH = BACKEND_DIR / "docs" / "openapi.json"
_LEGACY_DECIMAL_PATTERN = r"^(?!^[-+.]*$)[+-]?0*\d*\.?\d*$"


def _normalize_openapi_schema(node: object) -> object:
    if isinstance(node, dict):
        if (
            node.get("type") == "string"
            and node.get("pattern") == _LEGACY_DECIMAL_PATTERN
        ):
            return {
                key: _normalize_openapi_schema(value)
                for key, value in node.items()
                if key != "pattern"
            }
        return {
            key: _normalize_openapi_schema(value)
            for key, value in node.items()
        }
    if isinstance(node, list):
        return [_normalize_openapi_schema(item) for item in node]
    return node


def build_openapi_schema() -> dict:
    return _normalize_openapi_schema(app.openapi())


def render_openapi_json() -> str:
    schema = build_openapi_schema()
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export or verify OpenAPI schema JSON.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify that backend/docs/openapi.json matches the current FastAPI app.",
    )
    args = parser.parse_args(argv)

    rendered = render_openapi_json()

    if args.check:
        if not OPENAPI_PATH.exists():
            print(f"Missing OpenAPI spec at {OPENAPI_PATH}. Run python scripts/export_openapi.py", file=sys.stderr)
            return 1
        existing = OPENAPI_PATH.read_text(encoding="utf-8")
        if existing != rendered:
            print(
                f"OpenAPI spec at {OPENAPI_PATH} is out of date. Run python scripts/export_openapi.py",
                file=sys.stderr,
            )
            return 1
        print(f"OpenAPI spec is up to date ({OPENAPI_PATH}).")
        return 0

    OPENAPI_PATH.parent.mkdir(parents=True, exist_ok=True)
    OPENAPI_PATH.write_text(rendered, encoding="utf-8")
    print(f"Exported OpenAPI spec to {OPENAPI_PATH}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
