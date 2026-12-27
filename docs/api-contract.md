# API Contract — Logistics ETA System

## 1. Thông tin chung

- **Framework:** FastAPI (Python 3.14)
- **Base URL:** `http://127.0.0.1:8000`
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **Định dạng dữ liệu:** JSON (`application/json`)

---

## 2. Kiểm tra Backend

### `GET /health`
- **Mục đích:** Kiểm tra trạng thái hoạt động của Backend (Health Check).
- **Response 200 OK:**
```json
{
  "status": "ok",
  "message": "Smart Logs Backend đang hoạt động bình thường"
}
```

### `GET /api/v1/health/ready`
- **Mục đích:** Kiểm tra mức sẵn sàng chi tiết (model ML, OSRM với timeout ngắn 1.5s, số chuyến đang hoạt động, kích thước cache OSRM).
- **Response:** `200 OK` (`status: "ready"`) khi cả `model_loaded` và `osrm_reachable` là `true`; ngược lại trả `503 Service Unavailable` (`status: "degraded"`).

## 3. Các API Định tuyến & Dự báo ETA (Routes & ETA)

*POST /api/v1/routes/predict*, *POST /api/v1/routes/update-eta* (Legacy - Tuần 2) và *POST
/api/v1/routes/compare-ml* (Tuần 3) đã **gỡ bỏ** (audit hệ thống 12/2026, nhóm đã thống nhất):
dùng dữ liệu minh họa/model cũ, bị trùng chức năng với *POST /api/v1/routes/compare* (mục 3.1)
và *POST /api/v1/gps/ingest* + *GET /api/v1/trips/{trip_id}/status* (ETA realtime thật), không
còn nơi nào gọi trước khi gỡ.

- 3.1. *POST /api/v1/routes/compare* (Tuyến thật từ OSRM - frontend React đang dùng)
- **Mục đích:** Lấy các tuyến thực tế từ OSRM, dự báo ETA từng tuyến bằng model ML (`ml/models/route_eta_model.joblib`: ETA = thời gian OSRM × hệ số kẹt xe theo giờ khởi hành), rồi chọn tuyến có ETA thấp nhất bằng thuật toán của Người 4 (`backend/src/route_selector.py`). Nếu model lỗi hoặc thiếu file, API tự dùng thời gian OSRM.
- `departure_time` có múi giờ (vd. `...Z` từ `toISOString()`) được đổi về giờ Việt Nam trước khi dự báo.

**Request Body mẫu:**
```json
{
  "origin": {
    "lat": 10.773233,
    "lng": 106.697935
  },
  "destination": {
    "lat": 10.79482,
    "lng": 106.72195
  },
  "departure_time": "2026-10-30T08:00:00"
}
```

**Các trường chính trong Response:**
- `recommended_route_id`: ID tuyến được đề xuất
- `candidate_routes`: Danh sách tuyến OSRM, mỗi tuyến có `route_id`, `distance_km`, `osrm_duration_min`, `geometry`, `predicted_duration_min`, `prediction_source`
- `ranking`: Thứ hạng các tuyến (`rank`, `route_id`, `distance_km`, `predicted_eta_minutes`)
- `selection_reason`: Lý do chọn tuyến
- `prediction_source`: Nguồn ETA: `ml_random_forest` (dự báo ML) hoặc `osrm_fallback_not_ml` (model chưa sẵn sàng)
- `model`: `{version, trained_at}` của model ML đã dùng, `null` khi dùng OSRM

`geometry` sử dụng GeoJSON LineString với tọa độ theo thứ tự [longitude, latitude].

