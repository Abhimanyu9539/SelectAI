"""Alembic environment. The URL is `-x url=...` if given, else APP_DB_URL from the settings."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from selectai.appdb.models import Base
from selectai.config import get_settings

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

url = context.get_x_argument(as_dictionary=True).get("url") or get_settings().app_db_url

# Migrations run synchronously: the psycopg driver takes the same URL in sync and async mode.
engine = create_engine(url)
try:
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
finally:
    engine.dispose()
