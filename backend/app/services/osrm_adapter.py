
# Gốc repo (chứa osm/) đã được thêm vào sys.path trong app/__init__.py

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
