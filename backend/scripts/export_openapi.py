"""Write the OpenAPI schema to backend/openapi.json without a running server or database.

Usage: cd backend && uv run python scripts/export_openapi.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


def main() -> None:
    settings = Settings(
        ENV="test",
        DATABASE_URL="postgresql+asyncpg://openapi:openapi@localhost:5432/openapi",
        JWT_SECRET="openapi-export-only-secret-0123456789",
    )
    schema = create_app(settings).openapi()
    target = Path(__file__).resolve().parents[1] / "openapi.json"
    target.write_text(json.dumps(schema, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {target}")


if __name__ == "__main__":
    main()
