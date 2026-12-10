from alembic import context

from app.db import Base, database_engine
from app import academic_access, academic_models, academic_email, mil22_models, models, whatsapp_models  # Register the mapped tables.


engine = database_engine()
try:
    if context.is_offline_mode():
        context.configure(dialect_name=engine.dialect.name, target_metadata=Base.metadata,
                          literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
    else:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
finally:
    engine.dispose()
