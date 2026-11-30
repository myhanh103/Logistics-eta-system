"""
Tạo thêm cặp điểm đi-đến trong TP.HCM để thu dữ liệu TomTom (và dữ liệu đo thật).

Vì sao: model ETA mới dự báo kém cho tuyến chưa từng thấy vì dữ liệu chỉ có 3 tuyến.
Thêm 20-30 cặp điểm ở nhiều quận giúp model học được "kiểu đường" khác nhau.

Cách làm: lấy tọa độ các địa điểm quen thuộc (danh sách PLACES bên dưới, sửa thoải mái)
bằng Nominatim/OpenStreetMap, rồi ghép thành các cặp cách nhau 2-10 km.

    python data/scripts/make_od_pairs.py                 # 25 cặp
    python data/scripts/make_od_pairs.py --pairs 30 --min-km 3 --max-km 12

Kết quả:
  data/raw/geocoded_places.csv  tọa độ từng địa điểm (KIỂM TRA LẠI, sửa tay nếu sai,
                                chạy lại script sẽ dùng file này, không hỏi Nominatim nữa)
  data/od_pairs_extra.csv       danh sách cặp điểm, dùng cho collect_tomtom.py:

    python data/scripts/collect_tomtom.py --routes-file data/od_pairs_extra.csv --step 60 --hours 6-22

  (25 cặp x 7 ngày x 17 giờ = 2.975 request: ~2 ngày với 1 key miễn phí, chạy lại lệnh
  vào ngày hôm sau để tiếp tục)
"""

from __future__ import annotations

import argparse
import math
import random
import time
from pathlib import Path

import pandas as pd
import requests

REPO_ROOT = Path(__file__).resolve().parents[2]
PLACES_FILE = REPO_ROOT / "data" / "raw" / "geocoded_places.csv"
OUTPUT_FILE = REPO_ROOT / "data" / "od_pairs_extra.csv"

NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "LogisticsETA-StudentProject/1.0 (github.com/myhanh103/Logistics-eta-system)"
HCMC_VIEWBOX = "106.35,11.17,107.05,10.35"

# Địa điểm quen thuộc ở các quận nội thành (sửa/thêm theo khu vực nghiên cứu của nhóm)
PLACES = [
    "Nhà thờ Đức Bà Sài Gòn",
    "Chợ Bến Thành",
    "Công viên Tao Đàn",
    "Hồ Con Rùa",
    "Chợ Tân Định",
    "Bệnh viện Chợ Rẫy",
    "Chợ Bình Tây",
    "Đại học Bách khoa Thành phố Hồ Chí Minh",
    "Vạn Hạnh Mall",
    "Công viên Đầm Sen",
    "Crescent Mall",
    "Trung tâm Hội chợ và Triển lãm Sài Gòn",
    "Landmark 81",
    "Chợ Bà Chiểu",
    "Công viên Hoàng Văn Thụ",
    "Công viên Gia Định",
    "Aeon Mall Tân Phú Celadon",
    "Vincom Mega Mall Thảo Điền",
    "Bến Bạch Đằng",
    "Thảo Cầm Viên Sài Gòn",
]


def haversine_km(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def geocode(names: list[str]) -> pd.DataFrame:
    known = pd.read_csv(PLACES_FILE) if PLACES_FILE.exists() else pd.DataFrame(columns=["name", "lat", "lon", "display_name"])
    rows = known.to_dict("records")
    todo = [n for n in names if n not in set(known["name"])]
    for i, name in enumerate(todo, 1):
        if i > 1:
            time.sleep(1.1)  # chính sách Nominatim: tối đa 1 request/giây
        try:
            resp = requests.get(NOMINATIM, params={
                "q": name, "format": "jsonv2", "limit": 1, "countrycodes": "vn",
                "viewbox": HCMC_VIEWBOX, "bounded": 1,
            }, headers={"User-Agent": USER_AGENT}, timeout=15)
            resp.raise_for_status()
            found = resp.json()
        except (requests.RequestException, ValueError) as exc:
            print(f"   ! {name}: lỗi {exc}")
            continue
        if not found:
            print(f"   ! {name}: không tìm thấy, bỏ qua (có thể tự thêm tọa độ vào {PLACES_FILE.name})")
            continue
        rows.append({"name": name, "lat": float(found[0]["lat"]), "lon": float(found[0]["lon"]),
                     "display_name": found[0].get("display_name", "")})
        print(f"   {name}: {rows[-1]['lat']:.5f}, {rows[-1]['lon']:.5f}")
    places = pd.DataFrame(rows).drop_duplicates("name")
    PLACES_FILE.parent.mkdir(parents=True, exist_ok=True)
    places.to_csv(PLACES_FILE, index=False, encoding="utf-8-sig")
    return places[places["name"].isin(names) | ~places["name"].isin(PLACES)]


def make_pairs(places: pd.DataFrame, n: int, min_km: float, max_km: float, seed: int) -> pd.DataFrame:
    pts = places.to_dict("records")
    candidates = []
    for a in pts:
        for b in pts:
            if a["name"] == b["name"]:
                continue
            d = haversine_km((a["lat"], a["lon"]), (b["lat"], b["lon"]))
            if min_km <= d <= max_km:
                candidates.append((a, b, d))
    random.Random(seed).shuffle(candidates)

    # Mỗi địa điểm dùng tối đa 4 lần để các cặp trải đều, không lặp lại cặp ngược chiều
    used, chosen, seen = {}, [], set()
    for a, b, d in candidates:
        key = frozenset((a["name"], b["name"]))
        if key in seen or used.get(a["name"], 0) >= 4 or used.get(b["name"], 0) >= 4:
            continue
        seen.add(key)
        used[a["name"]] = used.get(a["name"], 0) + 1
        used[b["name"]] = used.get(b["name"], 0) + 1
        chosen.append((a, b, d))
        if len(chosen) == n:
            break

    return pd.DataFrame([{
        "route_id": f"OD{i:02d}",
        "route_name": f"{a['name']} -> {b['name']}",
        "origin_lat": round(a["lat"], 6), "origin_lon": round(a["lon"], 6),
        "dest_lat": round(b["lat"], 6), "dest_lon": round(b["lon"], 6),
        "straight_km": round(d, 2),
    } for i, (a, b, d) in enumerate(chosen, 1)])


def main() -> None:
    parser = argparse.ArgumentParser(description="Tạo cặp điểm đi-đến trong TP.HCM")
    parser.add_argument("--pairs", type=int, default=25)
    parser.add_argument("--min-km", type=float, default=2.0, help="Khoảng cách đường chim bay tối thiểu")
    parser.add_argument("--max-km", type=float, default=10.0)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    print(f"Lấy tọa độ {len(PLACES)} địa điểm (đã có trong {PLACES_FILE.name} thì dùng lại)...")
    places = geocode(PLACES)
    if len(places) < 4:
        raise SystemExit("[LỖI] Quá ít địa điểm có tọa độ để ghép cặp.")
    pairs = make_pairs(places, args.pairs, args.min_km, args.max_km, args.seed)
    pairs.to_csv(OUTPUT_FILE, index=False, encoding="utf-8-sig")
    print(f"\nĐã tạo {len(pairs)} cặp -> {OUTPUT_FILE.relative_to(REPO_ROOT)}")
    if len(pairs) < args.pairs:
        print("   (ít hơn yêu cầu: thêm địa điểm vào PLACES hoặc nới --min-km/--max-km)")
    print("Kiểm tra lại tọa độ trong data/raw/geocoded_places.csv trước khi thu TomTom.")


if __name__ == "__main__":
    main()
