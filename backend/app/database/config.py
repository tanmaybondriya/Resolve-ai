import os

from sqlalchemy import URL

from app.core.config import load_environment


def get_database_url() -> URL:
    load_environment()

    required = ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise RuntimeError(
            f"Set these PostgreSQL variables in .env or your environment: {', '.join(missing)}"
        )

    return URL.create(
        "postgresql+psycopg",
        username=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        host="127.0.0.1",
        port=int(os.getenv("POSTGRES_PORT") or "5432"),
        database=os.environ["POSTGRES_DB"],
    )
