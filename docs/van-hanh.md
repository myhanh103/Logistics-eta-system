# Vận hành

## 1. Khởi động

| Mục đích | Windows | macOS, Linux |
|---|---|---|
| Chạy đầy đủ | `powershell -ExecutionPolicy Bypass -File start.ps1` | `bash start.sh` |
| Phát triển giao diện | thêm `-Dev` | thêm `--dev` |
| Không dùng OSRM riêng | thêm `-NoOsrm` | thêm `--no-osrm` |
| Dùng Python sẵn có | thêm `-NoVenv` | thêm `--no-venv` |

Chạy thủ công:

```bash
cd frontend && npm ci && npm run build && cd ../backend
pip install -r requirements.txt
uvicorn logistics.main:app --port 8000
```

| Địa chỉ | Nội dung |
|---|---|
| `/` | Trang giới thiệu, đăng nhập, bảng điều khiển |
| `/ext` | Cổng dành cho khách và shipper |
| `/docs` | Đặc tả giao diện lập trình |

## 2. Tài khoản ban đầu

Tập lệnh khởi động bật `EXT_BOOTSTRAP_DEMO=1` và tạo bốn tài khoản `admin`, `manager`, `shipper`, `customer` với mật khẩu `12345678` nếu chưa tồn tại. Không dùng chế độ này khi mở ra mạng ngoài. Với Docker, đặt `EXT_ADMIN_USER` và `EXT_ADMIN_PASSWORD` trước lần chạy đầu để tạo quản trị viên:

```bash
EXT_ADMIN_USER=quantri EXT_ADMIN_PASSWORD='mật khẩu mạnh' docker compose up --build
```

## 3. Cấu hình

Sao chép `backend/.env.example` thành `backend/.env`. Tập lệnh khởi động và Docker đọc tệp này; biến để trống được coi là chưa đặt.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `EXT_SECRET` | sinh ngẫu nhiên | Khóa ký phiên; đặt cố định để phiên không mất khi khởi động lại |
| `EXT_TOKEN_TTL_S` | 8 giờ | Thời hạn phiên |
| `EXT_DB_PATH`, `TRIP_DB_PATH` | `backend/data/` | Vị trí hai cơ sở dữ liệu |
| `EXT_BACKUP_DIR` | trống | Thư mục sao lưu; tập lệnh khởi động tự đặt |
| `EXT_CORS_ORIGINS` | cổng phát triển | Nguồn được phép gọi từ trình duyệt |
| `OSRM_BASE_URL` | máy chủ thử nghiệm công cộng | Máy chủ định tuyến |
| `OSRM_MOTORBIKE_URL` | trống | Máy chủ định tuyến riêng cho xe máy |
| `OSRM_TIMEOUT_S`, `OSRM_MAX_ATTEMPTS`, `OSRM_CACHE_TTL_S` | 10, 2, 600 | Chính sách gọi OSRM |
| `PLACE_SEARCH_URL` | Photon công cộng | Gợi ý địa điểm; `0` để tắt |
| `NOMINATIM_EMAIL` | trống | Liên hệ theo chính sách của Nominatim |
| `EXT_AUTO_DISPATCH` | 1 | Tự gán đơn có điểm lấy hàng |
| `EXT_ANSWER_MIN` | 5 | Số phút chờ shipper phản hồi; 0 để tắt |
| `EXT_DELIVERY_CODE` | 1 | Yêu cầu mã nhận hàng |
| `EXT_DISPATCH_PLAN_S` | 2 | Thời gian tối đa tính phương án chia đơn |
| `EXT_REOPT_MIN_INTERVAL_S`, `EXT_REOPT_MIN_IMPROVEMENT_S`, `EXT_REOPT_OFF_ROUTE_M` | 300, 60, 400 | Ngưỡng tối ưu lại |
| `EXT_RISK_MODEL` | 0 | Bật mô hình rủi ro trễ |
| `EXT_GEO_CHECK`, `EXT_SERVICE_PROVINCES` | 1, trống | Kiểm tọa độ, giới hạn khu vực phục vụ |
| `GPS_OUTLIER_FILTER`, `STOP_ARRIVAL_DISAMBIGUATION` | 1, 1 | Lọc GPS, phân định điểm gần nhau |
| `API_KEY`, `ALLOW_INSECURE_DELETE` | trống | Bảo vệ thao tác xóa chuyến ở `/api/v1` |
| `MAX_STOPS_PER_TRIP` | 20 | Số điểm tối đa của một chuyến |
| `EXT_CONTACT_*`, `EXT_SOCIAL_*` | trống | Liên hệ ở cuối trang giới thiệu |

Biến của giao diện nằm trong `frontend/.env.example`. `VITE_DEMO_ACCOUNTS=1` hiện nút đăng nhập nhanh, chỉ dùng khi trình diễn.

## 4. Máy chủ định tuyến

Máy chủ công cộng chỉ phù hợp để thử; hệ thống tự giới hạn một yêu cầu mỗi giây. Khi trình diễn với nhiều xe, chạy OSRM riêng theo [hướng dẫn](../osrm/README.md).

## 5. Một tiến trình duy nhất

Không đặt `--workers` lớn hơn 1, không đặt `WEB_CONCURRENCY` lớn hơn 1, không cho hai vùng chứa dùng chung một cơ sở dữ liệu. Máy chủ phát hiện và từ chối khởi động. Tệp `.lock` cạnh cơ sở dữ liệu là bình thường, không cần xóa.

## 6. Sao lưu và khôi phục

Khi khởi động, hai cơ sở dữ liệu được chép vào `EXT_BACKUP_DIR`, cách nhau ít nhất một giờ, giữ 20 bản gần nhất. Máy chạy liên tục nhiều ngày cần được khởi động lại định kỳ để có bản sao mới.

Khôi phục:

1. Dừng máy chủ.
2. Giữ lại một bản của hai tệp hiện tại.
3. Chép `logistics_ext.db` và `trips.db` từ bản sao lưu vào vị trí đang dùng.
4. Khởi động và kiểm tra số tài khoản trong nhật ký khởi động.

Bản sao lưu chứa dữ liệu khách hàng, không chia sẻ.

## 7. Xử lý sự cố

| Hiện tượng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| Thiếu tài khoản sau khi khởi động | Đang dùng cơ sở dữ liệu ở vị trí khác | Đọc đường dẫn trong nhật ký khởi động, kiểm tra `EXT_DB_PATH`. Nhật ký nêu cả tệp không dùng khi có hai cơ sở dữ liệu |
| Báo chỉ hỗ trợ một tiến trình | Máy chủ cũ còn chạy | Tắt tiến trình cũ |
| ETA ghi là ước tính | OSRM không phản hồi | Kiểm tra `OSRM_BASE_URL` và `/api/v1/health/ready` |
| Bản đồ trống | Không tới được máy chủ ô bản đồ | Bấm Thử lại; kiểm tra mạng |
| Điện thoại không cho định vị | Trang không chạy trên HTTPS | Dùng tên miền có chứng chỉ |
| Đơn không có người nhận | Không shipper nào đủ điều kiện | Đọc lý do trong thông báo của quản lý |
