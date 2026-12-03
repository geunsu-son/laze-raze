from logging.config import fileConfig
import os
from pathlib import Path

from sqlalchemy import engine_from_config
from sqlalchemy import pool
from sqlalchemy.engine import URL

from alembic import context

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

from backend.database import Base

target_metadata = Base.metadata


def explicit_database_url() -> str:
    x_database_url = context.get_x_argument(as_dictionary=True).get("db_url")
    configured_url = config.get_main_option("sqlalchemy.url")
    database_path = os.environ.get("LAZE_DATABASE_PATH")
    if x_database_url:
        url = x_database_url
    elif configured_url:
        url = configured_url
    elif database_path:
        url = URL.create("sqlite", database=str(Path(database_path).expanduser().resolve())).render_as_string(hide_password=False)
    else:
        raise RuntimeError(
            "Alembic requires an explicit database URL: use -x db_url=sqlite:///... "
            "or set LAZE_DATABASE_PATH."
        )
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return url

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
    url = explicit_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    explicit_database_url()
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args={"timeout": 5},
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