- 3.2. *POST /api/v1/routes/multistop* (Tối ưu giao hàng đa điểm - Tuần 3)
- **Mục đích:** Nhận 1 kho (depot) và nhiều điểm giao (delivery_points), gọi OSRM Table API để lập lịch trình giao hàng tối ưu chuỗi điểm dừng. Tự động kích hoạt Fallback Haversine khi OSRM lỗi (`OsrmError`).
- **Ràng buộc đầu vào (trả 422 nếu vi phạm):** tối đa `MAX_STOPS = 5` điểm giao (`1..5`), `order_id` không rỗng và không trùng lặp, tọa độ hợp lệ (`lat` trong `[-90, 90]`, `lng` trong `[-180, 180]`), `service_s`, `deadline_s`, `start_time_s` là số hữu hạn không âm (từ chối `NaN`/`Infinity`). Lỗi nhập liệu từ optimizer (`OptimizerInputError`) trả **422**; lỗi không lường trước trả **500**.

**Request Body mẫu:**
```json
{
  "depot": {
    "lat": 10.7691,
    "lng": 106.7064
  },
  "delivery_points": [
    {
      "order_id": "ORD_01",
      "lat": 10.7760,
      "lng": 106.7062,
      "service_s": 300
    },
    {
      "order_id": "ORD_02",
      "lat": 10.7843,
      "lng": 106.7064,
      "service_s": 300
    }
  ],
  "return_to_depot": true
}
```
**Response 200 OK mẫu:**
```json
{
  "total_distance_km": 4.25,
  "total_duration_min": 18.4,
  "optimized_sequence": ["ORD_01", "ORD_02"],
  "stops": [
    {
      "sequence": 1,
      "order_id": "ORD_01",
      "lat": 10.7760,
      "lng": 106.7062,
      "arrival_s": 210.0,
      "complete_s": 510.0,
      "late": false
    }
  ],
  "source": "OSRM_OPTIMIZED",
  "selection_reason": "Thứ tự đã tối ưu qua OSRM Table API."
}
```

## 4. API Dữ liệu Giao thông (Traffic Data)
- 4.1. *GET /api/v1/traffic/summary* (Tổng hợp dữ liệu giao thông - Tuần 3)
- **Mục đích:** Gom nhóm và thống kê dữ liệu vận tốc giao thông theo từng đoạn đường (segment_id) và khung giờ (time_slot) từ tập tin CSV của Người 2.

- **Query Parameters:**
- **route_id (optional):** Lọc theo mã tuyến (ví dụ: R1)
- **segment_id (optional):** Lọc theo đoạn đường (ví dụ: SEG01)
- **time_slot (optional):** Lọc theo khung giờ (ví dụ: cao_diem_chieu)

**Response 200 OK mẫu:**
```json
{
  "total_records": 72,
  "data": [
    {
      "segment_id": "SEG01",
      "route_id": "R1",
      "segment_name": "Tôn Đức Thắng - đoạn Công trường Mê Linh",
      "road_type": "arterial",
      "time_slot": "cao_diem_chieu",
      "avg_speed_kmh": 19.48,
      "min_speed_kmh": 14.1,
      "max_speed_kmh": 25.5,
      "observation_count": 65
    }
  ],
  "source": "TRAFFIC_OBSERVATIONS_CSV",
  "selection_reason": "Tổng hợp thành công dữ liệu giao thông cho 72 đoạn đường."
}
```
## 5. API GPS Realtime & Quản lý Chuyến đi (Tuần 4)
- 5.1. *POST /api/v1/gps/ingest*
- **Mục đích:** Tiếp nhận tín hiệu GPS telemetry theo thời gian thực từ thiết bị/script giả lập (Người 2), lưu vết vị trí/điểm hoàn thành (Người 4), tính toán lại ETA còn lại qua ML/OSRM (Người 3) và phát cảnh báo rủi ro trễ deadline.
- **Cách tính ETA & nhận diện điểm giao:** OSRM tính đường còn lại từ vị trí xe qua các điểm chưa giao theo thứ tự; model `ml/models/route_eta_model.joblib` dự báo ETA tới điểm tiếp theo (`updated_eta_min`) và tới điểm cuối (`eta_to_last_stop_min`) theo giờ của `timestamp`. `source`: `ML_ROUTE_ETA` (dự báo ML), `OSRM_NO_ML` (model chưa sẵn sàng) hoặc `FALLBACK_HAVERSINE` (không gọi được OSRM). `speed_kmh` mặc định là `null` (giới hạn `0..200` km/h): chỉ khi `0 <= speed_kmh < 10` được gửi tường minh và còn > 0,3 km mới cảnh báo kẹt xe và cộng 4 phút; khi `null` thì không cảnh báo. Điểm giao được đánh dấu `COMPLETED` theo đúng thứ tự danh sách khi khoảng cách tới đoạn thẳng nối ping trước và ping hiện tại (hoặc tới ping đầu tiên) ≤ 150 m.
- **Giải thích ETA (`eta_explanation`):** Các endpoint `/api/v1/gps/ingest` và `/api/v1/trips/{trip_id}/status` trả thêm trường tùy chọn `eta_explanation`:
  - `source`: `"ml"` hoặc `"osrm_fallback"`
  - `confidence`: `"high"` | `"medium"` | `"low"` (`"low"` khi OSRM lỗi dùng fallback; `"medium"` khi thiếu ML dùng OSRM, hoặc ngoài vùng dữ liệu huấn luyện, hoặc `ratio` bị chặn ở biên; `"high"` cho trường hợp còn lại)
  - `ratio_clamped`: `true`/`false`
  - `factors`: danh sách các yếu tố ảnh hưởng (giờ cao điểm, tốc độ xe thấp, khoảng cách còn lại...)
  - `uncertainty_min`: (tùy chọn) sai số dự kiến cho nhóm tuyến R1, R3 đọc từ `eta_model/models/route_eta_model.metrics.json`.
