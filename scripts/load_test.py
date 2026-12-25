import argparse
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import requests

BACKEND = Path(__file__).resolve().parents[1] / "backend"
PASSWORD = "matkhau-12345"
DEPOT = {"lat": 10.7769, "lng": 106.7009}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ok(r):
    if r.status_code >= 400:
        raise RuntimeError(f"{r.request.method} {r.url}: {r.status_code} {r.text[:200]}")
    return r.json()


def percentile(xs, q):
    return sorted(xs)[min(len(xs) - 1, int(q * len(xs)))]


def run(vehicles: int, seconds: float, every: float, osrm: str):
    port = free_port()
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "EXT_DB_PATH": f"{tmp}/ext.db", "TRIP_DB_PATH": f"{tmp}/trips.db", "EXT_BACKUP_DIR": f"{tmp}/bak",
               "OSRM_BASE_URL": osrm, "EXT_ADMIN_USER": "admin1", "EXT_ADMIN_PASSWORD": PASSWORD}
        with open(f"{tmp}/log", "w") as log:
            server = subprocess.Popen([sys.executable, "-m", "uvicorn", "logistics.main:app", "--port", str(port),
                                       "--log-level", "warning"], cwd=BACKEND, env=env, stdout=log, stderr=log)
            try:
                return _measure(f"http://127.0.0.1:{port}/ext/api", vehicles, seconds, every)
            finally:
                server.terminate()
                server.wait(10)


def _measure(api, vehicles, seconds, every):
    for _ in range(120):
        try:
            requests.get(f"{api}/health", timeout=1)
            break
        except requests.RequestException:
            time.sleep(.5)

    def login(name, password=PASSWORD):
        return {"Authorization": "Bearer " + ok(requests.post(f"{api}/auth/login", json={"username": name, "password": password}))["token"]}

    admin = login("admin1")
    ok(requests.post(f"{api}/auth/register", json={"username": "kh1", "password": PASSWORD, "full_name": "KH"}))
    customer, cars = login("kh1"), []
    for i in range(vehicles):
        ok(requests.post(f"{api}/users", headers=admin, json={"username": f"ship{i}", "password": PASSWORD + "-tam", "role": "shipper",
                                                              "full_name": f"S{i}", "vehicle_id": f"T{i}"}))
        ok(requests.post(f"{api}/auth/change-password", headers=login(f"ship{i}", PASSWORD + "-tam"),
                         json={"current_password": PASSWORD + "-tam", "new_password": PASSWORD}))
    by_code = {s["vehicle_id"]: s["shipper_id"] for s in ok(requests.get(f"{api}/shippers", headers=admin))}
    for i in range(vehicles):
        car = ok(requests.post(f"{api}/vehicles", headers=admin, json={"plate_number": f"X{i}", "vehicle_type": "VAN"}))
        ok(requests.post(f"{api}/vehicles/{car['vehicle_id']}/assign", headers=admin, json={"shipper_id": by_code[f"T{i}"]}))
        ids = []
        for j in range(5):
            for shift in range(20):
                r = requests.post(f"{api}/orders", headers=customer, json={
                    "items": [{"item_name": "Hàng", "quantity": 1, "weight_kg": 1}], "delivery_address": "Quận 1",
                    "lat": DEPOT["lat"] + .012 * (j + 1), "lng": DEPOT["lng"] - .0004 * i - .0015 * shift})
                if r.status_code != 422:
                    break
            o = ok(r)
            ok(requests.post(f"{api}/orders/{o['order_id']}/confirm", headers=admin))
            ids.append(o["order_id"])
        route = ok(requests.post(f"{api}/routes", headers=admin, json={"shipper_id": by_code[f"T{i}"], "order_ids": ids,
                                                                       "depot": DEPOT, "optimize": False}))
        h = login(f"ship{i}")
        ok(requests.post(f"{api}/routes/{route['route_id']}/start", headers=h))
        cars.append((route["route_id"], h))

    gps, monitor, errors, lock = [], [], [], threading.Lock()
    begin = time.perf_counter() + .5
    end = begin + seconds

    def call(bucket, fn):
        t = time.perf_counter()
        try:
            r = fn()
            took = (time.perf_counter() - t) * 1000
            with lock:
                bucket.append(took)
                if r.status_code >= 400:
                    errors.append(f"{r.status_code} {r.text[:80]}")
        except requests.RequestException as exc:
            with lock:
                errors.append(type(exc).__name__)

    def drive(k):
        route_id, h = cars[k]
        s, step, at = requests.Session(), 0, begin + every * k / vehicles
        while at < end:
            time.sleep(max(0, at - time.perf_counter()))
            body = {"lat": DEPOT["lat"] + .0003 * step, "lng": DEPOT["lng"] - .0004 * k, "speed_kmh": 25}
            call(gps, lambda: s.post(f"{api}/routes/{route_id}/gps", headers=h, json=body, timeout=30))
            step, at = step + 1, at + every

    def watch():
        s = requests.Session()
        while time.perf_counter() < end:
            call(monitor, lambda: s.get(f"{api}/monitor", headers=admin, timeout=30))
            time.sleep(1)

    threads = [threading.Thread(target=drive, args=(k,)) for k in range(vehicles)] + [threading.Thread(target=watch) for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return gps, monitor, errors


def main():
    p = argparse.ArgumentParser(description="Đo tải đồng thời của /ext: N xe cùng gửi GPS trong khi quản lý liên tục mở trang Điều phối.")
    p.add_argument("--vehicles", type=int, nargs="+", default=[10, 30, 60])
    p.add_argument("--seconds", type=float, default=30)
    p.add_argument("--every", type=float, default=5, help="mỗi xe gửi GPS cách nhau bấy nhiêu giây")
    p.add_argument("--osrm", default="http://127.0.0.1:9", help="địa chỉ OSRM; mặc định tắt OSRM nên không chạy mô hình ETA")
    a = p.parse_args()
    print("| Xe cùng chạy | GPS đã gửi | GPS trung vị (ms) | GPS P95 (ms) | Điều phối trung vị (ms) | Điều phối P95 (ms) | Lỗi |")
    print("|---:|---:|---:|---:|---:|---:|---:|")
    for n in a.vehicles:
        gps, mon, errors = run(n, a.seconds, a.every, a.osrm)
        print(f"| {n} | {len(gps)} | {statistics.median(gps):.0f} | {percentile(gps, .95):.0f} | {statistics.median(mon):.0f} "
              f"| {percentile(mon, .95):.0f} | {len(errors)} |", flush=True)
        for e in sorted(set(errors))[:3]:
            print("  lỗi:", e, file=sys.stderr)


if __name__ == "__main__":
    main()
