from datetime import datetime, timedelta, timezone

import pytest

from logistics.features.tracking.trips_api import TripCreateRequest, create_trip_with_plan
from logistics.features.tracking.trip_state_service import trip_state_service

STOPS = [{"order_id": f"D{i}", "lat": 10.776 + 0.02 * i, "lng": 106.70 + 0.01 * i, "service_s": 120} for i in range(1, 5)]


@pytest.fixture()
def trip():
    create_trip_with_plan(TripCreateRequest(trip_id="SIM_1", vehicle_id="X", depot={"lat": 10.776, "lng": 106.70}, stops=STOPS))
    yield "SIM_1"
    trip_state_service.delete_trip("SIM_1")


def run(client, h, who="nv1", trip_id="SIM_1", **params):
    return client.get(f"/ext/api/trips/{trip_id}/simulate-run", headers=h[who], params=params)


def test_runs_whole_trip_with_forecast_and_changes_nothing(client, world, trip):
    before = trip_state_service.get_trip(trip)
    r = run(client, world).json()
    frames = r["frames"]
    assert frames[0]["progress"] == 0 and frames[-1]["progress"] == 1
    assert frames[-1]["completed_stops"] == ["D1", "D2", "D3", "D4"] and frames[-1]["next_stop"] is None
    assert datetime.fromisoformat(frames[-1]["at"]) - datetime.fromisoformat(frames[0]["at"]) > timedelta(minutes=10)
    assert frames[0]["eta_next_min"] > 0 and frames[0]["eta_last_min"] > frames[0]["eta_next_min"]
    assert all(s["delay_min"] == 0 for s in r["stops"])
    times = [f["at"] for f in frames]
    assert times == sorted(times)
    assert trip_state_service.get_trip(trip) == before


def test_jam_slows_the_trip_and_raises_risk(client, world, trip):
    start = datetime.now(timezone.utc).isoformat()
    base = run(client, world, start_at=start).json()
    jam = run(client, world, start_at=start, jam_at=0.0).json()
    assert len(jam["frames"]) == len(base["frames"])
    i = next(k for k, f in enumerate(jam["frames"]) if f["jammed"])
    assert jam["frames"][i]["eta_next_min"] == pytest.approx(base["frames"][i]["eta_next_min"] + 4, abs=0.2)
    assert all(s["delay_min"] > 3 for s in jam["stops"])
    assert not jam["frames"][-1]["jammed"]


def test_jam_makes_a_tight_deadline_late(client, world, trip):
    start = datetime.now(timezone.utc)
    base = run(client, world, start_at=start.isoformat()).json()
    t = trip_state_service.get_trip(trip)
    t["stops"][0]["deadline"] = (datetime.fromisoformat(base["stops"][0]["simulated_at"]) + timedelta(minutes=2)).isoformat()
    trip_state_service.save(t)
    assert run(client, world, start_at=start.isoformat()).json()["stops"][0]["late"] is False
    jam = run(client, world, start_at=start.isoformat(), jam_at=0.0).json()
    assert jam["stops"][0]["late"] is True
    assert any(f["delay_risk"] == "late" for f in jam["frames"])


def test_errors_and_permissions(client, world, trip):
    assert run(client, world, trip_id="KHONG_CO").status_code == 404
    assert run(client, world, start_at="hôm nay").status_code == 422
    assert run(client, world, jam_at=1.5).status_code == 422
    assert run(client, world, who="kh1").status_code == 403
