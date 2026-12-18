# ResolveAI development progress

## Phase 1, Step 3 — FastAPI installation and first endpoint

Completed on 2026-12-17.

- Reviewed `AGENTS.md` and the seven planning documents in `docs/Documents`.
- Verified the existing `backend/.venv` uses Python 3.13.5. Installed FastAPI 0.168.1 and Uvicorn 0.58.0. `pip check` passed.
- Added a minimal FastAPI application with `GET /health` to check that the backend can serve requests.
- Verified `GET /health` returned HTTP 200 and `{"status":"ok"}` over a running Uvicorn server. `/docs` served Swagger UI HTML, and `/openapi.json` listed `GET /health`.

From the repository root, install the dependencies in the existing virtual environment and start the local server in PowerShell.

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --reload-dir backend/app
```

Open [Swagger UI](http://127.0.0.1:8000/docs) to try the health endpoint.

## PostgreSQL and Alembic foundation

Completed on 2026-12-17.

- Started PostgreSQL 17 through Docker Compose. The service publishes its port on `127.0.0.1` and stores data in a named volume.
- Set up SQLAlchemy's shared model metadata and a PostgreSQL connection URL. Alembic loads the same `.env` settings as Compose for local development.
- Verified the container became healthy and SQLAlchemy connected to the configured database as the configured user. Alembic generated a temporary revision from the project template and `upgrade head` succeeded twice against PostgreSQL. The `alembic_version` table has no revision rows yet.

For a fresh setup, copy `.env.example` to `.env` and replace the password placeholder before starting PostgreSQL. Compose applies these credentials when it first initializes the database volume.

From the repository root, with Docker Desktop running:

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
docker compose up -d --wait postgres
.\backend\.venv\Scripts\python.exe -m alembic -c .\backend\alembic.ini upgrade head
```

## User model and first schema migration

Completed on 2026-12-18.

- Added the `users` model with a UUID primary key, full name, unique lowercase email, password hash, role, active status and timezone-aware timestamps.
- The role is a Python `StrEnum` backed by a database check constraint. The three allowed values are `admin`, `engineer` and `incident_manager`. The database defaults new users to `engineer`.
- Applied Alembic revision `75387930b503` to PostgreSQL. `alembic current` showed the revision at head, and `alembic check` reported no new upgrade operations.
- Verified an ORM insert, default values and database rejection of duplicate emails, uppercase emails and invalid roles. Rolled back all synthetic test records.

To apply the schema in a local environment:

```powershell
.\backend\.venv\Scripts\python.exe -m alembic -c .\backend\alembic.ini upgrade head
```

## User registration and password hashing

Completed on 2026-12-18.

- Added a shared SQLAlchemy engine and one database session per request using a FastAPI dependency. Corrected the local `.env` configuration path.
- Added `POST /auth/register` with validated full name, normalized email and a password of 12–128 characters. The endpoint assigns the engineer role and rejects client-supplied role fields.
- Passwords are hashed using Argon2id with independently generated salts. Public user responses exclude credentials, and validation error responses omit submitted values.
- Verified HTTP 201 registration, HTTP 409 duplicate and concurrent registrations, HTTP 422 invalid requests, OpenAPI response schemas, and persisted Argon2id hashes. Removed the synthetic accounts after testing. `pip check` passed.

Start the local backend using the command in the FastAPI milestone and use Swagger at `/docs` to try `POST /auth/register`.

## Next milestone

Implement login and JWT access and refresh tokens after confirmation.
