from __future__ import annotations

from datetime import datetime

import pandas as pd

FEATURES = ["distance_km", "ref_speed_kmh", "time_of_day_h", "day_of_week", "is_weekend", "is_peak"]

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
