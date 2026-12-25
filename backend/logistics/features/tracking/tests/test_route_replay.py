from datetime import datetime, timedelta, timezone

import pytest

from delivery_flow import API, confirmed, make_route

VN = timezone(timedelta(hours=7))
START = datetime(2026, 12, 22, 8, 0, tzinfo=timezone.utc)


def at(minutes, zone=timezone.utc):
    return (START + timedelta(minutes=minutes)).astimezone(zone).isoformat(timespec="seconds")


def utc(minutes):
    return at(minutes).replace("+00:00", "Z")


@pytest.fixture()
def trip(client, world, db):
    order = confirmed(client, world)
    route_id = make_route(client, world, [order])["route_id"]
    route = db.one("SELECT r.shipper_id, s.user_id FROM routes r JOIN shippers s USING (shipper_id) WHERE r.route_id = ?", (route_id,))
    owner = next(name for name in ("ship1", "ship2") if client.get(f"{API}/auth/me", headers=world[name]).json()["user_id"] == route["user_id"])
    return {"order": order["order_id"], "route": route_id, "shipper": route["shipper_id"], "owner": owner, "other": "ship2" if owner == "ship1" else "ship1"}


def replay(client, world, trip, who="nv1"):
    return client.get(f"{API}/routes/{trip['route']}/replay", headers=world[who])


def add_gps(db, trip, minutes, zone=timezone.utc, lat=10.77):
    db.execute("INSERT INTO gps_locations(route_id, shipper_id, lat, lng, speed_kmh, recorded_at, created_at, accuracy_m) VALUES (?,?,?,?,?,?,?,?)",
               (trip["route"], trip["shipper"], lat, 106.7, 25.0, at(minutes, zone), at(500), 8.0))


def add_eta(db, trip, minutes, eta_min, zone=timezone.utc, order=True):
    db.execute("INSERT INTO eta_logs(route_id, order_id, eta_min, remaining_km, delay_risk, source, confidence, recorded_at) VALUES (?,?,?,?,?,?,?,?)",
               (trip["route"], trip["order"] if order else None, eta_min, 2.0, "on_time", "osrm", "high", at(minutes, zone)))


def add_alert(db, route_id, order_id, minutes, level="at_risk"):
    db.execute("INSERT INTO delay_alerts(route_id, order_id, level, eta_min, slack_min, created_at) VALUES (?,?,?,?,?,?)",
               (route_id, order_id, level, 12.0, 3.0, at(minutes)))


def set_times(db, trip, deadline=None, arrived=None, completed=None):
    db.execute("UPDATE orders SET deadline = ? WHERE order_id = ?", (deadline, trip["order"]))
    db.execute("UPDATE route_stops SET arrived_at = ?, completed_at = ? WHERE route_id = ?", (arrived, completed, trip["route"]))


def test_access_rules(client, world, trip):
    assert replay(client, world, trip).status_code == 200
    assert replay(client, world, trip, "admin").status_code == 200
    assert replay(client, world, trip, trip["owner"]).status_code == 200
    assert replay(client, world, trip, trip["other"]).status_code == 403
    assert replay(client, world, trip, "kh1").status_code == 403
    assert replay(client, world, {"route": 99999}).status_code == 404


def test_route_without_gps_returns_empty_series(client, world, trip):
    body = replay(client, world, trip).json()
    assert (body["gps"], body["eta"], body["alerts"], body["gps_total"]) == ([], [], [], 0)
    assert body["start"] is None and body["end"] is None
    assert [stop["seq"] for stop in body["stops"]] == [1]


