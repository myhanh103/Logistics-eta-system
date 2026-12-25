# Giao diện lập trình

## 1. Quy ước chung

| Nội dung | Quy ước |
|---|---|
| Địa chỉ gốc | `http://127.0.0.1:8000` |
| Đặc tả đầy đủ, luôn khớp với mã | `/docs` (tương tác), `/openapi.json` |
| Định dạng | JSON, UTF-8 |
| Xác thực | `Authorization: Bearer <token>`, lấy từ `POST /ext/api/auth/login` |
| Tọa độ | WGS84; hình học theo GeoJSON, thứ tự kinh độ rồi vĩ độ |

Có hai nhóm đường dẫn. `/ext/api` phục vụ nghiệp vụ giao hàng. `/api/v1` phục vụ dự báo, so sánh tuyến và chuyến theo dõi độc lập. Chuyến thuộc tuyến do `/ext/api` quản lý không ghi được qua `/api/v1`.

### Mã trạng thái

| Mã | Ý nghĩa |
|---|---|
| 401 | Chưa đăng nhập, phiên hết hạn hoặc phiên của tài khoản đã bị khóa |
| 403 | Đã đăng nhập nhưng không có quyền trên đối tượng; đăng nhập bằng tài khoản bị khóa hoặc chờ duyệt |
| 404 | Không tìm thấy đối tượng |
| 409 | Xung đột với trạng thái hiện tại |
| 422 | Dữ liệu vào không hợp lệ |
| 429 | Vượt giới hạn tần suất |
| 502 | Dịch vụ ngoài không phản hồi |

Lỗi trả về `{"detail": "..."}` với câu tiếng Việt có thể hiển thị cho người dùng. Riêng mã 422 do kiểm lược đồ, `detail` là danh sách đối tượng, mỗi đối tượng có `loc`, `msg` và `type`.

### Chống tạo trùng

`POST /ext/api/orders` nhận tiêu đề `Idempotency-Key`. Gửi lại cùng khóa và cùng nội dung thì nhận kết quả của lần đầu.

### Hai nghĩa của `order_id`

Trong `/ext/api`, `order_id` là số nguyên và luôn đi kèm `order_code`. Trong chuyến theo dõi (`live.stop_etas`, `/api/v1/trips`), `order_id` là chuỗi và bằng `order_code` của đơn. Khi nối hai nguồn phải khớp theo `order_code`; so số với chuỗi luôn cho kết quả rỗng mà không báo lỗi.

## 2. Nhóm nghiệp vụ `/ext/api`

| Nhóm | Đường dẫn chính | Quyền |
|---|---|---|
| Tài khoản | `/auth/login`, `/auth/register`, `/auth/me`, `/auth/change-password` | Mọi vai trò |
| Quản trị tài khoản | `/users`, `/users/{id}/lock`, `/unlock`, `/reset-password` | Quản trị |
| Đơn hàng | `/orders`, `/orders/{id}`, `/confirm`, `/cancel`, `/dispatch`, `/redeliver` | Theo vai trò |
| Chọn đường, địa điểm | `/route-options`, `/places/suggest`, `/places/at`, `/address-check` | Đã đăng nhập |
| Tuyến | `/routes`, `/routes/{id}`, `/start`, `/cancel`, `/orders`, `/gps` | Quản lý; shipper của tuyến |
| Giao hàng | `/routes/{id}/orders/{order_id}/deliver`, `/fail`, `/decline` | Shipper của tuyến |
| Lịch sử tuyến | `/routes/{id}/eta-history`, `/gpx`, `/replay` | Xem mục 3 và đặc tả |
| Đổi thứ tự | `/routes/{id}/reopt-suggestions`, `/approve`, `/reject` | Quản lý |
| Chia đơn | `/dispatch-decisions`, `/approve`, `/reject`, `/routes/{id}/rescue` | Quản lý |
| Đội xe | `/vehicles`, `/depots`, `/cost-rates`, `/restricted-zones`, `/shippers` | Quản lý |
| Shipper tự phục vụ | `/shippers/me/location`, `/accepting`, `/vehicle` | Shipper |
| Sự cố | `/routes/{id}/exceptions`, `/exceptions`, `/resolve` | Shipper của tuyến; quản lý |
| Giám sát | `/monitor`, `/alerts`, `/reports/kpi`, `/reports/eta-accuracy`, `/reports/delay-causes`, `/audit-log` | Quản lý |
| Thông báo | `/notifications`, `/read`, `/read-all` | Chủ thông báo |
| Mô phỏng | `/routes/{id}/simulate`, `/simulate/apply`, `/trips/{id}/simulate-run`, `/simulation/routes` | Quản lý; xem đặc tả |
| Công khai | `/public/info`, `/health` | Không cần đăng nhập |

