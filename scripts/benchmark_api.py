"""
Đo thời gian phản hồi của backend (mục 9 của đề tài: "thời gian phản hồi API").

Chạy backend trước (cd backend && uvicorn app.main:app), rồi từ thư mục gốc repo:

    python scripts/benchmark_api.py                 # 50 lần mỗi API
    python scripts/benchmark_api.py -n 100 --base-url http://127.0.0.1:8000

Kết quả in ra bảng (ms) và lưu vào docs/benchmark/benchmark_<thời gian>.json + .csv.

Lưu ý khi báo cáo:
  - /routes/compare gọi OSRM, nên thời gian phụ thuộc máy chủ OSRM đang dùng
    (máy chủ công cộng hay OSRM riêng). Ghi rõ OSRM nào trong báo cáo.
  - 3 request đầu mỗi API để "làm nóng" (nạp model, mở kết nối) và không tính.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import time
from datetime import datetime
from pathlib import Path

import requests

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "docs" / "benchmark"
WARMUP = 3

# Các cặp điểm thử (đi qua lần lượt để không đo mãi một request)
OD_PAIRS = [
    ((10.773233, 106.697935), (10.79482, 106.72195)),   # Chợ Bến Thành -> Landmark 81
    ((10.7691, 106.7064), (10.7975, 106.7215)),         # tuyến R1
    ((10.7769, 106.7009), (10.8021, 106.6438)),         # Q1 -> Tân Bình
]
DEPARTURES = ["2026-12-01T08:00:00", "2026-12-01T12:00:00", "2026-12-01T17:30:00"]


def build_cases(base: str) -> dict:
    api = f"{base}/api/v1"

    def compare(i):
        (olat, olng), (dlat, dlng) = OD_PAIRS[i % len(OD_PAIRS)]
        return ("POST", f"{api}/routes/compare", {
            "origin": {"lat": olat, "lng": olng},
            "destination": {"lat": dlat, "lng": dlng},
            "departure_time": DEPARTURES[i % len(DEPARTURES)],
        })

    return {
        "GET /health": lambda i: ("GET", f"{base}/health", None),
        "GET /traffic/summary": lambda i: ("GET", f"{api}/traffic/summary", None),
        "POST /routes/compare (OSRM + ML)": compare,
        "GET /model/metrics": lambda i: ("GET", f"{api}/model/metrics", None),
    }


def percentile(values, pct):
    ordered = sorted(values)
    k = (len(ordered) - 1) * pct / 100
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


def run_case(session, make_request, n):
    times, errors = [], 0
    for i in range(n + WARMUP):
        method, url, body = make_request(i)
        t0 = time.perf_counter()
        try:
            resp = session.request(method, url, json=body, timeout=60)
            ok = resp.status_code == 200
        except requests.RequestException:
            ok = False
        elapsed_ms = (time.perf_counter() - t0) * 1000
        if i < WARMUP:
            continue
        if ok:
            times.append(elapsed_ms)
        else:
            errors += 1
    if not times:
        return {"n": n, "ok": 0, "errors": errors}
    return {
        "n": n,
        "ok": len(times),
        "errors": errors,
        "mean_ms": round(statistics.mean(times), 1),
        "p50_ms": round(percentile(times, 50), 1),
        "p95_ms": round(percentile(times, 95), 1),
        "max_ms": round(max(times), 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Đo thời gian phản hồi API backend")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("-n", type=int, default=50, help="Số lần đo mỗi API (không tính làm nóng)")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    try:
        health = requests.get(f"{base}/health", timeout=5).json()
    except requests.RequestException as exc:
        raise SystemExit(f"[LỖI] Không kết nối được backend {base}: {exc}\n"
                         f"Hãy chạy: cd backend && uvicorn app.main:app")

    results = {}
    with requests.Session() as session:
        for name, make_request in build_cases(base).items():
            print(f"Đang đo {name} ({args.n} lần)...")
            results[name] = run_case(session, make_request, args.n)

    print(f"\n{'API':<36} {'OK':>5} {'Lỗi':>5} {'TB':>8} {'p50':>8} {'p95':>8} {'Max':>8}  (ms)")
    print("-" * 86)
    for name, r in results.items():
        if r["ok"]:
            print(f"{name:<36} {r['ok']:>5} {r['errors']:>5} {r['mean_ms']:>8} {r['p50_ms']:>8} "
                  f"{r['p95_ms']:>8} {r['max_ms']:>8}")
        else:
            print(f"{name:<36} {0:>5} {r['errors']:>5}   (không có request thành công)")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report = {
        "measured_at": datetime.now().isoformat(timespec="seconds"),
        "base_url": base,
        "health": health,
        "requests_per_api": args.n,
        "warmup_excluded": WARMUP,
        "results": results,
    }
    json_path = OUT_DIR / f"benchmark_{stamp}.json"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    with (OUT_DIR / f"benchmark_{stamp}.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(["api", "n", "ok", "errors", "mean_ms", "p50_ms", "p95_ms", "max_ms"])
        for name, r in results.items():
            writer.writerow([name, r["n"], r["ok"], r["errors"], r.get("mean_ms"), r.get("p50_ms"),
                             r.get("p95_ms"), r.get("max_ms")])
    print(f"\nĐã lưu: {json_path.relative_to(REPO_ROOT)} (+ .csv)")
    print("Ghi kèm trong báo cáo: máy chủ OSRM đang dùng (OSRM_BASE_URL) và cấu hình máy chạy thử.")


if __name__ == "__main__":
    main()
