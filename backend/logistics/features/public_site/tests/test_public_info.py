import json

from logistics.features.tracking import eta_gateway as eta_gateway
from logistics.core import config

URL = "/ext/api/public/info"


def _order(db, status):
    db.execute("INSERT INTO users(username, password_hash, role_id, full_name, created_at)"
               " SELECT 'k_' || ?, 'x', role_id, 'Khách', '2026-01-01' FROM roles WHERE role_name = 'customer'", (status,))
    user_id = db.one("SELECT max(user_id) AS id FROM users")["id"]
    db.execute("INSERT INTO customers(user_id) VALUES (?)", (user_id,))
    customer_id = db.one("SELECT max(customer_id) AS id FROM customers")["id"]
    db.execute("INSERT INTO orders(customer_id, status, delivery_address, lat, lng, created_at, updated_at)"
               " VALUES (?, ?, 'x', 10.77, 106.7, '2026-01-01', '2026-01-01')", (customer_id, status))


def test_numbers_follow_the_database_and_model_report(client, db, tmp_path, monkeypatch):
    before = client.get(URL).json()["stats"]
    _order(db, "DELIVERED")
    _order(db, "CANCELLED")
    after = client.get(URL).json()["stats"]
    assert after["delivered_orders"] == before["delivered_orders"] + 1

    report = tmp_path / "m.json"
    report.write_text(json.dumps({"rows": 123, "metrics": {"time_split": {"overall": {"rf_new_ratio": {"mae_min": 4.5}}}}}))
    monkeypatch.setattr(eta_gateway, "ETA_REPORT_PATH", report)
    monkeypatch.setattr(config, "ANSWER_MIN", 7.0)
    stats = client.get(URL).json()["stats"]
    assert (stats["training_trips"], stats["eta_error_min"], stats["answer_min"]) == (123, 4.5, 7.0)


def test_missing_report_gives_null_not_a_made_up_number(client, tmp_path, monkeypatch):
    monkeypatch.setattr(eta_gateway, "ETA_REPORT_PATH", tmp_path / "khong-co.json")
    stats = client.get(URL).json()["stats"]
    assert stats["training_trips"] is None and stats["eta_error_min"] is None


def test_contact_and_social_come_from_env_and_only_https_links_pass(client, monkeypatch):
    monkeypatch.setenv("EXT_CONTACT_PHONE", " 0900 000 000 ")
    monkeypatch.setenv("EXT_SOCIAL_FACEBOOK", "https://facebook.com/vi-du")
    monkeypatch.setenv("EXT_SOCIAL_TIKTOK", "javascript:alert(1)")
    body = client.get(URL).json()
    assert body["contact"]["phone"] == "0900 000 000" and body["contact"]["email"] == ""
    assert body["social"] == {"instagram": "", "facebook": "https://facebook.com/vi-du", "tiktok": ""}
