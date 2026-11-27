"""Alembic environment. Always run through `platform.persistence.migrate`, which hands over an open connection
and the complete MetaData in `config.attributes` (no alembic.ini, no URL in files).

This folder is deliberately not a Python package: it is only loaded by Alembic."""
from alembic import context

config = context.config
connection = config.attributes.get('connection')
if connection is None:
    raise RuntimeError('Run migrations through feid_quality.platform.persistence.migrate')

context.configure(
    connection=connection,
    target_metadata=config.attributes.get('target_metadata'),
    render_as_batch=connection.dialect.name == 'sqlite',  # SQLite cannot ALTER most constraints
    compare_type=True,
)
with context.begin_transaction():
    context.run_migrations()
