"""
Thu thập thời gian di chuyển dự báo (có tính kẹt xe lịch sử) từ TomTom Routing API
cho các tuyến R1-R3, rồi xuất ra CSV cùng định dạng với data/trips_history.csv.

Ý tưởng: TomTom cho phép đặt `departAt` ở tương lai và dự báo thời gian đi dựa trên
dữ liệu giao thông lịch sử của họ. Vì vậy chỉ cần quét 1 tuần x mỗi 15 phút là có đủ
mọi khung giờ, không phải chờ thu theo thời gian thực.

LƯU Ý KHI DÙNG KẾT QUẢ:
  - Đây là DỰ BÁO của TomTom, không phải thời gian đo thật. Mọi dòng được gắn
    label_type = "map_api_forecast", data_source = "tomtom_api".
  - Dự báo lịch sử gần như cố định theo (thứ, giờ) nên quét nhiều tuần không thêm
    thông tin; 1 tuần với bước 15 phút là đủ.
  - Kiểm tra điều khoản sử dụng của TomTom trước khi dùng dữ liệu cho đồ án.

Cách dùng (chạy từ thư mục gốc repo):
  # 1. Xem trước sẽ gọi bao nhiêu request, không tốn quota
  python data/scripts/collect_tomtom.py --dry-run

  # 2. Thử 5 request để kiểm tra key và độ phủ dữ liệu ở TP.HCM
  set TOMTOM_API_KEY=xxxxx          (Windows CMD)
  $env:TOMTOM_API_KEY="xxxxx"       (PowerShell)
  export TOMTOM_API_KEY=xxxxx       (macOS/Linux)
  python data/scripts/collect_tomtom.py --limit 5

  # 3. Chạy đủ (mặc định 3 tuyến x 7 ngày x 96 mốc = 2.016 request, ~10 phút)
  python data/scripts/collect_tomtom.py

  Bị ngắt giữa chừng (mất mạng, hết quota ngày)? Chạy lại đúng lệnh cũ: script tự bỏ qua
  các mốc đã lấy được (dữ liệu thô lưu ở data/raw/tomtom/tomtom_raw.csv).

Kết quả: data/tomtom_trips.csv  (dùng với ml/training/train_pipeline.py --data ...)

CHẾ ĐỘ TRỰC TIẾP (--live): mỗi lần chạy hỏi TomTom thời gian đi NGAY LÚC NÀY cho mọi
tuyến, tức là tính cả giao thông đang diễn ra (kẹt xe, sự cố), không phải dự báo lịch sử.
Chạy định kỳ bằng cron (VPS) hoặc Task Scheduler, xem docs/thu-thap-tomtom-truc-tiep.md:
  python data/scripts/collect_tomtom.py --live
  - Bỏ qua tuyến đã có dữ liệu trong --min-gap phút gần nhất (mặc định 10), nên cron chạy
    trùng hay chạy lại cũng không sinh dòng lặp.
  - Kết quả: data/tomtom_live.csv, label_type = "map_api_live", data_source = "tomtom_live".
    Dữ liệu thô: data/raw/tomtom/tomtom_live_raw.csv.
  - Lỗi key / hết quota: thoát với mã 1 (xem log), dữ liệu đã có không bị ảnh hưởng.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ROUTES_FILE = REPO_ROOT / "data" / "trips_history.csv"
RAW_FILE = REPO_ROOT / "data" / "raw" / "tomtom" / "tomtom_raw.csv"
OUTPUT_FILE = REPO_ROOT / "data" / "tomtom_trips.csv"
LIVE_RAW_FILE = REPO_ROOT / "data" / "raw" / "tomtom" / "tomtom_live_raw.csv"
LIVE_OUTPUT_FILE = REPO_ROOT / "data" / "tomtom_live.csv"
LIVE_LOCK_FILE = REPO_ROOT / "data" / "raw" / "tomtom" / ".live.lock"

TOMTOM_BASE_URL = "https://api.tomtom.com"
VN_TZ = timezone(timedelta(hours=7))
FREE_DAILY_QUOTA = 2500  # request non-tile miễn phí mỗi ngày của gói Freemium

RAW_COLUMNS = [
    "route_id", "depart_at", "status", "http_code", "error",
    "length_m", "travel_time_s", "no_traffic_time_s", "historic_traffic_time_s",
    "live_traffic_time_s", "traffic_delay_s", "arrival_time",
    "travel_mode", "fetched_at",
]


# ---------------------------------------------------------------------------
# Lịch quét
# ---------------------------------------------------------------------------
def next_monday(today: date) -> date:
    """Thứ Hai gần nhất, cách hôm nay ít nhất 1 ngày (departAt phải ở tương lai)."""
    days_ahead = (7 - today.weekday()) % 7 or 7
    return today + timedelta(days=days_ahead)


def build_schedule(start: date, days: int, step_min: int, hours: list[int]) -> list[datetime]:
    slots = []
    for d in range(days):
        day = start + timedelta(days=d)
        for minute in range(0, 24 * 60, step_min):
            if minute // 60 in hours:
                slots.append(datetime(day.year, day.month, day.day, tzinfo=VN_TZ)
                             + timedelta(minutes=minute))
    return slots


def parse_hours(spec: str) -> list[int]:
    """'0-23' hoặc '0,6-23' -> danh sách giờ."""
    hours: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            hours.update(range(int(a), int(b) + 1))
        elif part:
            hours.add(int(part))
    bad = [h for h in hours if not 0 <= h <= 23]
    if bad:
        raise ValueError(f"Giờ không hợp lệ: {bad}")
    return sorted(hours)


# ---------------------------------------------------------------------------
# Tuyến
# ---------------------------------------------------------------------------
def all_known_routes(extra_file: Path) -> pd.DataFrame:
    """Tuyến R1-R3 + các cặp điểm trong file đang quét: dùng để dựng tomtom_trips.csv,
    để dữ liệu thô của các lần quét trước (file tuyến khác) không bị mất tọa độ."""
    files = [DEFAULT_ROUTES_FILE]
    if extra_file.resolve() != DEFAULT_ROUTES_FILE.resolve():
        files.append(extra_file)
    extra_default = REPO_ROOT / "data" / "od_pairs_extra.csv"
    if extra_default.exists() and extra_default not in files:
        files.append(extra_default)
    frames = [load_routes(f, None) for f in files if f.exists()]
    return pd.concat(frames).drop_duplicates("route_id", keep="last").reset_index(drop=True)


def load_routes(path: Path, only: list[str] | None) -> pd.DataFrame:
    cols = ["route_id", "route_name", "origin_lat", "origin_lon", "dest_lat", "dest_lon"]
    df = pd.read_csv(path, encoding="utf-8-sig")
    missing = [c for c in cols if c not in df.columns]
    if missing:
        sys.exit(f"[LỖI] File tuyến {path} thiếu cột: {missing}")
    routes = df[cols].drop_duplicates("route_id").reset_index(drop=True)
    if only:
        routes = routes[routes["route_id"].isin(only)]
        if routes.empty:
            sys.exit(f"[LỖI] Không tìm thấy tuyến nào trong {only}")
    return routes


# ---------------------------------------------------------------------------
# Gọi API
# ---------------------------------------------------------------------------
class QuotaOrKeyError(RuntimeError):
    pass


def fetch_route(session: requests.Session, base_url: str, key: str, route, depart_at: datetime | None,
                travel_mode: str, max_retries: int = 5) -> dict:
    """depart_at = None: xuất phát ngay lúc này (giao thông trực tiếp)."""
    locations = f"{route.origin_lat},{route.origin_lon}:{route.dest_lat},{route.dest_lon}"
    url = f"{base_url}/routing/1/calculateRoute/{locations}/json"
    params = {
        "key": key,
        "departAt": "now" if depart_at is None else depart_at.isoformat(timespec="seconds"),
        "traffic": "true",
        "travelMode": travel_mode,
        "routeType": "fastest",
        "computeTravelTimeFor": "all",
        "routeRepresentation": "summaryOnly",
    }
    row = {"route_id": route.route_id, "depart_at": params["departAt"], "travel_mode": travel_mode}
    if depart_at is None:
        # Ghi giờ thật lúc gọi (giờ VN) để dựng giờ xuất phát cho chuyến
        row["depart_at"] = datetime.now(VN_TZ).isoformat(timespec="seconds")

    for attempt in range(max_retries):
        try:
            resp = session.get(url, params=params, timeout=30)
        except requests.RequestException as exc:
            wait = 2 ** attempt
            print(f"   ! Lỗi mạng ({exc.__class__.__name__}), thử lại sau {wait}s")
            time.sleep(wait)
            continue

        if resp.status_code == 200:
            summary = resp.json()["routes"][0]["summary"]
            row.update({
                "status": "ok", "http_code": 200, "error": "",
                "length_m": summary.get("lengthInMeters"),
                "travel_time_s": summary.get("travelTimeInSeconds"),
                "no_traffic_time_s": summary.get("noTrafficTravelTimeInSeconds"),
                "historic_traffic_time_s": summary.get("historicTrafficTravelTimeInSeconds"),
                "live_traffic_time_s": summary.get("liveTrafficIncidentsTravelTimeInSeconds"),
                "traffic_delay_s": summary.get("trafficDelayInSeconds"),
                "arrival_time": summary.get("arrivalTime"),
            })
            return row

        if resp.status_code in (429, 500, 502, 503, 504):
            wait = min(60, 2 ** (attempt + 1))
            print(f"   ! HTTP {resp.status_code}, thử lại sau {wait}s")
            time.sleep(wait)
            continue

        if resp.status_code in (401, 403):
            raise QuotaOrKeyError(
                f"HTTP {resp.status_code}: API key sai, chưa bật Routing API, hoặc đã hết quota hôm nay. "
                f"Chi tiết: {resp.text[:200]}")

        # 400/404...: lỗi của riêng request này (vd. không tìm được tuyến) -> ghi lại, đi tiếp
        row.update({"status": "error", "http_code": resp.status_code, "error": resp.text[:300]})
        return row

    row.update({"status": "error", "http_code": "", "error": f"hết {max_retries} lần thử"})
    return row


def load_done(raw_file: Path) -> set[tuple[str, str]]:
    if not raw_file.exists():
        return set()
    raw = pd.read_csv(raw_file, dtype=str)
    ok = raw[raw["status"] == "ok"]
    return set(zip(ok["route_id"], ok["depart_at"]))


# ---------------------------------------------------------------------------
# Chuyển dữ liệu thô -> định dạng trips_history
# ---------------------------------------------------------------------------
def time_slot(hour: int) -> str:
    # Cùng cách chia với data/trips_history.csv
    if hour <= 5:
        return "dem"
    if hour == 6:
        return "sang_som"
    if hour <= 9:
        return "cao_diem_sang"
    if hour <= 14:
        return "trua"
    if hour <= 19:
        return "cao_diem_chieu"
    return "toi"


def build_trips(raw_file: Path, routes: pd.DataFrame, output_file: Path, live: bool = False) -> pd.DataFrame:
    raw = pd.read_csv(raw_file)
    raw = raw[raw["status"] == "ok"].drop_duplicates(["route_id", "depart_at"], keep="last")
    if raw.empty:
        print("[!] Chưa có dòng dữ liệu hợp lệ nào để xuất.")
        return raw

    dep = pd.to_datetime(raw["depart_at"].str[:19])  # giờ địa phương VN, bỏ phần +07:00
    out = pd.DataFrame({
        "trip_id": ("TL_" if live else "TT_") + raw["route_id"] + "_" + dep.dt.strftime("%Y%m%d_%H%M"),
        "route_id": raw["route_id"].values,
        "date": dep.dt.strftime("%Y-%m-%d").values,
        "departure_time": dep.dt.strftime("%H:%M").values,
        "departure_time_full": dep.dt.strftime("%Y-%m-%d %H:%M:%S").values,
        "hour": dep.dt.hour.values,
        "day_of_week": dep.dt.day_of_week.values,
    })
    out["is_weekend"] = (out["day_of_week"] >= 5).astype(int)
    out["time_slot"] = out["hour"].map(time_slot)
    out["is_peak"] = out["hour"].isin([7, 8, 9, 15, 16, 17, 18, 19]).astype(int)
    out["distance_km"] = (raw["length_m"].values / 1000).round(2)
    travel_min = raw["travel_time_s"].values / 60
    out["est_time_min"] = travel_min.round(1)
    out["actual_travel_time"] = travel_min.round(1)
    out["avg_speed_kmh"] = (out["distance_km"] / (travel_min / 60)).round(1)
    out["no_traffic_time_min"] = (raw["no_traffic_time_s"].values / 60).round(1)
    out["historic_traffic_time_min"] = (raw["historic_traffic_time_s"].values / 60).round(1)
    out["traffic_delay_min"] = (raw["traffic_delay_s"].fillna(0).values / 60).round(1)

    out = out.merge(routes, on="route_id", how="left")
    out["osrm_time_min"] = pd.NA
    out["is_simulated"] = 0
    out["data_source"] = "tomtom_live" if live else "tomtom_api"
    out["label_type"] = "map_api_live" if live else "map_api_forecast"
    out["travel_mode"] = raw["travel_mode"].values

    first = ["trip_id", "route_id", "route_name"]
    out = out[first + [c for c in out.columns if c not in first]]
    out = out.sort_values(["departure_time_full", "route_id"]).reset_index(drop=True)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(output_file, index=False, encoding="utf-8-sig")
    return out


# ---------------------------------------------------------------------------
# Chế độ trực tiếp (--live)
# ---------------------------------------------------------------------------
def _hold_lock(lock_file: Path):
    """Khóa để hai lần cron không chạy chồng nhau (chỉ Linux/macOS; Windows bỏ qua)."""
    try:
        import fcntl
    except ImportError:
        return None
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    fh = lock_file.open("w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return False
    return fh


def recent_live_routes(raw_file: Path, now: datetime, min_gap_min: float) -> set[str]:
    """Tuyến đã có dữ liệu trực tiếp hợp lệ trong min_gap_min phút gần nhất."""
    if not raw_file.exists() or min_gap_min <= 0:
        return set()
    raw = pd.read_csv(raw_file, dtype=str)
    ok = raw[raw["status"] == "ok"]
    if ok.empty:
        return set()
    times = pd.to_datetime(ok["depart_at"], utc=True, errors="coerce")
    recent = times >= pd.Timestamp(now).tz_convert("UTC") - pd.Timedelta(minutes=min_gap_min)
    return set(ok.loc[recent.values, "route_id"])


def run_live(args, routes: pd.DataFrame) -> int:
    lock = _hold_lock(LIVE_LOCK_FILE)
    if lock is False:
        print(f"[{datetime.now(VN_TZ):%Y-%m-%d %H:%M}] Lần chạy trước chưa xong, bỏ qua lần này.")
        return 0
    now = datetime.now(VN_TZ)
    skip = recent_live_routes(LIVE_RAW_FILE, now, args.min_gap)
    todo = [r for r in routes.itertuples(index=False) if r.route_id not in skip]
    if args.limit:
        todo = todo[:args.limit]
    print(f"[{now:%Y-%m-%d %H:%M}] Trực tiếp: {len(todo)} tuyến cần lấy"
          + (f", bỏ qua {sorted(skip)} (đã có trong {args.min_gap:g} phút)" if skip else ""))
    if args.dry_run or not todo:
        return 0
    if not args.key:
        print("[LỖI] Thiếu API key. Đặt biến môi trường TOMTOM_API_KEY hoặc truyền --key.")
        return 1

    LIVE_RAW_FILE.parent.mkdir(parents=True, exist_ok=True)
    new_file = not LIVE_RAW_FILE.exists()
    ok = err = 0
    exit_code = 0
    with LIVE_RAW_FILE.open("a", newline="", encoding="utf-8") as fh, requests.Session() as session:
        writer = csv.DictWriter(fh, fieldnames=RAW_COLUMNS)
        if new_file:
            writer.writeheader()
        for route in todo:
            try:
                row = fetch_route(session, args.base_url, args.key, route, None, args.travel_mode, max_retries=3)
            except QuotaOrKeyError as exc:
                print(f"[DỪNG] {exc}")
                exit_code = 1
                break
            row["fetched_at"] = datetime.now(VN_TZ).isoformat(timespec="seconds")
            writer.writerow(row)
            fh.flush()
            if row["status"] == "ok":
                ok += 1
                print(f"  {route.route_id}: {row['travel_time_s'] / 60:.1f} phút "
                      f"(trễ do giao thông {(row['traffic_delay_s'] or 0) / 60:.1f} phút)")
            else:
                err += 1
                print(f"  ! {route.route_id}: HTTP {row['http_code']} {str(row['error'])[:120]}")
            time.sleep(1.0 / args.qps)

    if ok:
        out = build_trips(LIVE_RAW_FILE, all_known_routes(args.routes_file), LIVE_OUTPUT_FILE, live=True)
        print(f"  -> {ok} ok, {err} lỗi. {LIVE_OUTPUT_FILE.name} có {len(out)} dòng.")
    return exit_code or (1 if err and not ok else 0)


# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Thu thời gian di chuyển dự báo từ TomTom Routing API")
    parser.add_argument("--key", default=os.environ.get("TOMTOM_API_KEY"),
                        help="TomTom API key (mặc định đọc biến môi trường TOMTOM_API_KEY)")
    parser.add_argument("--routes-file", type=Path, default=DEFAULT_ROUTES_FILE,
                        help="CSV có route_id, route_name, origin_lat/lon, dest_lat/lon")
    parser.add_argument("--routes", nargs="*", help="Chỉ lấy các tuyến này, vd. --routes R1 R2")
    parser.add_argument("--start", type=date.fromisoformat,
                        help="Ngày bắt đầu YYYY-MM-DD (mặc định: thứ Hai tới)")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--step", type=int, default=15, help="Bước thời gian, phút (mặc định 15)")
    parser.add_argument("--hours", default="0-23", help="Khung giờ cần quét, vd. '6-22' hoặc '0,6-23'")
    parser.add_argument("--travel-mode", default="car",
                        help="car (mặc định) | motorcycle (BETA ở TomTom) | truck | van ...")
    parser.add_argument("--qps", type=float, default=4.0, help="Số request mỗi giây (gói free: tối đa 5)")
    parser.add_argument("--limit", type=int, help="Chỉ gọi tối đa N request (để thử)")
    parser.add_argument("--dry-run", action="store_true", help="Chỉ in kế hoạch, không gọi API")
    parser.add_argument("--build-only", action="store_true",
                        help="Không gọi API, chỉ dựng lại data/tomtom_trips.csv (hoặc tomtom_live.csv với --live)")
    parser.add_argument("--live", action="store_true",
                        help="Lấy thời gian đi ngay lúc này (giao thông trực tiếp), dùng với cron")
    parser.add_argument("--min-gap", type=float, default=10.0,
                        help="--live: bỏ qua tuyến đã lấy trong N phút gần nhất (mặc định 10)")
    parser.add_argument("--base-url", default=TOMTOM_BASE_URL, help=argparse.SUPPRESS)  # dùng cho test
    args = parser.parse_args()

    routes = load_routes(args.routes_file, args.routes)

    if args.live:
        if args.build_only:
            out = build_trips(LIVE_RAW_FILE, all_known_routes(args.routes_file), LIVE_OUTPUT_FILE, live=True)
            print(f"Đã dựng {len(out)} dòng -> {LIVE_OUTPUT_FILE}")
            return
        sys.exit(run_live(args, routes))

    if args.build_only:
        out = build_trips(RAW_FILE, all_known_routes(args.routes_file), OUTPUT_FILE)
        print(f"Đã dựng {len(out)} dòng -> {OUTPUT_FILE}")
        return

    start = args.start or next_monday(datetime.now(VN_TZ).date())
    slots = build_schedule(start, args.days, args.step, parse_hours(args.hours))
    now = datetime.now(VN_TZ)
    if slots and slots[0] <= now:
        sys.exit(f"[LỖI] departAt phải ở tương lai: mốc đầu tiên {slots[0]:%Y-%m-%d %H:%M} đã qua. "
                 f"Hãy chọn --start từ ngày mai trở đi.")

    jobs = [(r, s) for s in slots for r in routes.itertuples(index=False)]
    done = load_done(RAW_FILE)
    todo = [(r, s) for r, s in jobs if (r.route_id, s.isoformat(timespec="seconds")) not in done]
    already = len(jobs) - len(todo)
    if args.limit:
        todo = todo[:args.limit]

    print(f"Tuyến: {', '.join(routes['route_id'])} | {start} -> {start + timedelta(days=args.days - 1)} "
          f"| bước {args.step} phút | travelMode={args.travel_mode}")
    print(f"Tổng {len(jobs)} mốc, đã có {already}, "
          f"sẽ gọi {len(todo)} request (~{len(todo) / args.qps / 60:.1f} phút).")
    if len(todo) > FREE_DAILY_QUOTA:
        print(f"[!] Vượt hạn mức miễn phí {FREE_DAILY_QUOTA} request/ngày. Khi hết quota script sẽ dừng; "
              f"chạy lại vào hôm sau, script tự tiếp tục từ chỗ dừng.")
    if args.dry_run:
        for r, s in todo[:3]:
            print(f"  ví dụ: {r.route_id} departAt={s.isoformat(timespec='seconds')}")
        return
    if not args.key:
        sys.exit("[LỖI] Thiếu API key. Đặt biến môi trường TOMTOM_API_KEY hoặc truyền --key.")

    RAW_FILE.parent.mkdir(parents=True, exist_ok=True)
    new_file = not RAW_FILE.exists()
    ok = err = 0
    interval = 1.0 / args.qps
    with RAW_FILE.open("a", newline="", encoding="utf-8") as fh, requests.Session() as session:
        writer = csv.DictWriter(fh, fieldnames=RAW_COLUMNS)
        if new_file:
            writer.writeheader()
        try:
            for i, (route, slot) in enumerate(todo, 1):
                t0 = time.monotonic()
                row = fetch_route(session, args.base_url, args.key, route, slot, args.travel_mode)
                row["fetched_at"] = datetime.now(VN_TZ).isoformat(timespec="seconds")
                writer.writerow(row)
                fh.flush()
                if row["status"] == "ok":
                    ok += 1
                else:
                    err += 1
                    print(f"   ! {route.route_id} {row['depart_at']}: HTTP {row['http_code']} {row['error'][:120]}")
                if i % 100 == 0 or i == len(todo):
                    print(f"  {i}/{len(todo)}  (ok {ok}, lỗi {err})")
                time.sleep(max(0.0, interval - (time.monotonic() - t0)))
        except QuotaOrKeyError as exc:
            print(f"\n[DỪNG] {exc}")
        except KeyboardInterrupt:
            print("\n[DỪNG] Người dùng ngắt. Chạy lại lệnh cũ để tiếp tục.")

    out = build_trips(RAW_FILE, all_known_routes(args.routes_file), OUTPUT_FILE)
    print(f"\nXong: {ok} ok, {err} lỗi trong lần chạy này. "
          f"File {OUTPUT_FILE.relative_to(REPO_ROOT)} hiện có {len(out)} dòng.")


if __name__ == "__main__":
    main()
