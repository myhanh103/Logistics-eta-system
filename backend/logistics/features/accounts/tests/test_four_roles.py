import sqlite3
from pathlib import Path

import pytest

from logistics import main as ext_main
from logistics.core.db import ROLES, SCHEMA, ExtDB
from logistics.features.accounts import service as accounts
from logistics.features.notifications.notifications import notify_staff


def _old_db(path, roles):
    c = sqlite3.connect(path)
    names = ",".join(f"'{r}'" for r in roles)
    c.executescript(SCHEMA.replace("'admin','manager','shipper','customer'", names))
    for i, role in enumerate(roles, 1):
        c.execute("INSERT INTO roles(role_id, role_name) VALUES (?,?)", (i, role))
        c.execute("INSERT INTO users(user_id, username, password_hash, role_id, full_name, created_at) "
                  "VALUES (?,?,?,?,?,'2026-12-01')", (i * 10, f"u_{role}", f"hash-{role}", i, role))
    c.commit()
    c.close()


@pytest.mark.parametrize("roles", [("admin", "staff", "shipper", "customer"),
                                   ("admin", "staff", "manager", "shipper", "customer")])
def test_old_staff_accounts_become_manager(tmp_path, roles):
    path = str(tmp_path / "cu.db")
    _old_db(path, roles)
    for _ in range(2):
        db = ExtDB(path)
        assert {r["role_name"] for r in db.all("SELECT role_name FROM roles")} == set(ROLES)
        got = {u["user_id"]: (u["role_name"], u["password_hash"]) for u in db.all(
            "SELECT user_id, role_name, password_hash FROM users JOIN roles USING (role_id)")}
        assert got == {i * 10: ("manager" if r == "staff" else r, f"hash-{r}") for i, r in enumerate(roles, 1)}
        assert not db.all("PRAGMA foreign_key_check") and db.one("PRAGMA foreign_keys")["foreign_keys"] == 1
        accounts.create_user(db, username=f"moi{_}", password="matkhau-123", role="manager", full_name="Mới")
        db.execute("DELETE FROM users WHERE username = ?", (f"moi{_}",))
        db.close()
    bak = sqlite3.connect(path + ".truoc-gop-vai-tro.bak")
    assert bak.execute("SELECT COUNT(*) FROM users u JOIN roles r USING (role_id) WHERE role_name = 'staff'").fetchone()[0] == 1
    bak.close()


def test_new_db_makes_no_backup(db):
    assert not Path(db.path + ".truoc-gop-vai-tro.bak").exists()


def test_demo_accounts_login_and_keep_existing_password(client, db, monkeypatch):
    ext_main.bootstrap_demo_accounts()
    assert db.one("SELECT COUNT(*) AS n FROM users")["n"] == 0
    accounts.create_user(db, username="admin", password="mat-khau-rieng", role="admin", full_name="Có sẵn")
    monkeypatch.setenv("EXT_BOOTSTRAP_DEMO", "1")
    ext_main.bootstrap_demo_accounts()
    ext_main.bootstrap_demo_accounts()
    assert db.one("SELECT COUNT(*) AS n FROM users")["n"] == 4
    for name in ("manager", "shipper", "customer"):
        r = client.post("/ext/api/auth/login", json={"username": name, "password": "12345678"})
        assert r.status_code == 200 and r.json()["role"] == name
    assert client.post("/ext/api/auth/login", json={"username": "admin", "password": "12345678"}).status_code == 401
    assert client.post("/ext/api/auth/login", json={"username": "admin", "password": "mat-khau-rieng"}).status_code == 200


def test_manager_receives_operations_notifications(client, world, db):
    notify_staff(db, "TEST", "Tiêu đề", "Nội dung")
    assert any(n["title"] == "Tiêu đề" for n in client.get("/ext/api/notifications", headers=world["nv1"]).json())
