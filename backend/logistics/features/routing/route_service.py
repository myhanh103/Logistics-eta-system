import logging

import requests

from logistics.features.routing.osrm_cache import osrm_get

from logistics.features.routing.osrm_config import before_request, osrm_service_url, osrm_timeout_s

logger = logging.getLogger(__name__)


def get_route_from_osrm(lon1, lat1, lon2, lat2):
    if not (-180 <= lon1 <= 180 and -180 <= lon2 <= 180):
        raise ValueError("Kinh độ không hợp lệ")

    if not (-90 <= lat1 <= 90 and -90 <= lat2 <= 90):
        raise ValueError("Vĩ độ không hợp lệ")

    url = f"{osrm_service_url('route')}/{lon1},{lat1};{lon2},{lat2}"

    params = {
        "overview": "full",
        "alternatives": "true",
        "geometries": "geojson"
    }

    try:
        response = requests.get(
            url,
            params=params,
            timeout=osrm_timeout_s(),
            headers=before_request(url),
        )
        response.raise_for_status()

        data = response.json()

    except requests.RequestException as error:
        raise RuntimeError(
            f"Không thể kết nối OSRM: {error}"
        ) from error

    if data.get("code") != "Ok":
        raise RuntimeError(
            f"OSRM không tìm được tuyến: {data.get('code')}"
        )

    routes = []

    for index, route in enumerate(data.get("routes", [])):
        routes.append({
            "route_id": f"R{index + 1:02d}",
            "distance_km": round(route["distance"] / 1000, 2),
            "osrm_duration_min": round(route["duration"] / 60, 2),
            "geometry": route["geometry"]
        })

    return routes


def get_route_with_error_handling(coordinates_list):
    if not coordinates_list or len(coordinates_list) < 2:
        return {"success": False, "error": "Cần ít nhất 2 điểm tọa độ (điểm đi và điểm đến)."}

    coords_str = ";".join([f"{lon},{lat}" for lon, lat in coordinates_list])
    url = f"{osrm_service_url('route')}/{coords_str}"
    
    params = {
        "overview": "full",
        "alternatives": "true",
        "geometries": "geojson"
    }

    try:
        status_code, data = osrm_get(url, params=params)

        if status_code != 200:
            return {
                "success": False, 
                "error": f"Lỗi HTTP từ OSRM Server: Mã trạng thái {status_code}"
            }
        
        if data.get("code") != "Ok":
            return {
                "success": False, 
                "error": f"OSRM không thể tính toán lộ trình. Mã lỗi: {data.get('code')}"
            }
            
        routes = data.get("routes", [])
        if not routes:
            return {"success": False, "error": "Không tìm thấy tuyến đường hợp lệ giữa các điểm đã cho."}

        return {
            "success": True,
            "total_routes": len(routes),
            "routes": routes,
            "geometry": routes[0].get("geometry", {})
        }

    except requests.exceptions.Timeout:
        return {"success": False, "error": "Yêu cầu tới OSRM Server bị quá thời gian (Timeout)."}
    except requests.exceptions.ConnectionError:
        return {"success": False, "error": "Không thể kết nối đến OSRM Server. Kiểm tra lại mạng."}
    except (requests.RequestException, ValueError) as e:
        logger.warning("OSRM lỗi: %s", e)
        return {"success": False, "error": f"Lỗi khi gọi OSRM: {e.__class__.__name__}"}


if __name__ == "__main__":

    try:
        result = get_route_from_osrm(
            106.697935, 10.773233,
            106.721950, 10.794820
        )

        print("Số tuyến tìm được:", len(result))

        for route in result:
            print("------------------------")
            print("Mã tuyến:", route["route_id"])
            print("Khoảng cách:", route["distance_km"], "km")
            print("Thời gian OSRM:", route["osrm_duration_min"], "phút")
            print(
                "Số điểm tọa độ:",
                len(route["geometry"]["coordinates"])
            )

    except (ValueError, RuntimeError) as error:
        print("LỖI:", error)
