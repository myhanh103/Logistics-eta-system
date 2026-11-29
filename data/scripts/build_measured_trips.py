"""
Gom dữ liệu chuyến đi ĐO THẬT thành data/measured_trips.csv (label_type = "measured").

Hai nguồn đầu vào (dùng một hoặc cả hai):

1. Ghi tay: data/measured/manual_trips.csv
   Sao chép từ data/measured/manual_trips_template.csv, mỗi chuyến một dòng:
   giờ xuất phát, giờ đến, điểm đi, điểm đến, phương tiện, cách đo...

2. File GPS: data/measured/gps_logs/*.gpx hoặc *.csv
   Xuất từ app ghi GPS trên điện thoại (GPS Logger, Geo Tracker, Strava...). Mỗi file
   là MỘT chuyến. CSV cần các cột thời gian + vĩ độ + kinh độ (tên cột như
   time/timestamp, lat/latitude, lon/lng/longitude).
   Script bỏ phần đứng yên ở đầu và cuối chuyến (trong bán kính 40 m), tính quãng
   đường theo vết GPS và gán tuyến R1-R3 / ODxx nếu điểm đầu-cuối nằm gần (<= 400 m).

    python data/scripts/build_measured_trips.py

Sau đó train lại: python ml/training/train_route_eta_model.py
(script train tự dùng data/measured_trips.csv và báo MAE riêng cho dữ liệu đo thật).
"""

from __future__ import annotations

import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
MEASURED_DIR = REPO_ROOT / "data" / "measured"
MANUAL_FILE = MEASURED_DIR / "manual_trips.csv"
GPS_DIR = MEASURED_DIR / "gps_logs"
OUTPUT_FILE = REPO_ROOT / "data" / "measured_trips.csv"
ROUTE_FILES = [REPO_ROOT / "data" / "trips_history.csv", REPO_ROOT / "data" / "od_pairs_extra.csv"]

STATIONARY_RADIUS_M = 40
MATCH_RADIUS_M = 400
VN_OFFSET = pd.Timedelta(hours=7)


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(h))


# ---------------------------------------------------------------------------
# Tuyến đã biết (để gán route_id)
# ---------------------------------------------------------------------------
def known_routes() -> pd.DataFrame:
    cols = ["route_id", "origin_lat", "origin_lon", "dest_lat", "dest_lon"]
    frames = []
    for f in ROUTE_FILES:
        if f.exists():
            df = pd.read_csv(f, encoding="utf-8-sig")
            if set(cols) <= set(df.columns):
                frames.append(df[cols].drop_duplicates("route_id"))
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=cols)


def match_route(routes: pd.DataFrame, olat, olon, dlat, dlon) -> str | None:
    best, best_d = None, None
    for r in routes.itertuples(index=False):
        d = max(haversine_m(olat, olon, r.origin_lat, r.origin_lon),
                haversine_m(dlat, dlon, r.dest_lat, r.dest_lon))
        if d <= MATCH_RADIUS_M and (best_d is None or d < best_d):
            best, best_d = r.route_id, d
    return best


# ---------------------------------------------------------------------------
# Đọc file GPS
# ---------------------------------------------------------------------------
def read_gpx(path: Path) -> pd.DataFrame:
    root = ET.parse(path).getroot()
    rows = []
    for el in root.iter():
        if el.tag.split("}")[-1] != "trkpt":
            continue
        t = next((c.text for c in el if c.tag.split("}")[-1] == "time"), None)
        rows.append({"time": t, "lat": float(el.get("lat")), "lon": float(el.get("lon"))})
    return pd.DataFrame(rows)


