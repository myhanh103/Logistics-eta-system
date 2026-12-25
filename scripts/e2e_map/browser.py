import json, os, sys, time, struct, zlib, urllib.request
from playwright.sync_api import sync_playwright

OUT = os.environ.get("E2E_DIR", "/tmp/e2e")
seed = json.load(open(os.path.join(OUT, "seed.json")))
MODE = sys.argv[1] if len(sys.argv) > 1 else "ok"
BASE = "http://127.0.0.1:8000"

def png(rgb):
    raw = b"".join(b"\x00" + bytes(rgb) * 256 for _ in range(256))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 256, 256, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
TILE = {"raster/main": png((235, 232, 220)), "imagery/satellite": png((40, 70, 45)), "imagery/terrain": png((200, 190, 150)), "raster/osm-dark": png((30, 30, 35))}
reqs = []
def handle(route):
    url = route.request.url
    reqs.append(url)
    if "/styles/" in url:
        if MODE == "style_down":
            return route.abort()
        name = url.rsplit("/", 1)[1]
        path = {"style-live.json": "raster/main", "style-satellite.json": "imagery/satellite",
                "style-satellite-labels.json": "imagery/satellite", "style-terrain-labels.json": "imagery/terrain",
                "style-osm-dark.json": "raster/osm-dark"}[name]
        style = {"version": 8, "sources": {"t": {"type": "raster", "tileSize": 256,
                 "tiles": [f"https://maps.opengis.vn/{path}/{{z}}/{{x}}/{{y}}.png"]}},
                 "layers": [{"id": "t", "type": "raster", "source": "t"}]}
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(style))
    if MODE == "tiles_down":
        return route.fulfill(status=503, body="down")
    key = next((k for k in TILE if f"/{k}/" in url), "raster/main")
    return route.fulfill(status=200, content_type="image/png", body=TILE[key])

