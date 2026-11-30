"""
Đặc trưng dùng chung cho model ETA theo hệ số kẹt xe (route_eta_model).

Dùng CHUNG một hàm cho lúc huấn luyện và lúc dự báo trên backend, để hai bên
không bao giờ tính đặc trưng khác nhau.

Ý tưởng của model:
    ETA dự báo = thời gian tham chiếu (thời gian OSRM của tuyến) x hệ số kẹt xe
    Hệ số kẹt xe = f(giờ, thứ, cuối tuần, cao điểm, quãng đường,
                   tốc độ tham chiếu = quãng đường / thời gian OSRM)   <- Random Forest học

Model không dùng route_id, nên áp dụng được cho BẤT KỲ tuyến nào OSRM trả về
(kể cả tuyến chưa có trong dữ liệu huấn luyện). Hai tuyến khác nhau sẽ có ETA
khác nhau vì thời gian OSRM và quãng đường của chúng khác nhau.
"""

from __future__ import annotations

from datetime import datetime

import pandas as pd

FEATURES = ["distance_km", "ref_speed_kmh", "time_of_day_h", "day_of_week", "is_weekend", "is_peak"]

# Cùng cách chia cao điểm với data/trips_history.csv (time_slot cao_diem_sang / cao_diem_chieu)
PEAK_HOURS = {7, 8, 9, 15, 16, 17, 18, 19}


def time_features(departure: datetime) -> dict:
    day_of_week = departure.weekday()
    return {
        "time_of_day_h": departure.hour + departure.minute / 60.0,
        "day_of_week": day_of_week,
        "is_weekend": int(day_of_week >= 5),
        "is_peak": int(departure.hour in PEAK_HOURS),
    }


def build_feature_frame(departure_times, distances_km, ref_times_min) -> pd.DataFrame:
    """departure_times: datetime; distances_km: km; ref_times_min: thời gian tham chiếu (OSRM), phút.

    ref_speed_kmh (tốc độ theo OSRM) cho model biết "kiểu đường" của tuyến: đường lớn
    chạy nhanh hay đường nội đô nhiều giao lộ, mà không cần biết route_id.
    """
    departures = pd.to_datetime(pd.Series(list(departure_times)))
    rows = [
        {
            "distance_km": float(dist),
            "ref_speed_kmh": float(dist) / float(ref) * 60.0,
            **time_features(dep.to_pydatetime()),
        }
        for dep, dist, ref in zip(departures, distances_km, ref_times_min)
    ]
    return pd.DataFrame(rows, columns=FEATURES)
