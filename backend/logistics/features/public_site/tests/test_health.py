API = "/ext/api"


def test_health_ok_no_auth_required(client):
    r = client.get(f"{API}/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["checks"]["database"] == {"ok": True}
    assert body["checks"]["notification_queue"]["ok"] is True
    assert isinstance(body["checks"]["notification_queue"]["pending"], int)
    assert body["checks"]["risk_model"]["enabled"] is False
    assert body["uptime_seconds"] >= 0


def test_health_reports_db_failure_as_degraded_not_500(client, db, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("DB giả lập lỗi")

    monkeypatch.setattr(db, "one", boom)
    r = client.get(f"{API}/health")
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "degraded"
    assert body["checks"]["database"]["ok"] is False
    assert "DB giả lập lỗi" not in r.text
    assert body["checks"]["database"]["error"] == "database_unavailable"