def api(path, token, body=None):
    req = urllib.request.Request(BASE + path, method="POST" if body else "GET", data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    return json.loads(urllib.request.urlopen(req).read())

results = []
def close_popups(page):
    page.evaluate("() => document.querySelectorAll('.maplibregl-popup-close-button').forEach(b => b.click())")
    page.wait_for_timeout(200)
def check(name, ok, detail=""):
    results.append((name, bool(ok), detail)); print(("PASS" if ok else "FAIL"), name, detail)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), headless=True,
                          args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    page = b.new_page(viewport={"width": 1400, "height": 1000})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("https://maps.opengis.vn/**", handle)
    me = api("/ext/api/auth/me", seed["nv_token"])
    user = {"id": me["user_id"], "fullName": me["full_name"], "username": me["username"], "role": me["role"], "roleLabel": "Nhân viên", "avatarInitials": "NV"}
    page.add_init_script(f"localStorage.setItem('logistics_eta_token', {json.dumps(seed['nv_token'])});"
                         f"localStorage.setItem('logistics_eta_user', {json.dumps(json.dumps(user))});")
    page.goto(BASE + "/")
    page.wait_for_selector(".maplibregl-canvas", timeout=30000)
    mapbox = page.locator(".maplibregl-map").first
    mapbox.scroll_into_view_if_needed()
    page.wait_for_timeout(4000)

    if MODE == "tiles_down":
        banner = page.get_by_text("Không thể tải dữ liệu bản đồ")
        check("Lỗi tile: hiện thông báo + nút Thử lại", banner.count() > 0 and page.get_by_role("button", name="Thử lại").count() > 0)
        check("Lỗi tile: marker xe/điểm giao vẫn hiển thị", page.locator(".maplibregl-marker").count() > 0)
        mapbox.screenshot(path=f"{OUT}/tiles_down.png"); b.close(); sys.exit(0 if all(r[1] for r in results) else 1)
    if MODE == "style_down":
        check("Style vector lỗi -> tự chuyển sang tile raster OpenGIS", any("/raster/main/" in u for u in reqs))
        check("Style lỗi: không còn lớp 'đang tải'", page.locator("text=Đang tải bản đồ OpenGIS").count() == 0)
        mapbox.screenshot(path=f"{OUT}/style_down.png"); b.close(); sys.exit(0 if all(r[1] for r in results) else 1)

    check("1. Bản đồ tải xong (canvas, hết 'đang tải', không lỗi)", page.locator(".maplibregl-canvas").count() == 1
          and page.locator("text=Đang tải bản đồ OpenGIS").count() == 0 and page.get_by_text("Không thể tải dữ liệu bản đồ").count() == 0,
          f"style đã nạp: {[u.rsplit('/',1)[1] for u in reqs if '/styles/' in u]}")
    attr = page.locator(".maplibregl-ctrl-attrib").inner_text()
    need = "© OpenStreetMap contributors (ODbL) · Nền thế giới: Protomaps · Hành chính: thanglequoc (MIT), HuyChuong (CC BY 4.0) · Ảnh vệ tinh: Copernicus Sentinel-2 (ESA) · Địa hình: USGS SRTM · opengis.vn"
    check("   Ghi công OpenGIS hiển thị đủ nguyên văn", need in attr)
    mapbox.screenshot(path=f"{OUT}/1_loaded.png")
    page.evaluate("() => document.querySelectorAll('.maplibregl-marker').forEach(m => m.style.opacity = '0')")
    mapbox.screenshot(path=f"{OUT}/5_routes.png")
    page.evaluate("() => document.querySelectorAll('.maplibregl-marker').forEach(m => m.style.opacity = '')")
    from PIL import Image
    im = Image.open(f"{OUT}/5_routes.png").convert("RGB")
    def count(rgb, tol=40):
        return sum(1 for px in im.getdata() if all(abs(a - c) <= tol for a, c in zip(px, rgb)))
    blue, red = count((37, 99, 235)), count((220, 38, 38))
    check("5. Tuyến hiển thị (pixel màu tuyến xe đang chạy / xe trễ trên canvas)", blue > 200 and red > 0, f"xanh {blue}, đỏ {red}")


    monitor = api("/ext/api/monitor", seed["nv_token"])
    with_gps = [r for r in monitor if (r.get("live") or {}).get("last_timestamp")]
    vehicles = page.locator(".maplibregl-marker", has_text="XE")
    check("3. Marker xe = số tuyến có GPS", vehicles.count() == len(with_gps), f"{vehicles.count()} xe")
    total = sum(len(r["stops"]) for r in monitor)
    info = page.evaluate("""() => [...document.querySelectorAll('.maplibregl-marker')].filter(m => m.textContent !== 'XE')
        .map(m => ({cluster: !!m.title, text: m.textContent, visible: getComputedStyle(m).visibility !== 'hidden'}))""")
    stops_dom = [m for m in info if not m["cluster"]]
    clusters = [m for m in info if m["cluster"]]
    visible = [m for m in stops_dom if m["visible"]]
    check("6. Đủ marker điểm giao; nhìn xa: điểm ẩn đều nằm trong cụm (không mất điểm)",
          len(stops_dom) == total and len(visible) + sum(int(c["text"]) for c in clusters) == total,
          f"{len(stops_dom)}/{total} marker, {len(visible)} đang hiện + {len(clusters)} cụm {[c['text'] for c in clusters]}")
    labels = sorted((m["text"] for m in stops_dom), key=int)
    seqs_r1 = [s["seq"] for s in next(r for r in monitor if r["route_id"] == seed["r1"])["stops"]]
    check("   Số thứ tự theo từng tuyến (mỗi tuyến bắt đầu từ 1)", labels.count("1") == len(monitor) and labels[-1] == "30",
          f"thứ tự tuyến 1: {seqs_r1}")
    page.locator(".maplibregl-ctrl-zoom-in").click(); page.wait_for_timeout(600)
    page.locator(".maplibregl-ctrl-zoom-in").click(); page.wait_for_timeout(600)
    page.locator(".maplibregl-ctrl-zoom-in").click(); page.wait_for_timeout(600)
    page.locator(".maplibregl-ctrl-zoom-in").click(); page.wait_for_timeout(1200)
    n_cl = page.locator(".maplibregl-marker[title$='bấm để phóng to']").count()
    check("   Phóng to (zoom >= 14): không còn cụm", n_cl == 0, f"{n_cl} cụm")

    r1 = next(r for r in monitor if r["route_id"] == seed["r1"])
    veh = None
    for i in range(vehicles.count()):
        vehicles.nth(i).evaluate("e => e.click()"); page.wait_for_timeout(400)
        pops = page.locator(".maplibregl-popup-content")
        if pops.count() and "TRUCK_A" in pops.last.inner_text():
            veh = vehicles.nth(i)
        close_popups(page)
    check("   Có marker xe TRUCK_A", veh is not None)
    veh.evaluate("e => e.click()"); page.wait_for_timeout(500)
    pop = page.locator(".maplibregl-popup-content").last.inner_text()
    check("7. Popup xe: ETA điểm tiếp theo/điểm cuối, quãng đường, rủi ro khớp API",
          f"{r1['live']['current_eta_min']} phút" in pop and f"{r1['live']['eta_to_last_stop_min']} phút" in pop
          and f"{r1['live']['remaining_total_distance_km']} km" in pop and "Đúng hạn" in pop, pop.replace("\n", " | ")[:260])
    close_popups(page)
    r2 = next(r for r in monitor if r["route_id"] == seed["r2"])
    e_last = r2["live"]["stop_etas"][-1]
    target = page.locator(".maplibregl-marker", has_text=str(len(r2["stops"]))).filter(has_not_text="XE")
    found = False
    for i in range(target.count()):
        target.nth(i).evaluate("e => e.click()"); page.wait_for_timeout(400)
        txt = page.locator(".maplibregl-popup-content").last.inner_text()
        if e_last["order_id"] in txt:
            found = True
            check("   Popup điểm giao cuối tuyến 2: ETA + quãng đường + rủi ro riêng của điểm khớp API",
                  f"{e_last['eta_min']} phút" in txt and f"{e_last['distance_km']} km" in txt and "Dự báo trễ" in txt, txt.replace("\n", " | ")[:260])
            break
    check("   Tìm thấy marker điểm cuối tuyến 2", found)
    close_popups(page)

    page.evaluate("""() => { document.querySelector('.maplibregl-canvas').dataset.probe = 'giu-nguyen';
        document.querySelectorAll('.maplibregl-marker').forEach(m => m.dataset.probe = 'cu'); }""")
    before_styles = sum("/styles/" in u for u in reqs)
    before_pos = veh.evaluate("e => e.style.transform")
    api(f"/ext/api/routes/{seed['r1']}/gps", seed["s1_token"], {"lat": 10.7790, "lng": 106.7010, "speed_kmh": 28,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    page.wait_for_timeout(14000)
    same_canvas = page.evaluate("() => document.querySelector('.maplibregl-canvas').dataset.probe") == "giu-nguyen"
    after_pos = veh.evaluate("e => e.style.transform")
    kept = page.evaluate("() => [...document.querySelectorAll('.maplibregl-marker')].filter(m => m.dataset.probe === 'cu').length")
    check("4. GPS mới: cùng canvas, không nạp lại style, marker xe dời chỗ, marker cũ được giữ",
          same_canvas and sum("/styles/" in u for u in reqs) == before_styles and before_pos != after_pos and kept >= total,
          f"marker giữ lại {kept}, vị trí {before_pos[:40]} -> {after_pos[:40]}")
    m2 = api("/ext/api/monitor", seed["nv_token"])
    r1b = next(r for r in m2 if r["route_id"] == seed["r1"])
    veh.evaluate("e => e.click()"); page.wait_for_timeout(500)
    pop = page.locator(".maplibregl-popup-content").last.inner_text()
    check("   Sau GPS mới, popup xe hiện ETA mới của API", f"{r1b['live']['current_eta_min']} phút" in pop,
          f"API {r1b['live']['current_eta_min']} phút")
    close_popups(page)

    n_before = len(reqs)
    page.get_by_role("button", name="Vệ tinh", exact=True).click(); page.wait_for_timeout(3000)
    new = reqs[n_before:]
    check("2. Đổi sang 'Vệ tinh': nạp style-satellite + tile ảnh vệ tinh, giữ marker",
          any("style-satellite.json" in u for u in new) and any("/imagery/satellite/" in u for u in new)
          and page.locator(".maplibregl-marker").count() >= total + len(with_gps)
          and page.evaluate("() => document.querySelector('.maplibregl-canvas').dataset.probe") == "giu-nguyen",
          f"style {[u.rsplit('/',1)[1] for u in new if '/styles/' in u]}, tile vệ tinh {sum('/imagery/satellite/' in u for u in new)}, marker {page.locator('.maplibregl-marker').count()}")
    page.evaluate("() => document.querySelectorAll('.maplibregl-marker').forEach(m => m.style.opacity = '0')")
    mapbox.screenshot(path=f"{OUT}/2_satellite.png")
    page.evaluate("() => document.querySelectorAll('.maplibregl-marker').forEach(m => m.style.opacity = '')")
    im = Image.open(f"{OUT}/2_satellite.png").convert("RGB")
    check("   Tuyến được vẽ lại sau khi đổi style", count((37, 99, 235)) > 300)
    page.get_by_role("button", name="Nền tối", exact=True).click(); page.wait_for_timeout(2000)
    check("   Đổi sang 'Nền tối'", any("style-osm-dark.json" in u for u in reqs[n_before:]))
    page.get_by_role("button", name="Tiêu chuẩn", exact=True).click(); page.wait_for_timeout(2000)

    page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
    box = mapbox.bounding_box()
    for _ in range(3):
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.wheel(0, 600); page.wait_for_timeout(800)
    page.wait_for_timeout(1500)
    clusters = page.locator(".maplibregl-marker[title$='bấm để phóng to']")
    check("Gom cụm khi nhìn xa (>=30 điểm, zoom < 14)", clusters.count() > 0, f"{clusters.count()} cụm")
    mapbox.screenshot(path=f"{OUT}/cluster.png")

    page.get_by_role("button", name="Mở Theo dõi GPS").click()
    page.wait_for_selector(".maplibregl-canvas", timeout=30000); page.wait_for_timeout(3000)
    check("8. Trang Theo dõi GPS (chức năng cũ) vẫn hiện bản đồ", page.locator(".maplibregl-canvas").count() >= 1
          and page.get_by_text("Không thể tải dữ liệu bản đồ").count() == 0)
    page.screenshot(path=f"{OUT}/8_tracking.png")
    check("8. Không có lỗi JavaScript trên trang", not errors, "; ".join(errors)[:300])
    b.close()
print(f"\n{sum(r[1] for r in results)}/{len(results)} đạt")
sys.exit(0 if all(r[1] for r in results) else 1)
