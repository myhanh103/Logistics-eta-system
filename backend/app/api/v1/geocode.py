"""
Tìm địa chỉ cho website (thay cho 2 địa điểm cố định).

    GET /api/v1/geocode/search?q=Chợ Bến Thành      -> danh sách địa điểm trong TP.HCM
    GET /api/v1/geocode/reverse?lat=10.77&lng=106.70 -> tên địa điểm tại tọa độ (khi bấm bản đồ)

Dùng Nominatim của OpenStreetMap. Backend đứng giữa để tuân thủ chính sách sử dụng
của Nominatim (https://operations.osmfoundation.org/policies/nominatim/):
  - gửi User-Agent riêng của ứng dụng (+ email nếu đặt NOMINATIM_EMAIL);
  - tối đa 1 request/giây (khóa toàn cục);
  - lưu cache kết quả, frontend chỉ gọi khi người dùng bấm "Tìm" (không tự gợi ý
    theo từng phím gõ - Nominatim cấm kiểu autocomplete).
Có thể trỏ sang Nominatim tự host bằng NOMINATIM_URL.
"""

import os
import threading
import time
from collections import OrderedDict

import requests
from fastapi import APIRouter, HTTPException, Query

router = APIRouter()

USER_AGENT = "LogisticsETA-StudentProject/1.0 (github.com/myhanh103/Logistics-eta-system)"
# Khung TP.HCM: lon_trái, lat_trên, lon_phải, lat_dưới
HCMC_VIEWBOX = "106.35,11.17,107.05,10.35"
MIN_INTERVAL_S = 1.0
CACHE_SIZE = 500

_lock = threading.Lock()
_last_call = 0.0
_cache: "OrderedDict[tuple, list | dict]" = OrderedDict()


def _nominatim_url() -> str:
    return os.getenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org").rstrip("/")


def _call_nominatim(path: str, params: dict):
    cache_key = (path, tuple(sorted(params.items())))
    with _lock:
        if cache_key in _cache:
            _cache.move_to_end(cache_key)
            return _cache[cache_key]

        global _last_call
        wait = MIN_INTERVAL_S - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()

        query = {**params, "format": "jsonv2", "accept-language": "vi"}
        if os.getenv("NOMINATIM_EMAIL"):
            query["email"] = os.getenv("NOMINATIM_EMAIL")
        try:
            response = requests.get(
                f"{_nominatim_url()}/{path}",
                params=query,
                headers={"User-Agent": USER_AGENT},
                timeout=10,
            )
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as error:
            raise HTTPException(status_code=502, detail=f"Không gọi được dịch vụ tìm địa chỉ: {error}")

        _cache[cache_key] = data
        if len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
        return data


def _short_name(item: dict) -> str:
    """Tên ngắn gọn: tên địa điểm + phường/quận nếu có."""
    address = item.get("address") or {}
    name = item.get("name") or address.get("road") or ""
    area = address.get("suburb") or address.get("city_district") or address.get("quarter") or ""
    parts = [p for p in (name, area) if p]
    return ", ".join(parts) if parts else item.get("display_name", "")


@router.get("/geocode/search", tags=["Geocode"], summary="Tìm địa điểm trong TP.HCM theo tên/địa chỉ")
def search_places(
    q: str = Query(..., min_length=3, max_length=200, description="Tên hoặc địa chỉ"),
    limit: int = Query(5, ge=1, le=10),
):
    data = _call_nominatim("search", {
        "q": q.strip(),
        "limit": limit,
        "countrycodes": "vn",
        "viewbox": HCMC_VIEWBOX,
        "bounded": 1,
        "addressdetails": 1,
    })
    return {
        "query": q,
        "results": [
            {
                "name": _short_name(item),
                "display_name": item.get("display_name", ""),
                "lat": float(item["lat"]),
                "lng": float(item["lon"]),
            }
            for item in data
        ],
        "attribution": "© OpenStreetMap contributors (Nominatim)",
    }


@router.get("/geocode/reverse", tags=["Geocode"], summary="Tên địa điểm tại một tọa độ")
def reverse_place(
    lat: float = Query(..., ge=-90, le=90),
    lng: float = Query(..., ge=-180, le=180),
):
    data = _call_nominatim("reverse", {
        "lat": round(lat, 5),
        "lon": round(lng, 5),
        "zoom": 18,
        "addressdetails": 1,
    })
    if not isinstance(data, dict) or "error" in data:
        return {"name": f"{lat:.5f}, {lng:.5f}", "display_name": "", "lat": lat, "lng": lng}
    return {
        "name": _short_name(data),
        "display_name": data.get("display_name", ""),
        "lat": lat,
        "lng": lng,
    }
