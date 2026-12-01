
from pathlib import Path
import sys

# Tìm thư mục gốc Logistics-eta-system
PROJECT_ROOT = Path(__file__).resolve().parents[3]

# Cho phép Backend sử dụng module osm/
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Sinh nhiều tuyến ứng viên: OSRM alternatives + tuyến qua điểm trung gian
# (xem osm/routing/candidate_routes.py)
from osm.routing.candidate_routes import get_candidate_routes as build_candidate_routes


def get_candidate_routes(origin, destination):
    """
    origin, destination có dạng:
    {"lat": 10.77, "lng": 106.69}

    Trả tối đa 3 tuyến, mỗi tuyến: route_id, distance_km, osrm_duration_min,
    geometry, candidate_type ("osrm" | "via_point").
    """

    return build_candidate_routes(origin, destination)
