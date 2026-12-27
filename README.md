# Logistics-eta-system

Ứng dụng Machine Learning dự báo thời gian di chuyển và website hỗ trợ lựa chọn tuyến đường giao hàng trên một số hành lang giao thông tại TP.HCM.

- Website nhập điểm đi / điểm đến / giờ khởi hành → lấy các tuyến ứng viên từ OSRM → dự báo ETA từng tuyến bằng model Random Forest → đề xuất tuyến có ETA thấp nhất.
- Mở rộng: tối ưu giao nhiều điểm, theo dõi chuyến và cập nhật ETA khi có GPS mới.

## Cấu trúc

```
backend/        FastAPI (API so sánh tuyến, multistop, GPS, giao thông, tìm địa chỉ, đánh giá model)
  app/          Ứng dụng FastAPI
  src/          Thuật toán chọn tuyến, multistop, theo dõi chuyến
  tests/        pytest
frontend/       React + Vite + shadcn/ui (xem frontend/README.md)
eta_model/      Model ETA: training/, inference/, models/ (xem eta_model/README.md)
osm/routing/    Gọi OSRM (route, table), so khớp tuyến
osrm/           Chạy máy chủ OSRM riêng bằng Docker (xem osrm/README.md)
data/           Dữ liệu dùng cho backend và train
  scripts/      Thu dữ liệu TomTom, tạo cặp điểm, gom dữ liệu đo thật
  measured/     Hướng dẫn và nơi đặt dữ liệu đo thật (xem data/measured/README.md)
  pipeline/     Pipeline chuẩn hóa dữ liệu và kết quả output/
gps_data/       Dữ liệu và mô phỏng GPS
scripts/        benchmark_api.py: đo thời gian phản hồi API
docs/           api-contract.md (đặc tả API), benchmark/ (kết quả đo)
```

`data/*.csv` (trips_history, traffic_observations, road_segments) là bản mà backend và script train đang dùng. `data/pipeline/output/` là kết quả gốc của pipeline chuẩn hóa, cột hơi khác.

## Chạy nhanh

