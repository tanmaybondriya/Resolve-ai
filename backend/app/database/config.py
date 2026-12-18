import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL


def get_database_url() -> URL:
    load_dotenv(Path(__file__).resolve().parents[3] / ".env")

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
