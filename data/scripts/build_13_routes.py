import sys
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parents[1]
COLUMNS = ["trip_id", "route_id", "route_name", "departure_time_full", "distance_km", "reported_distance_km", "actual_travel_time",
           "origin_lat", "origin_lon", "dest_lat", "dest_lon", "osrm_time_min", "data_source", "label_type"]


def build(raw: pd.DataFrame, known_ids) -> pd.DataFrame:
    df = raw[~raw["trip_id"].isin(known_ids) & (raw["route_id"] != "R12")].copy()
    df["reported_distance_km"], df["distance_km"] = df["distance_km"], df["osrm_distance_km"]
    bad = df["trip_id"].duplicated() | ~(df[["distance_km", "osrm_time_min", "actual_travel_time"]] > 0).all(axis=1)
    if bad.any():
        raise SystemExit(f"[LỖI] {int(bad.sum())} dòng trùng trip_id hoặc thiếu số liệu")
    return df[COLUMNS]


if __name__ == "__main__":
    known = pd.concat(pd.read_csv(DATA / f, encoding="utf-8-sig", usecols=["trip_id"])
                      for f in ("trips_history.csv", "tomtom_trips.csv", "tomtom_live.csv"))["trip_id"]
    out = build(pd.read_csv(sys.argv[1], encoding="utf-8-sig", low_memory=False), known)
    out.to_csv(DATA / "trips_13_routes.csv", index=False, encoding="utf-8-sig")
    print(f"[OK] {len(out)} chuyến, {out['route_id'].nunique()} tuyến")
