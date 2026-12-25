import sqlite3

from logistics.core import environment, paths


def database(path, accounts):
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE users (user_id INTEGER)")
        conn.executemany("INSERT INTO users VALUES (?)", [(i,) for i in range(accounts)])
    conn.close()


def places(tmp_path, monkeypatch):
    former, state = tmp_path / "cu" / "a.db", tmp_path / "moi"
    monkeypatch.setattr(paths, "FORMER_DATABASE", former)
    monkeypatch.setattr(paths, "STATE_DIR", state)
    return former, state / "logistics_ext.db"


def test_single_database_is_used_wherever_it_is(tmp_path, monkeypatch):
    former, current = places(tmp_path, monkeypatch)
    assert paths.database_path() == current and paths.unused_database() is None
    database(former, 2)
    assert paths.database_path() == former and paths.unused_database() is None


def test_database_with_more_accounts_wins_and_the_other_is_reported(tmp_path, monkeypatch):
    former, current = places(tmp_path, monkeypatch)
    database(former, 4)
    database(current, 5)
    assert paths.database_path() == current and paths.unused_database() == former
    with sqlite3.connect(former) as conn:
        conn.execute("INSERT INTO users SELECT user_id FROM users")
    conn.close()
    assert paths.database_path() == former and paths.unused_database() == current


def test_empty_environment_value_does_not_hide_the_env_file(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("EXT_SECRET=khoa-trong-tep\nEXT_X=1\n", encoding="utf-8")
    monkeypatch.setenv("EXT_SECRET", "")
    monkeypatch.setenv("EXT_X", "2")
    environment.load_env_file(tmp_path / ".env")
    import os
    assert os.environ["EXT_SECRET"] == "khoa-trong-tep" and os.environ["EXT_X"] == "2"


def test_container_image_never_contains_a_database():
    ignored = (paths.REPOSITORY_DIR / ".dockerignore").read_text(encoding="utf-8").split()
    assert "backend/logistics_ext/" in ignored and "**/*.db" in ignored
    compose = (paths.REPOSITORY_DIR / "docker-compose.yml").read_text(encoding="utf-8")
    assert "EXT_DB_PATH=/app/backend/data/logistics_ext.db" in compose
