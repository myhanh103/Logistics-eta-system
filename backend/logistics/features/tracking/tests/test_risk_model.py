from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from logistics.features.tracking import risk_model

NOW = datetime(2026, 11, 10, 8, 0, tzinfo=timezone(timedelta(hours=7)))


class FixedModel:
    def __init__(self, minutes):
        self.minutes = minutes

    def predict(self, X):
        return np.full(len(X), self.minutes)


def level(legacy="at_risk", deadline_in_min=20.0, **kw):
    args = dict(eta_min=10.0, dist_km=3.0, speed_kmh=20.0, hour=8.0, n_rem=2, slow_warning=False, now=NOW,
                deadline=None if deadline_in_min is None else NOW + timedelta(minutes=deadline_in_min))
    args.update(kw)
    return risk_model.adjusted_level(legacy, **args)


@pytest.fixture()
def enabled(monkeypatch):
    monkeypatch.setenv("EXT_RISK_MODEL", "1")


def stub(monkeypatch, minutes):
    monkeypatch.setattr(risk_model, "load", lambda: {"model": FixedModel(minutes), "features": risk_model.FEATURES})


def test_disabled_keeps_legacy_level(monkeypatch):
    monkeypatch.delenv("EXT_RISK_MODEL", raising=False)
    stub(monkeypatch, 999)
    assert level("on_time") == "on_time"


def test_enabled_without_model_file_keeps_legacy(enabled, monkeypatch, tmp_path):
    monkeypatch.setenv("EXT_RISK_MODEL_PATH", str(tmp_path / "none.joblib"))
    assert level("at_risk") == "at_risk" and level("on_time") == "on_time"


def test_corrupt_model_file_keeps_legacy(enabled, monkeypatch, tmp_path):
    bad = tmp_path / "bad.joblib"
    bad.write_bytes(b"not a model")
    monkeypatch.setenv("EXT_RISK_MODEL_PATH", str(bad))
    assert level("on_time") == "on_time"


def test_late_and_no_deadline_are_never_changed(enabled, monkeypatch):
    stub(monkeypatch, 0)
    assert level("late") == "late"
    assert level("at_risk", deadline_in_min=None) == "at_risk"


def test_quantile_arrival_decides_at_risk(enabled, monkeypatch):
    stub(monkeypatch, 25)
    assert level("on_time") == "at_risk"
    stub(monkeypatch, 15)
    assert level("at_risk") == "on_time"


def test_at_risk_uses_shared_buffer(enabled, monkeypatch):
    stub(monkeypatch, 17)
    assert level("on_time") == "at_risk"
    stub(monkeypatch, 14)
    assert level("at_risk") == "on_time"


def test_model_error_falls_back(enabled, monkeypatch):
    class Boom:
        def predict(self, X):
            raise RuntimeError("x")
    monkeypatch.setattr(risk_model, "load", lambda: {"model": Boom(), "features": risk_model.FEATURES})
    assert level("at_risk") == "at_risk"


def test_train_save_load_roundtrip(enabled, monkeypatch, tmp_path):
    import joblib
    rng = np.random.default_rng(0)
    n = 300
    df = pd.DataFrame({"eta": rng.uniform(1, 30, n), "dist": rng.uniform(0.2, 8, n), "speed": rng.uniform(0, 40, n),
                       "hour": rng.uniform(6, 20, n), "n_rem": rng.integers(1, 5, n), "warn_slow": rng.integers(0, 2, n),
                       "stationary_min": rng.uniform(0, 10, n), "speed_5m_kmh": rng.uniform(0, 40, n),
                       "off_route_m": np.where(rng.uniform(size=n) < 0.3, np.nan, rng.uniform(0, 300, n))})
    df["actual"] = df["eta"] * rng.uniform(0.9, 1.4, n)
    path = tmp_path / "m.joblib"
    joblib.dump(risk_model.train(df, 0.85), path)
    monkeypatch.setenv("EXT_RISK_MODEL_PATH", str(path))
    risk_model._cache.clear()
    bundle = risk_model.load()
    assert bundle["quantile"] == 0.85 and bundle["rows"] == n
    assert level("on_time", eta_min=10, deadline_in_min=200) == "on_time"
    assert level("on_time", eta_min=20, deadline_in_min=2) == "at_risk"


def test_tracking_uses_quantile_level_only_when_enabled(monkeypatch):
    from types import SimpleNamespace
    from logistics.features.tracking import service as tracking
    resp = SimpleNamespace(delay_risk="on_time", updated_eta_min=10.0, remaining_distance_km=3.0, traffic_delay_warning=False)
    route = {"stops": [{"status": "PENDING", "order_code": "A"}, {"status": "PENDING", "order_code": "B"},
                       {"status": "COMPLETED", "order_code": "C"}]}
    order = {"deadline": (NOW + timedelta(minutes=20)).isoformat()}
    route["route_id"] = 1
    db = SimpleNamespace(all=lambda *a, **k: [])

    def call(o, done):
        return tracking._risk_level(db, route, resp, 10.77, 106.70, 20.0, NOW.isoformat(), o, done)

    monkeypatch.delenv("EXT_RISK_MODEL", raising=False)
    assert call(order, {"A"}) == "on_time"
    monkeypatch.setenv("EXT_RISK_MODEL", "1")
    stub(monkeypatch, 30)
    assert call(order, {"A"}) == "at_risk"
    assert call({"deadline": None}, set()) == "on_time"


def test_gps_history_features():
    t0 = NOW
    hist = [(t0 + timedelta(seconds=s), 10.7700 + s * 1e-5, 106.7000) for s in range(0, 600, 60)]
    hist += [(t0 + timedelta(seconds=600 + s), 10.7760, 106.7000) for s in range(0, 181, 60)]
    now, lat, lon = hist[-1][0], 10.7760, 106.7000
    f = risk_model.gps_history_features(hist, lat, lon, now, planned=[(10.7700, 106.7010), (10.7800, 106.7010)])
    assert f["stationary_min"] == pytest.approx(3.0)
    assert 0 < f["speed_5m_kmh"] < 5
    assert f["off_route_m"] == pytest.approx(109.4, abs=1.5)
    f2 = risk_model.gps_history_features([], lat, lon, now, planned=None)
    assert f2["stationary_min"] == 0 and np.isnan(f2["speed_5m_kmh"]) and np.isnan(f2["off_route_m"])


def test_history_features_reach_model_and_old_models_still_work(enabled, monkeypatch):
    seen = {}

    class Recorder:
        def predict(self, X):
            seen["cols"] = list(X.columns)
            seen["row"] = X.iloc[0].to_dict()
            return np.array([5.0])
    monkeypatch.setattr(risk_model, "load", lambda: {"model": Recorder(), "features": risk_model.FEATURES})
    level("on_time", history_features={"stationary_min": 4.0, "speed_5m_kmh": 1.0, "off_route_m": 12.0})
    assert seen["cols"] == risk_model.FEATURES and seen["row"]["stationary_min"] == 4.0
    monkeypatch.setattr(risk_model, "load", lambda: {"model": Recorder(), "features": risk_model.BASE_FEATURES})
    level("on_time", history_features={"stationary_min": 4.0})
    assert seen["cols"] == risk_model.BASE_FEATURES
