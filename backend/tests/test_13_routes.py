import importlib.util
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(path):
    spec = importlib.util.spec_from_file_location(Path(path).stem + "_t13", ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_keeps_old_trips_drops_r12_and_uses_osrm_distance():
    b = _load("data/scripts/build_13_routes.py")
    raw = pd.DataFrame({c: ["x"] * 3 for c in b.COLUMNS if c != "reported_distance_km"})
    raw = raw.assign(trip_id=["cu", "moi", "r12"], route_id=["R1", "R4", "R12"], distance_km=5.0, osrm_distance_km=4.0,
                     osrm_time_min=6.0, actual_travel_time=10.0)
    out = b.build(raw, ["cu"])
    assert list(out["trip_id"]) == ["moi"]
    assert (out["distance_km"].item(), out["reported_distance_km"].item()) == (4.0, 5.0)
    with pytest.raises(SystemExit):
        b.build(raw.assign(osrm_distance_km=0.0), ["cu"])


def test_training_data_all_use_osrm_distance():
    t = _load("eta_model/training/train_route_eta_model.py")
    df = pd.concat([t.load_trips(p) for p in t.DEFAULT_DATA if p.exists()], ignore_index=True)
    assert not pd.read_csv(ROOT / "data/trips_13_routes.csv", encoding="utf-8-sig")["trip_id"].isin(
        pd.read_csv(ROOT / "data/trips_history.csv", encoding="utf-8-sig")["trip_id"]).any()
    df = df.drop_duplicates("trip_id", keep="last")
    assert set(df["route_id"]) == {f"R{i}" for i in range(1, 14)} - {"R12"}
    df = t.attach_reference(df, use_network=False, use_osrm_distance=True)
    assert set(df["ref_source"]) == {"osrm"}
    assert (df.groupby("route_id")["distance_km"].nunique() == 1).all()


def test_deployed_model_was_trained_on_osrm_distance():
    from eta_model.inference.route_eta_model import MODEL_PATH, load_model
    assert set(load_model(MODEL_PATH)["distance_source"]) == {"osrm"}