- **Mã lỗi & hành vi đặc biệt:** `trip_id` không tồn tại → **404**; chuyến đã ở trạng thái `COMPLETED` → trả **200** không đổi trạng thái chuyến kèm `"ignored": true`, `"reason": "trip_completed"` (sau `POST /trips/{id}/reset` thì nhận GPS lại bình thường); `timestamp` không đúng ISO 8601 (chuỗi không có múi giờ được hiểu là giờ Việt Nam `UTC+7`), lệch quá +5 phút so với giờ máy chủ, hoặc cũ/trùng với ping trước → **422**; giá trị `NaN`/`Infinity` trong JSON → **422**. Response có thêm `remaining_total_distance_km`, `eta_to_last_stop_min`, `ignored`, `reason`.
- *POST /api/v1/trips*: `trip_id` (tùy chọn) chỉ chấp nhận `[A-Za-z0-9_.-]{1,64}`, `vehicle_id` không rỗng (`1..64`), `stops` từ `1..MAX_STOPS_PER_TRIP` (mặc định `20`, cấu hình qua biến môi trường; lưu ý giới hạn này khác với `MAX_STOPS=5` của `/routes/multistop`).
- *DELETE /api/v1/trips/{trip_id}*: yêu cầu header `X-API-Key` khớp biến môi trường `API_KEY` (so sánh hằng thời gian). Nếu `API_KEY` không được đặt, mặc định từ chối **401**; chỉ cho phép xóa không cần khóa khi đặt `ALLOW_INSECURE_DELETE=1` (dùng cho dev/test).
- *GET /api/v1/trips/{trip_id}/status* trả thêm: `eta_source`, `remaining_total_distance_km`, `eta_to_last_stop_min`, `remaining_geometry` (GeoJSON LineString đường còn lại) và `stops` (`order_id`, `lat`, `lng`, `status`) để vẽ bản đồ.

**Request Body mẫu:**
```json
{
  "trip_id": "TRIP_101",
  "device_id": "TRUCK_01",
  "lat": 10.7769,
  "lng": 106.7009,
  "speed_kmh": 35.5,
  "timestamp": "2026-11-10T14:30:00Z"
}
```

