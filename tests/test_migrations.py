"""Alembic migrations must build the schema from empty.

Run: .\\venv\\Scripts\\python.exe tests\\test_migrations.py

This runs the real ``alembic upgrade head`` against a throwaway database, which is
the only place the migration path is exercised: the application and every other
suite use ``db.init_db()`` -> ``metadata.create_all()``. A broken revision could
therefore ship unnoticed.

It did. Revision 0001 called ``metadata.create_all()``, which creates every table
in the *current* metadata, so each table added later (agents, ssh_hosts, sites,
action_approvals, settings, settings_events) was created twice and a fresh deploy
died with "relation agents already exists" while the app container crash-looped.
"""

import os
import pathlib
import re
import subprocess
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

# Point the run at a throwaway database BEFORE importing db, which reads
# DATABASE_URL at import time.
TMP_DIR = tempfile.mkdtemp(prefix="ascendplatform-migrations-")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(TMP_DIR, "migrated.db").replace("\\", "/")

import sqlalchemy as sa  # noqa: E402

import db  # noqa: E402


def _alembic(*args):
    """Run an alembic command in a subprocess, so it sees this DATABASE_URL."""
    result = subprocess.run(
        [sys.executable, "-m", "alembic"] + list(args),
        cwd=REPO_ROOT,
        env=dict(os.environ),
        capture_output=True,
        text=True,
    )
    output = (result.stdout or "") + (result.stderr or "")
    for line in output.splitlines():
        if "Running upgrade" in line or "Running downgrade" in line:
            print("  " + line.strip())
    return result, output


def _tables():
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    return set(sa.inspect(engine).get_table_names()) - {"alembic_version"}


