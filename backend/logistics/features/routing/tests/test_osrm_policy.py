import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from logistics.features.routing.osrm_client import OsrmClient, OsrmConfig
from logistics.features.routing import osrm_cache, osrm_config


class _Recorder(BaseHTTPRequestHandler):
    agents = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        _Recorder.agents.append(self.headers.get("User-Agent"))
        body = b'{"code": "Ok", "routes": [], "durations": [[0, 1], [1, 0]], "distances": [[0, 1], [1, 0]]}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def server(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Recorder)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _Recorder.agents = []
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_both_clients_send_project_user_agent(server):
    osrm_cache.osrm_get(f"{server}/route/v1/driving/106.7,10.7;106.8,10.8")
    client = OsrmClient(OsrmConfig(base_url=server, timeout_s=2, max_attempts=1), opener=osrm_config.osrm_urlopen)
    client.table([(10.7, 106.7), (10.8, 106.8)])
    assert _Recorder.agents == [osrm_config.USER_AGENT] * 2
    assert "LogisticsETA" in osrm_config.USER_AGENT


def test_public_demo_server_is_limited_to_one_request_per_second(monkeypatch):
    sleeps = []
    clock = [1000.0]
    monkeypatch.setattr(osrm_config.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(osrm_config.time, "sleep", sleeps.append)
    monkeypatch.setattr(osrm_config, "_next_public_call", 0.0)
    public = "https://router.project-osrm.org/route/v1/driving/106.7,10.7;106.8,10.8"
    for _ in range(3):
        osrm_config.before_request(public)
    assert sleeps == [pytest.approx(1.0), pytest.approx(2.0)]
    osrm_config.before_request("http://127.0.0.1:5000/route/v1/driving/1,1;2,2")
    assert len(sleeps) == 2


def test_shared_defaults_match_docs(monkeypatch):
    for name in ("OSRM_CACHE_TTL_S", "OSRM_TIMEOUT_S", "OSRM_MAX_ATTEMPTS"):
        monkeypatch.delenv(name, raising=False)
    assert osrm_cache._ttl_s() == 600
    assert osrm_config.osrm_timeout_s() == osrm_config.DEFAULT_TIMEOUT_S == 10
    assert osrm_config.osrm_max_attempts() == 2
    monkeypatch.setenv("OSRM_MAX_ATTEMPTS", "abc")
    assert osrm_config.osrm_max_attempts() == 2
