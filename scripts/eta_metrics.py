import os
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
warnings.filterwarnings("ignore")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.ensemble import RandomForestRegressor  # noqa: E402

import eta_model.training.train_route_eta_model as T  # noqa: E402
from eta_model.inference.eta_features import FEATURES, build_feature_frame  # noqa: E402


def metrics(pred, actual):
    e = np.abs(np.asarray(pred, float) - np.asarray(actual, float))
    return {"n": len(e), "MAE": e.mean(), "RMSE": float(np.sqrt((e ** 2).mean())), "MAPE": 100 * (e / actual).mean(),
            "Trung vị": np.median(e), "P90": np.quantile(e, .9)}


def main():
    df = pd.concat([T.load_trips(p) for p in T.DEFAULT_DATA if p.exists()], ignore_index=True)
    key = ["trip_id"] if (df["trip_id"] != "").all() else ["route_id", "departure", "source"]
    df = T.attach_reference(df.drop_duplicates(subset=key, keep="last").reset_index(drop=True), use_network=False, use_osrm_distance=True)
    df = df[df["ref_time_min"] > 0].reset_index(drop=True)
    train, test = T.split_by_time(df)
    test = test[~test["source"].isin(T.TRAIN_ONLY_SOURCES)]
    assert len(train) and len(test)

    def x(d):
        return build_feature_frame(d["departure"], d["distance_km"], d["ref_time_min"])[FEATURES]

    def y(d):
        return (d["actual_travel_time"] / d["ref_time_min"]).to_numpy()

    def forest(tr, te):
        m = RandomForestRegressor(n_estimators=300, min_samples_leaf=3, random_state=42, n_jobs=-1).fit(x(tr), y(tr))
        return np.clip(m.predict(x(te)), .5, 8) * te["ref_time_min"]

    rows = {"Bản đồ, không nhân hệ số": metrics(test["ref_time_min"], test["actual_travel_time"]),
            "Trung bình lịch sử theo tuyến": metrics(
                test["route_id"].map(train.groupby("route_id")["actual_travel_time"].mean()), test["actual_travel_time"]),
            "Random Forest": metrics(forest(train, test), test["actual_travel_time"])}
    real = df[~df["source"].isin(T.TRAIN_ONLY_SOURCES)]
    for r in sorted(real["route_id"].unique()):
        te = real[real["route_id"] == r]
        rows[f"Random Forest, tuyến {r} chưa từng thấy"] = metrics(forest(df[df["route_id"] != r], te), te["actual_travel_time"])
    names = list(rows["Random Forest"])
    print("| Cách | " + " | ".join(names) + " |\n|---|" + "---:|" * len(names))
    for k, m in rows.items():
        print(f"| {k} | " + " | ".join(str(v) if n == "n" else f"{v:.2f}" for n, v in m.items()) + " |")


if __name__ == "__main__":
    main()