def test_revision_ids_fit_the_version_column():
    """Every revision id must fit Alembic's ``alembic_version.version_num``.

    Alembic creates that column as ``VARCHAR(32)``. SQLite ignores the length, so a
    33-character revision passed every local suite - then PostgreSQL rejected the
    version update, rolled the whole upgrade back and the app container exited with
    a 502 behind Caddy. This catches the next one before it reaches a deploy.
    """
    versions = pathlib.Path(REPO_ROOT) / "alembic" / "versions"
    too_long = []
    for path in sorted(versions.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        match = re.search(r'^revision\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
        if match and len(match.group(1)) > 32:
            too_long.append("%s (%d characters)" % (match.group(1), len(match.group(1))))
    assert not too_long, "Alembic revision ids must fit VARCHAR(32): %s" % too_long
    print("all revision ids fit alembic_version VARCHAR(32)")


def test_upgrade_head_on_an_empty_database():
    """Every revision must apply cleanly to a database with no tables."""
    result, output = _alembic("upgrade", "head")
    if result.returncode != 0:
        print(output[-2000:])
    assert result.returncode == 0, "alembic upgrade head failed (see above)"
    print("upgrade head: OK")


def test_schema_matches_metadata():
    """Every table in db.metadata exists, and nothing extra was created."""
    present = _tables()
    expected = {table.name for table in db.metadata.sorted_tables}
    assert present == expected, (
        "missing: %s | extra: %s"
        % (sorted(expected - present), sorted(present - expected))
    )
    print("tables: %d, exactly matching db.metadata" % len(present))


def _rows(sql):
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    with engine.connect() as conn:
        return conn.execute(sa.text(sql)).fetchall()


def test_hot_indexes_exist():
    """The list/scheduler indexes are in the migrated schema, not only in metadata."""
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    inspector = sa.inspect(engine)
    expected = {
        "jobs": ("idx_jobs_org_created", "idx_jobs_task_org_created"),
        "deliverables": ("idx_deliverables_org_updated", "idx_deliverables_job"),
        "sites": ("idx_sites_org",),
        "automation_runs": ("idx_automation_runs_wake",),
    }
    for table, names in expected.items():
        present = {index["name"] for index in inspector.get_indexes(table)}
        missing = [name for name in names if name not in present]
        assert not missing, "%s missing indexes: %s (have %s)" % (
            table, missing, sorted(present))
    print("hot-path indexes present")


def test_placeholder_rates_are_removed():
    """0054 drops $0.001-per-million rows and keeps every price someone really set."""
    result, output = _alembic("downgrade", "0053_google_connections")
    assert result.returncode == 0, output[-2000:]
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    with engine.begin() as conn:
        for model, kind, price, unit in (("fake", "model", 0.001, 0.001),
                                         ("real", "model", 0.15, 0),
                                         ("talk", "voice", 0, 0.02)):
            conn.execute(sa.text(
                "INSERT INTO rate_card (provider, model, kind, input_per_1m, "
                "cached_input_per_1m, cache_write_per_1m, output_per_1m, per_unit) "
                "VALUES ('p', :m, :k, :p, :p, :p, :p, :u)"),
                {"m": model, "k": kind, "p": price, "u": unit})
    result, output = _alembic("upgrade", "head")
    assert result.returncode == 0, output[-2000:]
    left = sorted(row[0] for row in _rows("SELECT model FROM rate_card"))
    assert left == ["real", "talk"], left
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM rate_card"))
    print("placeholder prices are removed, real ones kept")


def test_upgrade_dedupes_a_raced_roster():
    """Upgrading a populated table must repair the double seed, not fail on it.

    The seed race left two identical copies of every agent, and revision 0008 cannot
    create its unique index while they are there. This is the "upgrade a database that
    already has data" path - the half of the migration story this file never covered.
    """
    result, output = _alembic("downgrade", "0007_deliverables")
    assert result.returncode == 0, output[-2000:]

    engine = sa.create_engine(os.environ["DATABASE_URL"])
    with engine.begin() as conn:
        for _copy in range(2):  # the two racing uvicorn workers
            for order, name in enumerate(("Planner", "Operator")):
                conn.execute(
                    sa.text(
                        "INSERT INTO agents (name, role, provider, model, system_prompt, "
                        "tools, turn_order, enabled) VALUES (:n, 'role', 'deepseek', '', "
                        "'prompt', '[]', :t, 1)"
                    ),
                    {"n": name, "t": order},
                )
        # A hand-written agent that merely shares a name differs in content, so it
        # must be renamed rather than deleted.
        conn.execute(
            sa.text(
                "INSERT INTO agents (name, role, provider, model, system_prompt, "
                "tools, turn_order, enabled) VALUES ('Operator', 'different job', "
                "'deepseek', '', 'other prompt', '[]', 9, 1)"
            )
        )
    assert len(_rows("SELECT id FROM agents")) == 5

    result, output = _alembic("upgrade", "head")
    if result.returncode != 0:
        print(output[-2000:])
    assert result.returncode == 0, "upgrade over populated agents failed"

    names = [row[0] for row in _rows("SELECT name FROM agents ORDER BY id")]
    print("agents after upgrade:", names)
    assert names.count("Planner") == 1, names
    assert names.count("Operator") == 1, names
    assert len(names) == 3, names
    assert any(n.startswith("Operator (") for n in names), names

    indexes = sa.inspect(sa.create_engine(os.environ["DATABASE_URL"])).get_indexes("agents")
    unique = [i["name"] for i in indexes if i.get("unique") and i["column_names"] == ["name"]]
    assert "uq_agents_name" in unique, indexes
    print("duplicate roster repaired, unique index on agents.name present")


def test_downgrade_is_clean():
    """The chain reverses fully: each revision drops only its own tables."""
    result, output = _alembic("downgrade", "base")
    if result.returncode != 0:
        print(output[-2000:])
    assert result.returncode == 0, "alembic downgrade base failed (see above)"
    left = _tables()
    assert left == set(), "tables survived downgrade: %s" % sorted(left)
    print("downgrade to base: no application tables left")


def test_an_upgrade_survives_tables_that_already_exist():
    """The production outage, reproduced.

    ``init_db()`` calls ``metadata.create_all()`` and the worker runs it at startup, so
    on a cold start the tables can exist before Alembic arrives. The upgrade must skip
    them rather than die on 'relation "data_sources" already exists' - which crash-looped
    the app and served 502s.
    """
    engine = sa.create_engine(os.environ["DATABASE_URL"])
    # The production state: everything up to 0009 already applied, then the worker's
    # create_all() lands the new tables before the app's upgrade runs.
    result, output = _alembic("upgrade", "0009_platform_email")
    assert result.returncode == 0, output[-1500:]
    db.metadata.create_all(bind=engine)

    result, output = _alembic("upgrade", "head")
    if result.returncode != 0:
        print(output[-2000:])
    assert result.returncode == 0, "upgrade failed against pre-created tables"
    print("upgrade over create_all'd tables: OK")


if __name__ == "__main__":
    test_revision_ids_fit_the_version_column()
    test_upgrade_head_on_an_empty_database()
    test_schema_matches_metadata()
    test_hot_indexes_exist()
    test_placeholder_rates_are_removed()
    test_upgrade_dedupes_a_raced_roster()
    test_downgrade_is_clean()
    test_an_upgrade_survives_tables_that_already_exist()
    print("MIGRATIONS OK")
