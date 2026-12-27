"""
collect_tomtom.py --live: lấy thời gian đi ngay lúc này, bỏ qua tuyến vừa lấy,
xuất data/tomtom_live.csv với label_type map_api_live. TomTom được thay bằng máy chủ giả.
"""

import importlib.util
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("collect_tomtom_for_test", REPO_ROOT / "data/scripts/collect_tomtom.py")
ct = importlib.util.module_from_spec(spec)
sys.modules["collect_tomtom_for_test"] = ct
spec.loader.exec_module(ct)


class FakeTomTom(BaseHTTPRequestHandler):
    calls = []
    status = 200

    def log_message(self, *args):
        pass

    def do_GET(self):
        params = parse_qs(urlsplit(self.path).query)
        FakeTomTom.calls.append(params)
        if FakeTomTom.status != 200:
            self.send_response(FakeTomTom.status)
            self.end_headers()
            self.wfile.write(b"quota")
            return
        body = json.dumps({"routes": [{"summary": {
            "lengthInMeters": 4900, "travelTimeInSeconds": 720, "noTrafficTravelTimeInSeconds": 540,
            "historicTrafficTravelTimeInSeconds": 690, "liveTrafficIncidentsTravelTimeInSeconds": 720,
            "trafficDelayInSeconds": 180, "arrivalTime": "2026-12-07T18:12:00+07:00"}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeTomTom)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    FakeTomTom.calls, FakeTomTom.status = [], 200
    monkeypatch.setattr(ct, "LIVE_RAW_FILE", tmp_path / "raw" / "live_raw.csv")
    monkeypatch.setattr(ct, "LIVE_OUTPUT_FILE", tmp_path / "tomtom_live.csv")
    monkeypatch.setattr(ct, "LIVE_LOCK_FILE", tmp_path / "raw" / ".live.lock")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    yield f"http://127.0.0.1:{server.server_port}", tmp_path
    server.shutdown()


def run(base_url, *extra):
    argv = ["collect_tomtom.py", "--live", "--key", "TEST", "--qps", "50", "--base-url", base_url, *extra]
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sys, "argv", argv)
        with pytest.raises(SystemExit) as exc:
            ct.main()
    return exc.value.code


def test_live_collects_all_routes_with_departat_now(fake):
    base_url, tmp = fake
    assert run(base_url) == 0
    assert len(FakeTomTom.calls) == 13
    assert all(c["departAt"] == ["now"] and c["traffic"] == ["true"] for c in FakeTomTom.calls)

    out = pd.read_csv(tmp / "tomtom_live.csv")
    assert sorted(out["route_id"]) == sorted(f"R{i}" for i in range(1, 14))
    assert set(out["label_type"]) == {"map_api_live"}
    assert set(out["data_source"]) == {"tomtom_live"}
    assert out["trip_id"].str.startswith("TL_").all()
    assert (out["actual_travel_time"] == 12.0).all() and (out["traffic_delay_min"] == 3.0).all()
    assert out["origin_lat"].notna().all()


def test_live_skips_routes_fetched_recently(fake):
    base_url, tmp = fake
    assert run(base_url) == 0
    assert len(FakeTomTom.calls) == 13
    assert run(base_url) == 0                    # chạy lại ngay: cả 13 tuyến vừa có dữ liệu
    assert len(FakeTomTom.calls) == 13
    assert run(base_url, "--min-gap", "0") == 0  # tắt khoảng cách: lấy tiếp
    assert len(FakeTomTom.calls) == 26
    assert len(pd.read_csv(tmp / "raw" / "live_raw.csv")) == 26


def test_live_key_error_exits_1_without_output(fake):
    base_url, tmp = fake
    FakeTomTom.status = 403
    assert run(base_url) == 1
    assert len(FakeTomTom.calls) == 1             # dừng ngay ở tuyến đầu
    assert not (tmp / "tomtom_live.csv").exists()


def test_live_dry_run_and_missing_key(fake, monkeypatch):
    base_url, _ = fake
    assert run(base_url, "--dry-run") == 0
    assert FakeTomTom.calls == []
    monkeypatch.delenv("TOMTOM_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["collect_tomtom.py", "--live", "--base-url", base_url])
    with pytest.raises(SystemExit) as exc:
        ct.main()
    assert exc.value.code == 1