def read_gps_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, encoding="utf-8-sig")
    lower = {c.lower().strip(): c for c in df.columns}

    def pick(*names):
        for n in names:
            if n in lower:
                return lower[n]
        raise ValueError(f"{path.name}: thiếu cột {' / '.join(names)}")

    return pd.DataFrame({
        "time": df[pick("time", "timestamp", "datetime", "date time", "date_time")],
        "lat": pd.to_numeric(df[pick("lat", "latitude")], errors="coerce"),
        "lon": pd.to_numeric(df[pick("lon", "lng", "longitude", "long")], errors="coerce"),
    })


def to_vietnam_time(series: pd.Series) -> pd.Series:
    """Giờ có múi giờ (vd. ...Z trong GPX) -> giờ Việt Nam; giờ không múi giờ giữ nguyên."""
    parsed = pd.to_datetime(series, errors="coerce", utc=False, format="mixed")
    if getattr(parsed.dt, "tz", None) is not None:
        return parsed.dt.tz_convert("Asia/Ho_Chi_Minh").dt.tz_localize(None)
    return parsed


def trip_from_track(path: Path, routes: pd.DataFrame) -> dict | None:
    track = read_gpx(path) if path.suffix.lower() == ".gpx" else read_gps_csv(path)
    track["time"] = to_vietnam_time(track["time"])
    track = track.dropna().sort_values("time").reset_index(drop=True)
    if len(track) < 3:
        print(f"   ! {path.name}: quá ít điểm GPS, bỏ qua")
        return None

    # Bỏ phần đứng yên ở đầu/cuối (đang chờ, chưa đi / đã tới nơi)
    lat0, lon0 = track.loc[0, ["lat", "lon"]]
    lat1, lon1 = track.loc[len(track) - 1, ["lat", "lon"]]
    start = next((i for i, r in track.iterrows()
                  if haversine_m(lat0, lon0, r.lat, r.lon) > STATIONARY_RADIUS_M), 0)
    end = next((i for i in range(len(track) - 1, -1, -1)
                if haversine_m(lat1, lon1, track.loc[i, "lat"], track.loc[i, "lon"]) > STATIONARY_RADIUS_M),
               len(track) - 1)
    start, end = max(start - 1, 0), min(end + 1, len(track) - 1)
    moving = track.iloc[start:end + 1]
    if len(moving) < 2:
        print(f"   ! {path.name}: không thấy di chuyển, bỏ qua")
        return None

    distance_m = sum(haversine_m(a.lat, a.lon, b.lat, b.lon)
                     for a, b in zip(moving.itertuples(), moving.iloc[1:].itertuples()))
    o, d = moving.iloc[0], moving.iloc[-1]
    minutes = (d.time - o.time).total_seconds() / 60
    if minutes <= 0:
        print(f"   ! {path.name}: thời gian không hợp lệ, bỏ qua")
        return None
    return {
        "trip_id": f"M_{path.stem}",
        "route_id": match_route(routes, o.lat, o.lon, d.lat, d.lon) or f"M_{path.stem}",
        "departure_time_full": o.time,
        "arrival_time_full": d.time,
        "actual_travel_time": round(minutes, 1),
        "distance_km": round(distance_m / 1000, 2),
        "origin_lat": round(o.lat, 6), "origin_lon": round(o.lon, 6),
        "dest_lat": round(d.lat, 6), "dest_lon": round(d.lon, 6),
        "vehicle": "",
        "method": "gps_log",
        "notes": path.name,
    }


