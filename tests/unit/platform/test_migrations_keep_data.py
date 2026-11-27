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


def test_upgrading_past_0006_and_0007_keeps_every_step(tmp_path):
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
    with engine.begin() as connection:   # 0007: an implementation with a step, linked to a v1 case
        config.attributes['connection'] = connection
        command.upgrade(config, '0007')
        connection.execute(text("INSERT INTO test_implementations (id, project_id, specification_id, specification_version, "
                                "version, linked_case_id, created_by, created_at, updated_by, updated_at) VALUES ('i', 'p', "
                                f"'s', 1, 1, 'v1-case', 'u', '{NOW}', 'u', '{NOW}')"))
        connection.execute(text("INSERT INTO implementation_steps (id, implementation_id, position, test_step_id, kind, "
                                "technical) VALUES ('is', 'i', 0, 't', 'HTTP', '{}')"))
    upgrade_to_head(engine)
    with engine.connect() as connection:
        assert connection.execute(text('SELECT count(*) FROM test_steps')).scalar() == 1
        assert connection.execute(text("SELECT source FROM test_specifications WHERE id = 's'")).scalar() == 'MANUAL'
        assert connection.execute(text('SELECT count(*) FROM implementation_steps')).scalar() == 1
        assert 'v1-case' in connection.execute(text("SELECT attributes FROM test_implementations WHERE id = 'i'")).scalar()
