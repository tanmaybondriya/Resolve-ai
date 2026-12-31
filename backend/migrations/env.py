from alembic import context
from sqlalchemy import create_engine, pool

from app.database.base import Base
from app.database.config import get_database_url
# Import models so their tables are registered in Base.metadata for autogenerate.
from app.modules.auth.models import AuthSession
from app.modules.incidents.models import Incident
from app.modules.knowledge.models import KnowledgeDocument, KnowledgeChunk
from app.modules.logs.models import LogUpload
from app.modules.users.models import User


def run_migrations_offline() -> None:
    context.configure(
        url=get_database_url(), target_metadata=Base.metadata, literal_binds=True
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(get_database_url(), poolclass=pool.NullPool)

    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
