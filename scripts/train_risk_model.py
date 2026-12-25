import argparse, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))


def main():
    ap = argparse.ArgumentParser(description="Huấn luyện model cảnh báo trễ (hồi quy phân vị) và lưu vào backend/data/risk_model.joblib.")
    ap.add_argument("--every", type=int, default=60)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--q", type=float, default=0.85)
    ap.add_argument("--out", default=str(ROOT / "backend" / "data" / "risk_model.joblib"))
    args = ap.parse_args()
    import eval_risk_features
    import joblib
    sys.path[:0] = [str(ROOT / "backend")]
    from logistics.features.tracking import risk_model
    df = eval_risk_features.build_dataset(args.every, args.offline, roads=None)
    bundle = risk_model.train(df, args.q)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, args.out)
    print(f"Đã lưu {args.out} ({bundle['rows']} mẫu, phân vị {args.q}, đặc trưng: {', '.join(bundle['features'])})")


if __name__ == "__main__":
    main()
