import pytest

from delivery_flow import API, DEPOT, confirmed, make_route

URL = f"{API}/reports/eta-accuracy"


def test_requires_staff(client, world):
    assert client.get(URL).status_code == 401
    assert client.get(URL, headers=world["kh1"]).status_code == 403
    assert client.get(URL, headers=world["ship1"]).status_code == 403
    assert client.get(URL, headers=world["nv1"]).status_code == 200


def test_no_confirmed_delivery_returns_null_and_message(client, world):
    o = confirmed(client, world, lat=DEPOT["lat"] + 0.004, lng=DEPOT["lng"])
    make_route(client, world, [o])
    r = client.get(URL, headers=world["nv1"]).json()
    assert r["delivered_stops"] == 0 and r["stops_with_eta"] == 0
    null_eta = {"mae_min": None, "within_5_min": None, "within_10_min": None}
    assert r["first_eta"] == null_eta and r["last_eta"] == null_eta
    assert r["alerts"] == {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "precision": None, "recall": None}
    assert r["stops"] == []
    assert r["message"] == "Chưa có chuyến giao thật được xác nhận"


def _set_delivered(db, route_id, order_id, completed_at):
    db.execute("UPDATE route_stops SET status='COMPLETED', completed_at=? WHERE route_id=? AND order_id=?",
               (completed_at, route_id, order_id))


def _set_arrived(db, route_id, order_id, arrived_at):
    db.execute("UPDATE route_stops SET arrived_at=? WHERE route_id=? AND order_id=?", (arrived_at, route_id, order_id))


def _eta(db, route_id, order_id, recorded_at, eta_min):
    db.execute("INSERT INTO eta_logs(route_id, order_id, eta_min, delay_risk, recorded_at) VALUES (?,?,?,?,?)",
               (route_id, order_id, eta_min, "on_time", recorded_at))


def _alert(db, route_id, order_id, level, created_at):
    db.execute("INSERT INTO delay_alerts(route_id, order_id, level, status, created_at) VALUES (?,?,?,?,?)",
               (route_id, order_id, level, "RESOLVED", created_at))


def test_metrics_from_confirmed_deliveries(client, world, db):
    d = "2026-12-01T"
    specs = [("A", f"{d}09:00:00+00:00"), ("B", f"{d}09:00:00+00:00"), ("C", f"{d}08:35:00+00:00"),
             ("D", f"{d}08:00:00+00:00")]
    orders = [confirmed(client, world, lat=DEPOT["lat"] + 0.004 * (i + 1), lng=DEPOT["lng"], name=n)
              for i, (n, _) in enumerate(specs)]
    for o, (_, dl) in zip(orders, specs):
        db.execute("UPDATE orders SET deadline = ? WHERE order_id = ?", (dl, o["order_id"]))
    route = make_route(client, world, orders)
    rid = route["route_id"]
    a, b, c, dd = (o["order_id"] for o in orders)
    _eta(db, rid, a, f"{d}08:00:00+00:00", 30)
    _eta(db, rid, a, f"{d}08:20:00+00:00", 9)
    _eta(db, rid, a, f"{d}08:40:00+00:00", 1)
    _set_delivered(db, rid, a, f"{d}08:32:00+00:00")
    _eta(db, rid, b, f"{d}08:00:00+00:00", 50)
    _eta(db, rid, b, f"{d}08:40:00+00:00", 15)
    _alert(db, rid, b, "at_risk", f"{d}08:41:00+00:00")
    _set_delivered(db, rid, b, f"{d}09:05:00+00:00")
    _eta(db, rid, c, f"{d}08:10:00+00:00", 20)
    _alert(db, rid, c, "late", f"{d}08:15:00+00:00")
    _set_delivered(db, rid, c, f"{d}08:30:00+00:00")
    _set_delivered(db, rid, dd, f"{d}08:20:00+00:00")

    r = client.get(URL, headers=world["nv1"]).json()
    assert r["delivered_stops"] == 4 and r["stops_with_eta"] == 3 and r["message"] is None
    assert r["first_eta"] == {"mae_min": pytest.approx(5.67, abs=0.01), "within_5_min": pytest.approx(0.67, abs=0.01),
                              "within_10_min": pytest.approx(0.67, abs=0.01)}
    assert r["last_eta"] == {"mae_min": pytest.approx(4.33, abs=0.01), "within_5_min": pytest.approx(0.67, abs=0.01),
                             "within_10_min": 1.0}
    assert r["alerts"] == {"tp": 1, "fp": 1, "fn": 1, "tn": 1, "precision": 0.5, "recall": 0.5}
    by = {s["order_code"]: s for s in r["stops"]}
    assert by[orders[1]["order_code"]]["first_error_min"] == 15 and by[orders[1]["order_code"]]["last_error_min"] == 10
    assert by[orders[0]["order_code"]]["last_error_min"] == 3
    assert by[orders[3]["order_code"]]["first_error_min"] is None
    assert by[orders[1]["order_code"]]["alerted"] == "at_risk" and by[orders[1]["order_code"]]["actually_late"] is True


