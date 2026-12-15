import logging
from logging.config import fileConfig

from alembic import context
from flask import current_app
from geoalchemy2 import alembic_helpers
from sqlalchemy import text

config = context.config

fileConfig(config.config_file_name)

logger = logging.getLogger("alembic.env")


def get_engine():
    """Return the SQLAlchemy database engine."""
    return current_app.extensions["migrate"].db.engine


def get_engine_url():
    """Return the database connection URL."""
    return get_engine().url.render_as_string(hide_password=False).replace("%", "%%")


config.set_main_option("sqlalchemy.url", get_engine_url())

target_db = current_app.extensions["migrate"].db


def get_metadata():
    """Return SQLAlchemy model metadata."""

    if hasattr(target_db, "metadatas"):
        return target_db.metadatas[None]

    return target_db.metadata


def run_migrations_offline():
    """Run migrations without a live database connection."""

    url = config.get_main_option("sqlalchemy.url")

    context.configure(
        url=url,
        target_metadata=get_metadata(),
        literal_binds=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    """Run migrations using a live database connection."""

    conf_args = dict(current_app.extensions["migrate"].configure_args)

    conf_args.update(
        {
            "include_object": alembic_helpers.include_object,
            "process_revision_directives": alembic_helpers.writer,
            "render_item": alembic_helpers.render_item,
        }
    )

    connectable = get_engine()

    with connectable.connect() as connection:
        with connection.begin():
            extension_tables = set(
                connection.execute(
                    text("""
                    SELECT relation.relname
                    FROM pg_class AS relation
                    JOIN pg_depend AS dependency
                        ON dependency.classid = 'pg_class'::regclass
                        AND dependency.objid = relation.oid
                        AND dependency.refclassid = 'pg_extension'::regclass
                        AND dependency.deptype = 'e'
                    WHERE relation.relkind IN ('r', 'p')
                        AND pg_table_is_visible(relation.oid)
                """)
                ).scalars()
            )

        def include_name(name, type_, parent_names):
            return (
                type_ != "table"
                or parent_names.get("schema_name") is not None
                or name not in extension_tables
            )

        context.configure(
            connection=connection,
            target_metadata=get_metadata(),
            include_name=include_name,
            **conf_args,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
