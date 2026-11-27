"""A migration never loses what an earlier one stored (found in E6.2a: rebuilding a table on SQLite cascaded
the deletion of its children)."""
import sys
from pathlib import Path

from alembic import command
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src'))
from feid_quality.platform.persistence.engine import create_database_engine, sqlite_url  # noqa: E402
from feid_quality.platform.persistence.migrate import alembic_config, upgrade_to_head  # noqa: E402

NOW = '2026-11-27 00:00:00'


def test_upgrading_past_0006_keeps_every_test_step(tmp_path):
    engine = create_database_engine(sqlite_url(tmp_path / 'db.sqlite3'))
    config = alembic_config()
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, '0006')
        connection.execute(text("INSERT INTO projects (id, name, name_key, description, lifecycle_status, settings, version, "
                                "created_by, created_at, updated_by, updated_at) VALUES ('p', 'P', 'p', '', 'ACTIVE', '{}', 1, 'u', "
                                f"'{NOW}', 'u', '{NOW}')"))
        connection.execute(text("INSERT INTO test_specifications (id, project_id, title, preconditions, lifecycle_status, "
                                "version, priority, test_type, schema_ref, schema_version, attributes, tags, created_by, "
                                f"created_at, updated_by, updated_at) VALUES ('s', 'p', 'S', '', 'DRAFT', 1, 'MEDIUM', "
                                f"'FUNCTIONAL', 'test_case_istqb', 1, '{{}}', '[]', 'u', '{NOW}', 'u', '{NOW}')"))
        connection.execute(text("INSERT INTO test_steps (id, specification_id, position, action, expected, data, mapping) "
                                "VALUES ('t', 's', 0, 'a', 'b', '{}', '{}')"))
    upgrade_to_head(engine)
    with engine.connect() as connection:
        assert connection.execute(text('SELECT count(*) FROM test_steps')).scalar() == 1
        assert connection.execute(text("SELECT source FROM test_specifications WHERE id = 's'")).scalar() == 'MANUAL'
