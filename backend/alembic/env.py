from logging.config import fileConfig

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# The database URL comes from app settings (DATABASE_URL), not from alembic.ini,
# so secrets never get written into a tracked file.
from app.core.config import get_settings
from app.db.base import Base
import app.models.project  # noqa: F401  (registers the projects table on Base.metadata)
import app.models.script_version  # noqa: F401  (registers the script_versions table)
import app.models.user  # noqa: F401  (registers the users table on Base.metadata)
import app.models.video_job  # noqa: F401  (registers the video_jobs table)
import app.models.chat_message  # noqa: F401  (registers the chat_messages table)
import app.models.script_job  # noqa: F401  (registers the script_jobs table)
import app.models.usage_event  # noqa: F401  (registers the usage_events table)
import app.models.cache_entry  # noqa: F401  (registers the cache_entries table)
import app.models.library  # noqa: F401  (registers the library tables)

# Import model modules here so their tables register on Base.metadata.
target_metadata = Base.metadata
config.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
