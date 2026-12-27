# Phần mở rộng: quản lý giao hàng nhiều điểm (tài khoản, đơn hàng, shipper, tuyến, cảnh báo, thông báo)

Gói này **chạy cạnh** hệ thống ETA có sẵn và **không sửa** `app/`, `src/`, `eta_model/`, `data/`, `gps_data/` hay `frontend/`.
Nó chỉ gọi các hàm công khai của hệ thống cũ (tạo chuyến, nhận GPS + tính ETA bằng ML, tối ưu tuyến)
và lưu dữ liệu nghiệp vụ vào SQLite riêng (`EXT_DB_PATH`, mặc định `logistics_ext/data/logistics_ext.db`).

## Chạy
```bash
cd backend
pip install -r requirements.txt
# Tài khoản admin đầu tiên (không có mật khẩu mặc định)
export EXT_ADMIN_USER=admin EXT_ADMIN_PASSWORD='đặt-mật-khẩu-của-bạn'   # PowerShell: $env:EXT_ADMIN_USER="admin"
export EXT_SECRET='chuỗi-bí-mật-dài'        # khóa ký token; bỏ trống = sinh ngẫu nhiên mỗi lần chạy
uvicorn logistics_ext.main:app --port 8000
```
- Giao diện: http://127.0.0.1:8000/ext/ — API: http://127.0.0.1:8000/docs (nhóm "Mở rộng").
- Hệ thống cũ vẫn chạy bình thường ở `/api/v1/...`; chạy `uvicorn app.main:app` như trước nếu không cần phần mở rộng.

## Cấu trúc mã (phân tầng)
```
logistics_ext/
  core/       config, errors, db (13 bảng), security      <- không phụ thuộc tầng khác
  adapters/   legacy_eta.py                               <- DUY NHẤT nơi import từ app/ (hệ thống ETA cũ)
  services/   lifecycle, notifications, accounts, orders, alerts, routes, tracking   <- nghiệp vụ
  schemas/    Pydantic request/response
  api/        router FastAPI, mỏng: kiểm quyền + gọi services
  web/        index.html, app.js, styles.css
  main.py     app = app cũ + router /ext/api + giao diện /ext
```
Quy tắc phụ thuộc: `api -> services -> (core, adapters)`; `adapters` mới được gọi `app/`. Đổi tên/chữ ký hàm của hệ thống cũ chỉ cần sửa `adapters/legacy_eta.py`.

## Chức năng
| Phân hệ | Nội dung |
|---|---|
| Tài khoản | Khách tự đăng ký; admin tạo nhân viên/shipper/admin. Token ký HMAC-SHA256, mật khẩu PBKDF2. Phân quyền theo vai trò. |
| Khách hàng | Hồ sơ và địa chỉ mặc định (có tọa độ). |
| Đơn hàng | Tạo, sửa, xác nhận, hủy. Vòng đời: Mới tạo → Đã xác nhận → Đã phân công → Đang giao → Giao thành công / Giao thất bại / Đã hủy. Mọi chuyển trạng thái được kiểm tra và ghi vào `delivery_progress`. |
| Shipper và tuyến | Nhân viên chọn shipper rảnh + nhiều đơn đã xác nhận → tạo tuyến nhiều điểm (tối ưu thứ tự bằng bộ tối ưu cũ khi ≤ 5 điểm). Một chuyến tương ứng được tạo trong hệ thống ETA cũ. |
| Giao hàng | Shipper bắt đầu, gửi GPS (hệ thống ETA cũ kiểm tra, ghi nhận điểm đã giao và tính ETA bằng ML), báo giao thất bại. |
| Cảnh báo trễ | Mỗi lần có GPS: ghi `eta_logs`; nếu điểm kế tiếp `at_risk`/`late` thì mở `delay_alerts` (không gửi lặp khi cùng mức; tự đóng khi hết nguy cơ hoặc đã giao). |
| Thông báo | Xác nhận đơn → khách; phân công → shipper; cập nhật trạng thái → khách; cảnh báo trễ → nhân viên/admin; giao thất bại → nhân viên/admin và khách. |

## 13 bảng
roles, users, customers, shippers, orders, order_details, routes, route_stops, delivery_progress, gps_locations, eta_logs, delay_alerts, notifications (khóa ngoại bật, ràng buộc CHECK cho trạng thái và tọa độ).

## Kiểm thử
```bash
cd backend
# phần mở rộng (OSRM giả lập tắt: hệ thống dùng ETA dự phòng)
OSRM_BASE_URL=http://127.0.0.1:9 python -m pytest tests_ext -q -c pytest_ext.ini --cov=logistics_ext
# bộ test gốc (không đổi)
OSRM_BASE_URL=http://127.0.0.1:9 TRIP_DB_PATH=:memory: python -m pytest -q
```
Windows PowerShell: dùng `$env:OSRM_BASE_URL="http://127.0.0.1:9"` rồi chạy `python -m pytest tests_ext -q -c pytest_ext.ini`.

## Hạn chế đã biết
- Cảnh báo trễ chỉ xét **điểm giao kế tiếp** (cách hệ thống ETA cũ tính rủi ro), không dự báo cho các điểm sau.
- Giao thất bại đánh dấu điểm trong chuyến cũ bằng `trip_state_service.save` (hàm công khai); ETA tính lại ở ping GPS kế tiếp.
- Giao diện `/ext` là HTML/CSS/JS thuần (thư mục `web/`, không dùng React) để không sửa frontend cũ; sơ đồ tuyến vẽ bằng SVG, không dùng bản đồ nền.
- Thời gian trong giao diện hiển thị theo múi giờ Việt Nam; trong API và CSDL là UTC (ISO 8601).