**Response 200 OK mẫu:**
```json
{
  "status": "SUCCESS",
  "trip_id": "TRIP_101",
  "current_location": {
    "lat": 10.7769,
    "lng": 106.7009
  },
  "next_stop_id": "ORD_02",
  "completed_stops": ["ORD_01"],
  "remaining_distance_km": 4.85,
  "updated_eta_min": 14.5,
  "delay_risk": "on_time",
  "source": "ML_RANDOM_FOREST",
  "traffic_delay_warning": false,
  "message": "Cập nhật vị trí và tính lại ETA thành công."
}
```
- 5.2. *GET /api/v1/trips/{trip_id}/status*
- **Mục đích:** Cung cấp trạng thái mới nhất của chuyến đi phục vụ cơ chế Polling từ giao diện Frontend.

- Path Parameter: trip_id (ví dụ: TRIP_101)

**Response 200 OK mẫu:**
```json
{
  "trip_id": "TRIP_101",
  "vehicle_id": "TRUCK_01",
  "status": "IN_TRANSIT",
  "last_known_location": {
    "lat": 10.7769,
    "lng": 106.7009
  },
  "last_timestamp": "2026-11-10T14:30:00Z",
  "completed_stops": ["ORD_01"],
  "remaining_stops": ["ORD_02", "ORD_03"],
  "current_next_stop": "ORD_02",
  "remaining_distance_km": 4.85,
  "updated_eta_min": 14.5,
  "delay_risk": "on_time"
}
```
## 5b. API Tìm địa chỉ và Đánh giá model (Tuần 5)

- *GET /api/v1/geocode/search?q=<tên>&limit=5*: tìm địa điểm trong TP.HCM (Nominatim/OpenStreetMap). `q` tối thiểu 3 ký tự. Trả về `results: [{name, display_name, lat, lng}]`. Lỗi kết nối Nominatim → HTTP 502.
- *GET /api/v1/geocode/reverse?lat=..&lng=..*: tên địa điểm tại tọa độ (dùng khi bấm lên bản đồ). Không tìm được thì `name` là chuỗi tọa độ.
- Backend gọi Nominatim tối đa 1 request/giây, có cache và User-Agent riêng theo chính sách của Nominatim. Frontend chỉ gọi khi người dùng bấm "Tìm" (không gợi ý theo từng phím gõ).
- *GET /api/v1/model/metrics*: nội dung `ml/models/route_eta_model.metrics.json` (MAE, tỷ lệ sai lệch ≤ 10 phút của Baseline / RF cũ / RF mới, theo nguồn dữ liệu và tuyến chưa thấy), thêm `model_loaded` và `latest_benchmark` (kết quả `scripts/benchmark_api.py` mới nhất). Chưa train → HTTP 404.

## 6. Quy chuẩn Xử lý Lỗi (Error Handling & HTTP Status Codes)
- **400 Bad Request:** Dữ liệu gửi lên không đúng logic (ví dụ: `trip_id` bị rỗng ở các endpoint legacy).
- **401 Unauthorized:** Thiếu hoặc sai header `X-API-Key`, hoặc chưa cấu hình `API_KEY` (khi `ALLOW_INSECURE_DELETE != 1`) ở `DELETE /api/v1/trips/{trip_id}`.
- **404 Not Found:** Không tìm thấy chuyến đi (`trip_id`, bao gồm cả `POST /api/v1/gps/ingest`) hoặc tập tin dữ liệu cấu hình.
- **409 Conflict:** Trùng `trip_id` khi tạo chuyến (`POST /api/v1/trips`).
- **422 Unprocessable Entity:** Sai kiểu dữ liệu, giá trị `NaN`/`Infinity` trong JSON, sai định dạng tọa độ (`lat` ngoài `[-90, 90]`, `lng` ngoài `[-180, 180]`), `departure_time`/`timestamp` không phải ISO 8601, timestamp vượt giờ máy chủ quá 5 phút hoặc cũ/trùng với ping trước, vượt quá `MAX_STOPS = 5` ở `/routes/multistop`, `order_id` rỗng/trùng, `service_s`/`deadline_s`/`start_time_s` âm, `trip_id` sai định dạng ở `POST /trips`, hoặc `OptimizerInputError`.
- **500 Internal Server Error:** Lỗi hệ thống phát sinh chưa lường trước (không còn che lỗi nhập liệu thành 500).