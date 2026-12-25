import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[5] / "scripts" / "benchmark_scenarios.py"
spec = importlib.util.spec_from_file_location("benchmark_scenarios", SCRIPT)
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


@pytest.mark.parametrize("scenario", bench.SCENARIOS, ids=lambda s: s[0])
def test_scenario_is_feasible(scenario):
    old, new = scenario[-1](3)
    assert new["khả thi"] == 1.0 and new["giao"] >= old["giao"]
