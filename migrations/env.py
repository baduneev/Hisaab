from alembic import context
from sqlalchemy import create_engine
from api.config import settings
from api.models import Base

config = context.config
if context.is_offline_mode():
    context.configure(url=settings.database_url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(settings.database_url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            if connection.dialect.name == "postgresql":
                # One migration run at a time: a second deploy waits here, then finds nothing left to do.
                connection.exec_driver_sql("SELECT pg_advisory_xact_lock(4832170)")
            context.run_migrations()
