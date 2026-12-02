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
ml/             Model ETA: training/, inference/, models/ (xem ml/README.md)
osm/routing/    Gọi OSRM (route, table), so khớp tuyến
osrm/           Chạy máy chủ OSRM riêng bằng Docker (xem osrm/README.md)
data/           Dữ liệu dùng cho backend và train
  scripts/      Thu dữ liệu TomTom, tạo cặp điểm, gom dữ liệu đo thật
  measured/     Hướng dẫn và nơi đặt dữ liệu đo thật (xem data/measured/README.md)
  week3/        Pipeline dữ liệu tuần 3 (Thảo Vy) và kết quả week3_output/
data_w4/        Dữ liệu và mô phỏng GPS tuần 4
scripts/        benchmark_api.py: đo thời gian phản hồi API
docs/           api-contract.md (đặc tả API), benchmark/ (kết quả đo)
```

`data/*.csv` (trips_history, traffic_observations, road_segments) là bản mà backend và script train đang dùng. `data/week3/week3_output/` là kết quả gốc của pipeline tuần 3, cột hơi khác.

## Chạy nhanh

**Một lệnh** (tự tạo `.venv`, cài thư viện lần đầu, bật OSRM riêng nếu đã chuẩn bị, chạy backend + frontend và mở trình duyệt):
```powershell
powershell -ExecutionPolicy Bypass -File start.ps1     # Windows
```
```bash
bash start.sh                                          # macOS / Linux
```
Thêm `-NoOsrm` / `--no-osrm` để không bật OSRM riêng, `-NoVenv` / `--no-venv` để dùng Python đang có.

Hoặc chạy từng phần:

**Backend** (Python 3.12):
```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload        # http://127.0.0.1:8000/docs
```

**Frontend** (Node 20+), mở cửa sổ terminal khác:
```bash
cd frontend
npm install
npm run dev                          # http://localhost:5173
```

**Cấu hình** (tùy chọn): sao chép `backend/.env.example` thành `backend/.env`.
- `OSRM_BASE_URL`: máy chủ OSRM. Mặc định là máy chủ demo công cộng; khi demo nên chạy OSRM riêng (`osrm/README.md`).
- `NOMINATIM_EMAIL`: email liên hệ khi tìm địa chỉ.

## Model ETA

```bash
python ml/training/train_route_eta_model.py
```
Tự dùng `data/trips_history.csv`, `data/tomtom_trips.csv`, `data/measured_trips.csv` (nếu có), lấy thời gian OSRM cho từng cặp điểm, in bảng so sánh Baseline / RF cũ / RF mới, lưu `ml/models/route_eta_model.joblib` và báo cáo `.metrics.json`. Kết quả xem trên tab **Đánh giá mô hình** của website. Chi tiết: `ml/README.md`.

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