def test_unknown_route_filter_returns_empty_report(client, world):
    r = client.get(URL, params={"route_id": 99999}, headers=world["admin"])
    assert r.status_code == 200 and r.json()["delivered_stops"] == 0


def test_delivered_but_no_eta_samples_or_deadlines_gives_null_with_reason(client, world, db):
    o = confirmed(client, world, lat=DEPOT["lat"] + 0.004, lng=DEPOT["lng"])
    rid = make_route(client, world, [o])["route_id"]
    _set_delivered(db, rid, o["order_id"], "2026-12-01T08:00:00+00:00")
    r = client.get(URL, headers=world["nv1"]).json()
    assert r["delivered_stops"] == 1 and r["message"] is None
    assert r["first_eta"]["mae_min"] is None and r["last_eta"]["within_5_min"] is None
    assert r["eta_message"] and "ETA" in r["eta_message"]
    assert r["alerts"]["precision"] is None and r["alerts"]["recall"] is None
    assert r["alerts_message"] and "hạn giao" in r["alerts_message"]


def test_precision_recall_null_only_when_denominator_zero(client, world, db):
    o = confirmed(client, world, lat=DEPOT["lat"] + 0.004, lng=DEPOT["lng"])
    rid = make_route(client, world, [o])["route_id"]
    db.execute("UPDATE orders SET deadline = ? WHERE order_id = ?", ("2026-12-01T09:00:00+00:00", o["order_id"]))
    _set_delivered(db, rid, o["order_id"], "2026-12-01T08:00:00+00:00")
    a = client.get(URL, headers=world["nv1"]).json()["alerts"]
    assert a["tn"] == 1 and a["precision"] is None and a["recall"] is None


def test_eta_error_measured_against_arrival_not_confirmation(client, world, db):
    d = "2026-12-01T"
    a = confirmed(client, world, lat=DEPOT["lat"] + 0.004, lng=DEPOT["lng"], name="A")
    b = confirmed(client, world, lat=DEPOT["lat"] + 0.008, lng=DEPOT["lng"], name="B")
    db.execute("UPDATE orders SET deadline = ? WHERE order_id = ?", (f"{d}08:33:00+00:00", a["order_id"]))
    rid = make_route(client, world, [a, b])["route_id"]
    _eta(db, rid, a["order_id"], f"{d}08:00:00+00:00", 30)
    _eta(db, rid, a["order_id"], f"{d}08:33:00+00:00", 2)
    _set_arrived(db, rid, a["order_id"], f"{d}08:31:00+00:00")
    _set_delivered(db, rid, a["order_id"], f"{d}08:36:00+00:00")
    _eta(db, rid, b["order_id"], f"{d}08:40:00+00:00", 10)
    _set_delivered(db, rid, b["order_id"], f"{d}08:52:00+00:00")

    r = client.get(URL, headers=world["nv1"]).json()
    by = {s["order_code"]: s for s in r["stops"]}
    sa, sb = by[a["order_code"]], by[b["order_code"]]
    assert sa["first_error_min"] == 1 and sa["last_error_min"] == 1
    assert sa["arrived_at"] == f"{d}08:31:00+00:00" and sa["eta_reference"] == "arrived_at"
    assert sa["actually_late"] is True
    assert sb["first_error_min"] == 2 and sb["eta_reference"] == "completed_at"
    assert r["first_eta"]["mae_min"] == 1.5
    assert any("arrived_at" in n for n in r["notes"]) and any("đồng hồ" in n for n in r["notes"])


def test_log_written_at_arrival_ping_is_not_an_arrival_prediction(client, world, db):
    d = "2026-12-01T"
    o = confirmed(client, world, lat=DEPOT["lat"] + 0.004, lng=DEPOT["lng"])
    rid = make_route(client, world, [o])["route_id"]
    _eta(db, rid, o["order_id"], f"{d}08:00:00+00:00", 30)
    _eta(db, rid, o["order_id"], f"{d}08:31:00+00:00", 2)
    _set_arrived(db, rid, o["order_id"], f"{d}08:31:00+00:00")
    _set_delivered(db, rid, o["order_id"], f"{d}08:36:00+00:00")
    s = client.get(URL, headers=world["nv1"]).json()["stops"][0]
    assert s["first_error_min"] == 1 and s["last_error_min"] == 1