`GET /simulation/routes` liệt kê các tuyến chưa hủy có thể đưa vào mô phỏng. Lấy `trip_id` trong kết quả để gọi `/trips/{id}/simulate-run`, và truyền `started_at` vào `start_at` khi muốn mô phỏng đúng giờ xuất phát thật. Cả hai đường dẫn chỉ đọc.

`GET /dispatch-decisions` trả kèm `proposal` đầy đủ với đề xuất còn chờ duyệt; các đề xuất đã quyết định có `proposal` bằng `null`.

## 3. Xem lại chuyến: `GET /ext/api/routes/{route_id}/replay`

### 3.1. Mục đích

Trả toàn bộ diễn biến của một tuyến trong một lần gọi để vẽ lại chuyến trên bản đồ và trên trục thời gian. Phép đọc không ghi dữ liệu, không gọi dịch vụ định tuyến và không tính lại ETA.

### 3.2. Quyền truy cập

| Người gọi | Kết quả |
|---|---|
| Quản lý, quản trị | 200 |
| Shipper của tuyến | 200 |
| Shipper khác, khách hàng | 403 |
| Tuyến không tồn tại | 404 |

### 3.3. Phản hồi

```json
{
  "route_id": 1,
  "status": "COMPLETED",
  "started_at": "2026-12-22T07:59:30Z",
  "completed_at": "2026-12-22T09:15:00Z",
  "start": "2026-12-22T08:00:00Z",
  "end": "2026-12-22T08:10:00Z",
  "gps_total": 2,
  "gps": [
    {"t": "2026-12-22T08:00:00Z", "lat": 10.77, "lng": 106.7, "speed_kmh": 25.0, "accuracy_m": 8.0},
    {"t": "2026-12-22T08:10:00Z", "lat": 10.77, "lng": 106.7, "speed_kmh": 25.0, "accuracy_m": 8.0}
  ],
  "eta": [
    {"t": "2026-12-22T08:10:00Z", "order_code": "ORD000001", "eta_min": 52.0, "remaining_km": 2.0, "delay_risk": "on_time", "source": "osrm", "confidence": "high"}
  ],
  "stops": [
    {"order_code": "ORD000001", "seq": 1, "lat": 10.78, "lng": 106.702, "status": "COMPLETED", "deadline": "2026-12-22T09:00:00Z", "arrived_at": "2026-12-22T09:12:00Z", "completed_at": "2026-12-22T09:15:00Z"}
  ],
  "alerts": [
    {"order_code": "ORD000001", "level": "at_risk", "resolved_at": null, "eta_min": 12.0, "slack_min": 3.0, "created_at": "2026-12-22T08:11:00Z"}
  ],
  "summary": [
    {"order_code": "ORD000001", "first_alert_at": "2026-12-22T08:11:00Z", "lead_min": 49.0, "late_min": 12.0}
  ]
}
```

| Trường | Ý nghĩa |
|---|---|
| `status` | `PLANNED`, `IN_PROGRESS`, `COMPLETED` hoặc `CANCELLED` |
| `start`, `end` | Mốc sớm nhất và muộn nhất trong GPS và ETA; `null` khi chưa có dữ liệu |
| `gps_total` | Số điểm GPS đã lưu trước khi rút gọn |
| `gps` | Tối đa 2.000 điểm, rút đều theo thứ tự thời gian, luôn giữ điểm đầu và điểm cuối |
| `eta` | Mọi lần dự báo; `order_code` là `null` khi dự báo không gắn với đơn |
| `eta[].delay_risk` | `on_time`, `at_risk` hoặc `late` |
| `stops` | Điểm giao theo thứ tự `seq` hiện tại của tuyến; `status` là `PENDING`, `COMPLETED`, `FAILED` hoặc `CANCELLED` |
| `stops[].arrived_at` | Giờ xe tới điểm theo GPS |
| `stops[].completed_at` | Giờ shipper bấm xác nhận |
| `alerts` | Cảnh báo của riêng tuyến này, không gồm cảnh báo của cùng đơn trên tuyến khác |
| `alerts[].level` | `at_risk` hoặc `late` |
| `summary[].lead_min` | Hạn giao trừ thời điểm cảnh báo đầu tiên, tính bằng phút; số âm nghĩa là cảnh báo sau hạn |
| `summary[].late_min` | Giờ tới trừ hạn giao, tính bằng phút; số âm nghĩa là tới sớm |

Mọi thời điểm ở dạng ISO 8601, múi giờ UTC, kết thúc bằng `Z`. Giao diện đổi sang giờ địa phương khi hiển thị. Danh sách rỗng là kết quả hợp lệ của tuyến chưa có dữ liệu. Thiếu một trong hai mốc thì `lead_min` hoặc `late_min` là `null`; không dùng giờ xác nhận thay cho giờ tới.

