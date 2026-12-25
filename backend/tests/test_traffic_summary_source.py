from unittest.mock import patch


from fastapi.testclient import TestClient

from logistics.features.tracking import telemetry_api as endpoints
from logistics.application import create_app
app = create_app()

client = TestClient(app)

HEADER = "obs_id,observation_level,route_id,segment_id,obs_time,hour,day_of_week,time_slot,speed_kmh,status,is_simulated,data_source,note\n"


def _csv(rows):
    lines = [
        f"O{i},segment,R1,SEG01,2026-10-19 00:00:00,0,0,dem,{20 + i},ok,{sim},{src},"
        for i, (sim, src) in enumerate(rows)
    ]
    lines.append("OR,route,R1,,2026-10-19 00:00:00,0,0,dem,30,ok,0,manual,")
    return HEADER + "\n".join(lines) + "\n"


def _get(tmp_path, rows):
    (tmp_path / "traffic_observations.csv").write_text(_csv(rows), encoding="utf-8")
    with patch.object(endpoints, "DATA_DIR", tmp_path):
        return client.get("/api/v1/traffic/summary").json()


def test_all_simulated(tmp_path):
    body = _get(tmp_path, [(1, "simulated"), (1, "simulated")])
    assert body["is_simulated"] is True
    assert body["simulated_ratio"] == 1.0
    assert body["data_source"] == "simulated"


def test_mixed_source(tmp_path):
    body = _get(tmp_path, [(1, "simulated"), (0, "manual")])
    assert body["is_simulated"] is True
    assert body["simulated_ratio"] == 0.5
    assert body["data_source"] == "mixed"


def test_no_simulated(tmp_path):
    body = _get(tmp_path, [(0, "manual")])
    assert body["is_simulated"] is False
    assert body["simulated_ratio"] == 0.0
    assert body["data_source"] == "measured"


def test_empty_result_has_no_ratio(tmp_path):
    (tmp_path / "traffic_observations.csv").write_text(_csv([(1, "simulated")]), encoding="utf-8")
    with patch.object(endpoints, "DATA_DIR", tmp_path):
        body = client.get("/api/v1/traffic/summary?segment_id=NOPE").json()
    assert body["total_records"] == 0
    assert body["simulated_ratio"] is None
    assert body["data_source"] == "none"


def test_real_data_is_labelled_simulated():
    body = client.get("/api/v1/traffic/summary").json()
    assert body["is_simulated"] is True
    assert body["simulated_ratio"] == 1.0
