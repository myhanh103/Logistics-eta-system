from fastapi.testclient import TestClient


def test_bootstrap_runs_at_startup_not_at_import(db, monkeypatch):
    from logistics.main import app

    monkeypatch.setenv("EXT_ADMIN_USER", "boot_admin")
    monkeypatch.setenv("EXT_ADMIN_PASSWORD", "matkhau-12345")
    assert db.one("SELECT 1 FROM users WHERE username = 'boot_admin'") is None
    TestClient(app).get("/health")
    assert db.one("SELECT 1 FROM users WHERE username = 'boot_admin'") is None
    with TestClient(app):
        assert db.one("SELECT 1 FROM users WHERE username = 'boot_admin'") is not None
