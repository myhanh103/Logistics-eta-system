import json, os, sys, urllib.request
from datetime import datetime, timedelta, timezone
B = "http://127.0.0.1:8000/ext/api"
PW = "Matkhau#2026"
def call(method, path, body=None, tok=None):
    req = urllib.request.Request(B + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {tok}"} if tok else {})})
    try:
        with urllib.request.urlopen(req) as r: return json.loads(r.read() or "null")
    except urllib.error.HTTPError as e: sys.exit(f"{method} {path} -> {e.code} {e.read()[:300]}")
login = lambda u: call("POST", "/auth/login", {"username": u, "password": PW})["token"]
iso = lambda s=0: (datetime.now(timezone.utc) + timedelta(seconds=s)).isoformat()
adm = login("admin1")
for n, role, extra in (("nv1", "manager", {}), ("ship1", "shipper", {"vehicle_id": "TRUCK_A"}),
                       ("ship2", "shipper", {"vehicle_id": "TRUCK_B"}), ("ship3", "shipper", {"vehicle_id": "TRUCK_C"})):
    call("POST", "/users", {"username": n, "password": PW + "-tam", "role": role, "full_name": n.upper(), **extra}, adm)
    first = call("POST", "/auth/login", {"username": n, "password": PW + "-tam"})["token"]
    call("POST", "/auth/change-password", {"current_password": PW + "-tam", "new_password": PW}, first)
call("POST", "/auth/register", {"username": "kh1", "password": PW, "full_name": "KH1"})
nv, kh = login("nv1"), login("kh1")
ships = {s["vehicle_id"]: s["shipper_id"] for s in call("GET", "/shippers", tok=nv)}
for code, sid in ships.items():
    v = call("POST", "/vehicles", {"plate_number": f"XE-{code}", "vehicle_type": "VAN"}, nv)
    call("POST", f"/vehicles/{v['vehicle_id']}/assign", {"shipper_id": sid}, nv)
def orders(points, deadline_s):
    out = []
    for lat, lng in points:
        o = call("POST", "/orders", {"items": [{"item_name": "Hàng", "quantity": 1, "weight_kg": 1}], "delivery_address": "TP.HCM",
                                     "lat": lat, "lng": lng, "deadline": iso(deadline_s)}, kh)
        call("POST", f"/orders/{o['order_id']}/confirm", tok=nv); out.append(o["order_id"])
    return out
DEPOT = {"lat": 10.7698, "lng": 106.7061}
def route(vehicle, ids):
    r = call("POST", "/routes", {"shipper_id": ships[vehicle], "order_ids": ids, "depot": DEPOT, "optimize": False}, nv)
    return r["route_id"]
r1 = route("TRUCK_A", orders([(10.7800, 106.7000), (10.7870, 106.6950), (10.7950, 106.6900), (10.8020, 106.6880)], 5400))
r2 = route("TRUCK_B", orders([(10.7600, 106.6800), (10.7550, 106.6700), (10.7500, 106.6650)], 600))
r3 = route("TRUCK_C", orders([(10.8450 + 0.002 * (i % 6), 106.7700 + 0.002 * (i // 6)) for i in range(30) if i != 22] + [(10.8440, 106.7690)], 7200))
s1 = login("ship1")
call("POST", f"/routes/{r1}/start", tok=s1)
call("POST", f"/routes/{r1}/gps", {"lat": 10.7740, "lng": 106.7040, "speed_kmh": 25, "timestamp": iso(-20)}, s1)
s2 = login("ship2")
call("POST", f"/routes/{r2}/start", tok=s2)
call("POST", f"/routes/{r2}/gps", {"lat": 10.7650, "lng": 106.6900, "speed_kmh": 5, "timestamp": iso(-10)}, s2)
json.dump({"r1": r1, "r2": r2, "r3": r3, "nv_token": nv, "s1_token": s1}, open(os.path.join(os.environ.get("E2E_DIR", "/tmp/e2e"), "seed.json"), "w"))
print("seeded", r1, r2, r3)