# ---------------------------------------------------------------------------
# Đọc file ghi tay
# ---------------------------------------------------------------------------
def trips_from_manual(routes: pd.DataFrame) -> list[dict]:
    df = pd.read_csv(MANUAL_FILE, encoding="utf-8-sig", dtype=str).fillna("")
    trips = []
    for i, r in df.iterrows():
        line = i + 2  # dòng trong file (tính cả tiêu đề)
        try:
            dep = pd.to_datetime(f"{r['date']} {r['departure_time']}")
            arr = pd.to_datetime(f"{r['date']} {r['arrival_time']}")
            if arr < dep:  # qua nửa đêm
                arr += pd.Timedelta(days=1)
            olat, olon = float(r["origin_lat"]), float(r["origin_lon"])
            dlat, dlon = float(r["dest_lat"]), float(r["dest_lon"])
        except (ValueError, KeyError) as exc:
            print(f"   ! manual_trips.csv dòng {line}: thiếu/sai dữ liệu ({exc}), bỏ qua")
            continue
        minutes = (arr - dep).total_seconds() / 60
        if not 1 <= minutes <= 240:
            print(f"   ! manual_trips.csv dòng {line}: thời gian {minutes:.0f} phút bất thường, bỏ qua")
            continue
        distance = float(r["distance_km"]) if r.get("distance_km") else round(
            haversine_m(olat, olon, dlat, dlon) / 1000 * 1.35, 2)  # ước lượng nếu không ghi
        trips.append({
            "trip_id": r.get("trip_id") or f"MAN_{line:03d}",
            "route_id": r.get("route_id") or match_route(routes, olat, olon, dlat, dlon) or f"MAN_{line:03d}",
            "departure_time_full": dep,
            "arrival_time_full": arr,
            "actual_travel_time": round(minutes, 1),
            "distance_km": distance,
            "origin_lat": olat, "origin_lon": olon, "dest_lat": dlat, "dest_lon": dlon,
            "vehicle": r.get("vehicle", ""),
            "method": r.get("method", "manual"),
            "notes": r.get("notes", ""),
        })
    return trips


def main() -> None:
    routes = known_routes()
    trips: list[dict] = []

    if MANUAL_FILE.exists():
        manual = trips_from_manual(routes)
        print(f"Ghi tay: {len(manual)} chuyến ({MANUAL_FILE.relative_to(REPO_ROOT)})")
        trips += manual
    gps_files = sorted(list(GPS_DIR.glob("*.gpx")) + list(GPS_DIR.glob("*.csv"))) if GPS_DIR.exists() else []
    for path in gps_files:
        try:
            trip = trip_from_track(path, routes)
        except (ValueError, ET.ParseError) as exc:
            print(f"   ! {path.name}: {exc}")
            continue
        if trip:
            trips.append(trip)
    if gps_files:
        print(f"File GPS: {len(gps_files)} file")

    if not trips:
        sys.exit(f"Chưa có chuyến nào. Điền {MANUAL_FILE.relative_to(REPO_ROOT)} (mẫu: manual_trips_template.csv) "
                 f"hoặc đặt file GPS vào {GPS_DIR.relative_to(REPO_ROOT)}/")

    out = pd.DataFrame(trips)
    dep = pd.to_datetime(out["departure_time_full"])
    out["date"] = dep.dt.strftime("%Y-%m-%d")
    out["departure_time"] = dep.dt.strftime("%H:%M")
    out["hour"] = dep.dt.hour
    out["day_of_week"] = dep.dt.dayofweek
    out["departure_time_full"] = dep.dt.strftime("%Y-%m-%d %H:%M:%S")
    out["arrival_time_full"] = pd.to_datetime(out["arrival_time_full"]).dt.strftime("%Y-%m-%d %H:%M:%S")
    out["data_source"] = "field_measurement"
    out["label_type"] = "measured"
    out = out.sort_values("departure_time_full").drop_duplicates("trip_id", keep="last")
    out.to_csv(OUTPUT_FILE, index=False, encoding="utf-8-sig")

    print(f"\nĐã ghi {len(out)} chuyến đo thật -> {OUTPUT_FILE.relative_to(REPO_ROOT)}")
    print(out.groupby("route_id")["actual_travel_time"].agg(["count", "mean"]).round(1).to_string())
    unmatched = out[~out["route_id"].isin(routes["route_id"])]
    if len(unmatched):
        print(f"\n{len(unmatched)} chuyến không trùng tuyến đã biết; vẫn dùng được (model không cần route_id).")


if __name__ == "__main__":
    main()