**Một lệnh, một địa chỉ duy nhất** (tự tạo `.venv`, cài thư viện lần đầu, bật OSRM riêng nếu đã chuẩn bị, build frontend rồi chạy backend — không cần mở riêng `npm run dev`, chỉ 1 local http://127.0.0.1:8000 có cả giao diện lẫn API):
```powershell
powershell -ExecutionPolicy Bypass -File start.ps1     # Windows
```
```bash
bash start.sh                                          # macOS / Linux
```
Thêm `-NoOsrm` / `--no-osrm` để không bật OSRM riêng, `-NoVenv` / `--no-venv` để dùng Python đang có.

**Đang sửa giao diện và muốn hot-reload?** Thêm `-Dev` / `--dev` để chạy 2 local như trước (backend `:8000` + Vite dev `:5173`), tiện khi code frontend vì không cần build lại mỗi lần sửa:
```powershell
powershell -ExecutionPolicy Bypass -File start.ps1 -Dev
```
```bash
bash start.sh --dev
```

Hoặc chạy từng phần bằng tay — **chạy chung 1 local** (build frontend, backend tự phục vụ cả giao diện):
```bash
cd frontend && npm install && npm run build && cd ..
cd backend
pip install -r requirements.txt
uvicorn logistics_ext.main:app            # http://127.0.0.1:8000  (vừa giao diện vừa API, cả /ext/api)
# Chỉ cần lõi ETA (không có đăng nhập/đăng ký, quản lý giao hàng): uvicorn app.main:app
```

Hoặc **2 local riêng khi đang code frontend** (cần hot-reload):
```bash
cd backend
pip install -r requirements.txt
uvicorn logistics_ext.main:app --reload   # http://127.0.0.1:8000/docs (nạp thêm /ext/api: đăng nhập/đăng ký thật)
```
```bash
cd frontend   # mở cửa sổ terminal khác
npm install
npm run dev                          # http://localhost:5173
```

**Cấu hình** (tùy chọn): sao chép `backend/.env.example` thành `backend/.env`.
- `OSRM_BASE_URL`: máy chủ OSRM. Mặc định là máy chủ demo công cộng; khi demo nên chạy OSRM riêng (`osrm/README.md`).
- `OSRM_CACHE_TTL_S`: thời gian giữ cache tuyến OSRM (giây, mặc định `60`). Lưu ý: trong khoảng TTL này, cache có thể trả tuyến cũ khi đường thay đổi đột xuất; đặt `0` để tắt cache.
- `NOMINATIM_EMAIL`: email liên hệ khi tìm địa chỉ.
- `API_KEY` và `ALLOW_INSECURE_DELETE`: `DELETE /api/v1/trips/{id}` yêu cầu header `X-API-Key` khớp `API_KEY`; nếu `API_KEY` không đặt thì mặc định trả `401` (trừ khi đặt `ALLOW_INSECURE_DELETE=1` cho môi trường dev/test). Frontend không gọi endpoint này trực tiếp — trang "Theo dõi chuyến" dùng `DELETE /ext/api/trips/{id}` (yêu cầu đăng nhập vai trò nhân viên/quản trị thay vì khóa API tĩnh).
- `MAX_STOPS_PER_TRIP`: số điểm dừng tối đa khi tạo chuyến `POST /api/v1/trips` (mặc định `20`; khác với giới hạn `MAX_STOPS=5` của bộ tối ưu `/routes/multistop`).
- `USE_DEPOT_ON_FIRST_PING`: mặc định `1` (dùng đoạn `depot -> ping đầu` để nhận diện điểm giao ở ping đầu tiên; đặt `0` nếu xe không xuất phát từ depot).
- `EXT_REOPT_AT_RISK_BUFFER_S`, `EXT_REOPT_MIN_INTERVAL_S`, `EXT_REOPT_MIN_IMPROVEMENT_S`: ngưỡng của tính năng tự đánh giá rủi ro trễ + đề xuất tính lại thứ tự giao (`logistics_ext/services/reopt.py`, nối `backend/src/delay_risk_detector.py` + `multistop_optimizer.replan` vào luồng GPS thật — xem mục dưới).

## Đánh giá rủi ro trễ & đề xuất tính lại thứ tự (re-optimization)

Sau mỗi lần nhận GPS của một tuyến nhiều điểm đang chạy (`POST /ext/api/routes/{id}/gps`), hệ thống
dựng lại ETA cho mọi điểm còn lại từ vị trí hiện tại của xe, phân loại rủi ro trễ từng đơn
(`delay_risk_detector.assess`) và — nếu có đơn trễ/sắp trễ và còn đủ điểm để đảo thứ tự — tìm thứ tự
tốt hơn bằng `multistop_optimizer.replan` (giữ nguyên điểm kế tiếp vì xe đã hướng tới đó). Thứ tự mới
**không tự động áp dụng**: chỉ tạo một đề xuất (`GET /ext/api/routes/{id}/reopt-suggestions`) và báo
nhân viên/quản trị; phải duyệt (`POST .../reopt-suggestions/{id}/approve`) mới đổi thứ tự thật, hoặc
từ chối (`.../reject`) để giữ nguyên. Lỗi khi lấy ma trận OSRM (vd. máy chủ OSRM tạm ngưng) chỉ bỏ qua
lần đánh giá đó, không ảnh hưởng tới việc ghi nhận GPS chính.

Hai gap phụ khác phát hiện cùng đợt audit cũng đã xử lý: chuông thông báo trên header trước đây hiển
thị 2 thông báo hardcode, chưa từng gọi `GET /ext/api/notifications` dù backend đã có sẵn — nay lấy dữ
liệu thật qua React Query (`src/services/notificationsApi.js`), thay cho slice Redux cũ (đã xoá, không
còn khớp với kiến trúc 3 tầng state đã ghi trong `store.js`). `eta_logs` được ghi mỗi lần nhận GPS
nhưng trước đây không có endpoint nào đọc lại — đã thêm `GET /ext/api/routes/{id}/eta-history`.

Ảnh nền bản đồ dùng OpenGIS Việt Nam (MapLibre GL JS) qua `VITE_OPENGIS_BASE_URL`.

## Fleet management & quản lý shipper (P1, audit 12/2026)

Hai gap P1 còn lại của Gap Analysis: trước đây không có cách quản lý xe thật (chỉ có `vehicle_id`
tự khai khi shipper đăng ký) và không có cách khoá một shipper đang hoạt động hay xem shipper nào
đang bận. Đã bổ sung:

- **Quản lý phương tiện** (`/ext/api/vehicles`): CRUD xe (biển số, loại xe, tải trọng, trạng thái
  ACTIVE/MAINTENANCE/INACTIVE) và gán/gỡ xe cho shipper (`.../assign`, `.../unassign`) — một xe chỉ
  gán được cho một shipper tại một thời điểm, chỉ gán được khi xe đang ACTIVE. Trang **Quản lý
  phương tiện** trên web.
- **Quản lý shipper** (mở rộng `/ext/api/shippers`): `PUT /shippers/{id}` sửa hồ sơ, `POST
  .../lock` và `.../unlock` khoá/mở khoá tài khoản đang hoạt động (khác `approve`/`reject` vốn chỉ
  dành cho shipper tự đăng ký lần đầu), `GET .../workload` xem tuyến đang chạy + thống kê. Trang
  **Quản lý shipper** trên web.
- **Ràng buộc tải trọng (P2)**: `POST /ext/api/routes` giờ chặn (422) nếu tổng `weight_kg` các đơn
  vượt `capacity_kg` của xe đang gán cho shipper đó — kiểm tra ở lớp nghiệp vụ
  (`logistics_ext/services/routes.py`) trước khi gọi optimizer, không sửa `multistop_optimizer`
  (code gốc). Shipper chưa gán xe hoặc xe không khai tải trọng: bỏ qua (không đủ dữ liệu).
- **Chọn tuyến theo biển báo — tránh đường cấm theo loại xe (P3)**: hệ thống OSRM hiện dùng
  (`osrm/`) extract graph một lần với profile `car.lua` cố định — muốn phân biệt theo loại xe
  (vd. cấm xe tải) đúng cách cần build lại OSRM với profile Lua riêng cho xe tải (Docker +
  dataset OpenStreetMap vài trăm MB), không khả thi để làm và kiểm thử trong môi trường
  dev/CI hiện tại. Thay vào đó dùng khu vực cấm/giới hạn tự khai (mô phỏng biển báo cấm tải
  thực tế trong đời sống — không cần gọi OSRM):
  - `POST/GET/PUT/DELETE /ext/api/restricted-zones` (chỉ nhân viên/quản trị): khai báo khu vực
    (tâm toạ độ + bán kính mét) và danh sách loại xe bị áp dụng (`vehicle_types`, trong
    `MOTORBIKE`/`VAN`/`TRUCK`).
  - `POST /ext/api/routes` chặn (422) nếu kho hàng hoặc bất kỳ điểm giao nào nằm trong bán kính
    một khu vực áp dụng cho loại xe đang gán cho shipper (khoảng cách Haversine, tái dùng
    `calculate_haversine_distance` — `app/services/route_selector.py`, code gốc, chỉ gọi không
    sửa). Shipper chưa gán xe: bỏ qua (không biết loại xe, không đủ dữ liệu).
- **VRP đa xe (P3)**: `multistop_optimizer` (code gốc, `backend/src`) chỉ tối ưu thứ tự giao cho
  1 xe/1 kho/tối đa 5 điểm (vét cạn hoán vị). `POST /ext/api/routes/multi-vehicle` thêm một lớp
  phân nhóm nhiều xe phía trên, không viết lại hay thay thế bộ tối ưu đó: thuật toán "sweep"
  (Gillett & Miller) sắp các đơn theo góc quét quanh kho, chia thành nhóm liên tiếp (tối đa số
  điểm cho phép/chuyến), mỗi nhóm giao cho một shipper đang rảnh (`shipper_ids` tuỳ chọn, mặc
  định dùng mọi shipper AVAILABLE) — rồi gọi lại `routes.create_route` cho từng nhóm (đã có sẵn
  ràng buộc tải trọng P2 + khu vực cấm theo loại xe ở trên). Một nhóm bị chặn (vượt tải, vào khu
  vực cấm...) không huỷ các nhóm khác đã tạo thành công; đơn trong nhóm lỗi hoặc dư (hết shipper
  rảnh) giữ nguyên trạng thái CONFIRMED, trả về lý do để nhân viên tự xử lý tiếp.

## Model ETA

```bash
python eta_model/training/train_route_eta_model.py
```
Tự dùng `data/trips_history.csv`, `data/tomtom_trips.csv`, `data/measured_trips.csv` (nếu có), lấy thời gian OSRM cho từng cặp điểm, in bảng so sánh Baseline / RF cũ / RF mới, lưu `eta_model/models/route_eta_model.joblib` và báo cáo `.metrics.json`. Kết quả xem trên tab **Đánh giá mô hình** của website. Chi tiết: `eta_model/README.md`.

Thêm dữ liệu:
- Dự báo TomTom: `data/scripts/collect_tomtom.py`, thêm cặp điểm bằng `data/scripts/make_od_pairs.py`.
- Dữ liệu đo thật: `data/measured/README.md`.

## Kiểm thử

```bash
cd backend && pytest                 # test backend
cd frontend && npm run build         # kiểm tra frontend build được
python scripts/benchmark_api.py      # đo thời gian phản hồi (backend phải đang chạy)
```

GitHub Actions (`.github/workflows/ci.yml`) tự chạy hai bước đầu cho mọi Pull Request.

## Quy trình làm việc nhóm

1. Luôn tạo nhánh mới từ `main` mới nhất: `git checkout main && git pull && git checkout -b ten-nhanh`.
2. Commit và push nhánh bằng git. **Không xóa/upload thư mục qua giao diện web GitHub** (dễ xóa nhầm code của người khác).
3. Mở Pull Request vào `main`, chờ CI xanh và ít nhất 1 người duyệt rồi mới merge.
4. Sau khi PR được merge, xóa nhánh cũ và tạo nhánh mới từ `main` cho việc tiếp theo.

Dữ liệu bản đồ © OpenStreetMap contributors (ODbL).
