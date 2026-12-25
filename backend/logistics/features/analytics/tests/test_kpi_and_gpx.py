import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = "/ext/api"
DEPOT = {"lat": 10.7769, "lng": 106.7009}


def _iso(minutes=0):
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def _running_route(client, h, n=3):
    ids = []
    for i in range(n):
        oid = client.post(f"{API}/orders", headers=h["kh1"], json={
            "items": [{"item_name": "Hàng", "quantity": 1, "weight_kg": 1}], "delivery_address": "Quận 1",
            "lat": DEPOT["lat"] + 0.01 * (i + 1), "lng": DEPOT["lng"], "deadline": _iso(60)}).json()["order_id"]
        client.post(f"{API}/orders/{oid}/confirm", headers=h["nv1"])
        ids.append(oid)
    sid = next(s["shipper_id"] for s in client.get(f"{API}/shippers", headers=h["nv1"]).json() if s["full_name"] == "SHIP1")
    r = client.post(f"{API}/routes", headers=h["nv1"], json={"shipper_id": sid, "order_ids": ids, "depot": DEPOT}).json()
    assert client.post(f"{API}/routes/{r['route_id']}/start", headers=h["ship1"]).status_code == 200
    return r["route_id"], ids


def test_kpi_without_data_is_null_not_zero(client, world):
    k = client.get(f"{API}/reports/kpi", headers=world["nv1"]).json()
    assert k["deliveries"]["on_time_rate"] is None and k["deliveries"]["success_rate"] is None
    assert k["eta"]["first"]["mae_min"] is None and k["data_quality"]["fallback_rate"] is None
    assert len(k["daily"]) == 7
    assert client.get(f"{API}/reports/kpi", headers=world["ship1"]).status_code == 403
    assert client.get(f"{API}/reports/kpi?days=0", headers=world["nv1"]).status_code == 422


def test_kpi_counts_match_deliveries(client, world, db):
    rid, (a, b, c) = _running_route(client, world)
    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={**DEPOT, "speed_kmh": 20, "accuracy_m": 12.5})
    assert r.status_code == 200, r.text
    db.execute("UPDATE orders SET deadline = ? WHERE order_id = ?", (_iso(-10), b))
    for oid in (a, b):
        assert client.post(f"{API}/routes/{rid}/orders/{oid}/deliver", headers=world["ship1"]).status_code == 200
    assert client.post(f"{API}/routes/{rid}/orders/{c}/fail", headers=world["ship1"], json={"reason_code": "REFUSED"}).status_code == 200
    k = client.get(f"{API}/reports/kpi?days=1", headers=world["nv1"]).json()
    assert k["deliveries"] == {"delivered": 2, "failed": 1, "success_rate": 0.6667, "with_deadline": 2, "late": 1, "on_time_rate": 0.5}
    assert k["failure_reasons"] == [{"reason": "REFUSED", "count": 1}]
    assert k["data_quality"] == {"eta_updates": 1, "fallback_rate": 1.0}
    assert k["daily"][0] | {"date": ""} == {"date": "", "delivered": 2, "failed": 1, "late": 1}
    assert db.one("SELECT accuracy_m FROM gps_locations")["accuracy_m"] == 12.5


def test_gpx_is_readable_by_the_measured_trip_script(client, world, db, tmp_path):
    rid, _ = _running_route(client, world, 1)
    assert client.get(f"{API}/routes/{rid}/gpx", headers=world["nv1"]).status_code == 404
    start = datetime(2026, 12, 20, 1, 0, tzinfo=timezone.utc)
    sid = db.one("SELECT shipper_id FROM routes WHERE route_id = ?", (rid,))["shipper_id"]
    for i in range(20):
        db.execute("INSERT INTO gps_locations(route_id, shipper_id, lat, lng, recorded_at, created_at) VALUES (?,?,?,?,?,?)",
                   (rid, sid, 10.80 - i * 0.001, 106.70, (start - timedelta(seconds=30 * i)).isoformat(), _iso()))
    r = client.get(f"{API}/routes/{rid}/gpx", headers=world["nv1"])
    assert r.status_code == 200 and "route-" in r.headers["content-disposition"]
    assert client.get(f"{API}/routes/{rid}/gpx", headers=world["kh1"]).status_code == 403
    path = tmp_path / "route-1.gpx"
    path.write_text(r.text, encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).resolve().parents[5] / "data" / "scripts"))
    import build_measured_trips as m
    trip = m.trip_from_track(path, m.known_routes())
    assert 8 <= trip["actual_travel_time"] <= 10 and 1.8 < trip["distance_km"] < 2.2
