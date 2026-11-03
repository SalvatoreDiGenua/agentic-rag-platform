"""Read-only database diagnostics for Docker Compose and local runs.

Run: docker compose run --rm backend python -m app.database.check_connection
"""
import sys

from sqlalchemy import text

from ..dependencies.config import get_settings
from ..dependencies.database import get_engine


def main() -> int:
    try:
        settings = get_settings()
    except Exception as exc:
        print(f"Database configuration invalid ({type(exc).__name__}).", file=sys.stderr)
        return 2

    print(
        f"PostgreSQL target: {settings.postgres_host}:{settings.postgres_port}"
        f"/{settings.postgres_db} (user {settings.postgres_user})",
        flush=True,
    )
    try:
        with get_engine().connect() as connection:
            row = connection.execute(
                text("SELECT current_database(), current_user")
            ).one()
            vector_installed = connection.execute(
                text("SELECT EXISTS(SELECT 1 FROM pg_extension WHERE extname = 'vector')")
            ).scalar_one()
            tables = connection.execute(
                text(
                    "SELECT COUNT(*) FROM information_schema.tables "
                    "WHERE table_schema = 'public' "
                    "AND table_name IN ('documents', 'conversations')"
                )
            ).scalar_one()
        print(f"Connection OK: database={row[0]}, user={row[1]}")
        print(f"pgvector extension: {'installed' if vector_installed else 'MISSING'}")
        print(f"Core tables present: {tables}/2")
        return 0
    except Exception as exc:
        # Avoid printing full DSNs and secrets from chained DB exceptions.
        print(
            f"Connection FAILED ({type(exc).__name__}). "
            "Check 'docker compose logs db backend', the DB volume's "
            "original credentials, and the root .env file.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