Phản hồi không chứa tên, số điện thoại, địa chỉ hay ghi chú của khách hàng.

### 3.4. Hai đồng hồ khác nhau

Đây là điểm dễ diễn giải sai nhất.

| Dữ liệu | Đồng hồ |
|---|---|
| `gps[].t`, `eta[].t`, `stops[].arrived_at` khi do GPS ghi nhận | Thiết bị của shipper, tại lúc đo |
| `alerts[].created_at`, `alerts[].resolved_at`, `stops[].completed_at`, `started_at`, `completed_at` | Máy chủ, tại lúc xử lý |

Khi điện thoại mất mạng, điểm GPS được gửi bù với giờ đo ban đầu, còn cảnh báo sinh ra lúc máy chủ nhận được. Một cảnh báo khi đó có thể xuất hiện muộn hơn nhiều phút so với điểm GPS gây ra nó, thậm chí sau mốc `end`. Đồng hồ điện thoại chạy lệch cũng tạo ra sai khác tương tự.

Yêu cầu đối với giao diện:

1. Không tự dịch chuyển mốc thời gian để hai chuỗi khớp nhau.
2. Mở rộng trục thời gian để chứa cả cảnh báo nằm ngoài khoảng từ `start` đến `end`.
3. Ghi chú rằng `lead_min` tính theo lúc máy chủ phát cảnh báo, tức là lúc quản lý thật sự có thể biết.

### 3.5. Khoảng trống dữ liệu

Khoảng cách lớn giữa hai điểm GPS liên tiếp là mất tín hiệu hoặc ứng dụng bị tạm dừng. Nên vẽ đoạn đó bằng nét đứt, không nội suy vị trí. `accuracy_m` có thể là `null` khi thiết bị không cung cấp.

## 4. Nhóm dự báo `/api/v1`

| Đường dẫn | Mục đích |
|---|---|
| `POST /routes/compare` | Lấy các tuyến giữa hai điểm, dự báo ETA từng tuyến, xếp hạng |
| `POST /routes/multistop` | Tối ưu thứ tự của tối đa 5 điểm giao |
| `POST /gps/ingest` | Nhận GPS của chuyến độc lập, tính lại ETA |
| `GET /trips`, `/trips/{id}/status`, `/trips/{id}/replay` | Đọc chuyến; `/replay` ở nhóm này trả điểm mô phỏng dọc đường dự kiến, khác với mục 3. Trường `is_simulation` đánh dấu chuyến dành cho mô phỏng, không tính vào số liệu vận hành và không xóa được |
| `POST /trips`, `/trips/{id}/reset`, `/trips/{id}/stops/{order_id}/deliver` | Ghi chuyến độc lập |
| `DELETE /trips/{id}` | Cần thêm tiêu đề `X-API-Key` |
| `GET /traffic/summary` | Tổng hợp tốc độ theo đoạn đường; dữ liệu mô phỏng, có trường `is_simulated` |
| `GET /geocode/search`, `/geocode/reverse` | Tra địa chỉ qua Nominatim |
| `GET /model/metrics` | Kết quả đánh giá mô hình |
| `GET /health/ready` | Mức sẵn sàng của mô hình và dịch vụ định tuyến |

Mọi thao tác ghi và mọi thao tác đọc chuyến đều cần đăng nhập. `POST /gps/track` chỉ xác nhận đã nhận, không lưu dữ liệu, được giữ để tương thích.

### Ví dụ so sánh tuyến

```json
{
  "origin": {"lat": 10.773233, "lng": 106.697935},
  "destination": {"lat": 10.79482, "lng": 106.72195},
  "departure_time": "2026-12-23T08:00:00+07:00"
}
```

Phản hồi gồm `recommended_route_id`, `candidate_routes`, `ranking`, `selection_reason` và `prediction_source`. Giá trị `ml_random_forest` cho biết ETA do mô hình dự báo, `osrm_fallback_not_ml` cho biết mô hình không sẵn sàng.

### Nhận GPS

Hệ thống từ chối mốc thời gian vượt giờ máy chủ quá 5 phút hoặc không mới hơn điểm trước. Tọa độ bất thường nhận phản hồi 200 kèm `ignored: true` và lý do, trạng thái chuyến không đổi. Điểm đầu tiên cách điểm xuất phát và mọi điểm giao trên 100 km bị coi là bất thường. Mốc đo cũ hơn giờ bắt đầu tuyến trên một ngày bị từ chối với mã 422.

Với tuyến giao hàng, điểm gửi bù sau khi tuyến đã hoàn thành vẫn được lưu nếu đo trong thời gian chạy tuyến; phản hồi kèm `late: true` và trạng thái tuyến không đổi.

Trường `eta_explanation` nêu nguồn dự báo, mức tin cậy và các yếu tố ảnh hưởng.