def test_mixed_time_zones_and_late_uploads_are_ordered_by_instant(client, world, trip, db):
    for minutes, zone in ((10, VN), (0, timezone.utc), (5, VN), (20, timezone.utc)):
        add_gps(db, trip, minutes, zone, lat=10.0 + minutes / 1000)
    for minutes, zone in ((25, VN), (2, timezone.utc)):
        add_eta(db, trip, minutes, minutes, zone)
    add_eta(db, trip, 12, 9.0, order=False)
    body = replay(client, world, trip).json()
    assert [point["t"] for point in body["gps"]] == [utc(0), utc(5), utc(10), utc(20)]
    assert [point["lat"] for point in body["gps"]] == [10.0, 10.005, 10.01, 10.02]
    assert [(entry["t"], entry["eta_min"]) for entry in body["eta"]] == [(utc(2), 2), (utc(12), 9.0), (utc(25), 25)]
    assert body["eta"][1]["order_code"] is None and body["eta"][0]["order_code"]
    assert (body["start"], body["end"]) == (utc(0), utc(25))


def test_lead_and_late_minutes_match_manual_calculation(client, world, trip, db):
    set_times(db, trip, deadline=at(60, VN), arrived=at(72, VN), completed=at(80))
    add_alert(db, trip["route"], trip["order"], 45, "late")
    add_alert(db, trip["route"], trip["order"], 35.5)
    body = replay(client, world, trip).json()
    assert body["summary"] == [{"order_code": body["stops"][0]["order_code"], "first_alert_at": utc(35.5), "lead_min": 24.5, "late_min": 12.0}]
    assert [alert["created_at"] for alert in body["alerts"]] == [utc(35.5), utc(45)]
    assert body["stops"][0]["deadline"] == utc(60) and body["stops"][0]["arrived_at"] == utc(72)


def test_missing_inputs_give_null_and_confirmation_time_is_not_arrival(client, world, trip, db):
    set_times(db, trip, deadline=at(60), completed=at(70))
    assert replay(client, world, trip).json()["summary"][0] | {"order_code": ""} == {
        "order_code": "", "first_alert_at": None, "lead_min": None, "late_min": None}
    set_times(db, trip, arrived=at(50))
    add_alert(db, trip["route"], trip["order"], 30)
    summary = replay(client, world, trip).json()["summary"][0]
    assert summary["first_alert_at"] == utc(30) and summary["lead_min"] is None and summary["late_min"] is None


def test_alerts_of_another_route_are_excluded(client, world, trip, db):
    other = make_route(client, world, [confirmed(client, world)], shipper=1 if trip["owner"] == "ship1" else 0)["route_id"]
    add_alert(db, other, trip["order"], 10)
    body = replay(client, world, trip).json()
    assert body["alerts"] == [] and body["summary"][0]["first_alert_at"] is None


def test_long_tracks_are_thinned_evenly_and_keep_both_ends(client, world, trip, db):
    with db.tx():
        for index in range(4500):
            add_gps(db, trip, index / 60, lat=10 + index / 100000)
    body = replay(client, world, trip).json()
    latitudes = [round((point["lat"] - 10) * 100000) for point in body["gps"]]
    assert body["gps_total"] == 4500 and len(latitudes) == 2000
    assert latitudes[0] == 0 and latitudes[-1] == 4499
    assert {b - a for a, b in zip(latitudes, latitudes[1:])} <= {2, 3}


def test_reading_changes_nothing_and_leaks_no_customer_data(client, world, trip, db):
    db.execute("UPDATE users SET phone = '0912345678' WHERE username = 'kh1'")
    db.execute("UPDATE orders SET recipient_name = 'Chị Lan', recipient_phone = '0987654321', note = 'Hẻm 12' WHERE order_id = ?", (trip["order"],))
    add_gps(db, trip, 1)
    address = db.one("SELECT delivery_address FROM orders WHERE order_id = ?", (trip["order"],))["delivery_address"]
    tables = [row["name"] for row in db.all("SELECT name FROM sqlite_master WHERE type = 'table'")]

    def counts():
        return {name: db.one(f"SELECT COUNT(*) AS n FROM {name}")["n"] for name in tables}

    before = counts()
    text = replay(client, world, trip).text
    assert counts() == before
    for secret in ("0912345678", "0987654321", "Chị Lan", "Hẻm 12", address, "KH1"):
        assert secret not in text
