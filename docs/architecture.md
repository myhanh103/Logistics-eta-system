# Kiến trúc hệ thống

Hệ thống gồm 4 phần: frontend React gọi backend FastAPI; backend dùng OSRM để tìm đường và
model Random Forest để dự báo ETA; trạng thái chuyến đi lưu trong SQLite. Mọi kết quả ETA đều
ghi rõ nguồn (ML, OSRM hay ước tính đường chim bay) để người dùng biết độ tin cậy.

```mermaid
flowchart LR
    subgraph FE["frontend/ (React 19 + Vite)"]
        P1[So sánh tuyến]
        P2[Giao thông]
        P3[Giao nhiều điểm]
        P4[Theo dõi chuyến]
        P5[Đánh giá mô hình]
    end

    subgraph BE["backend/app (FastAPI, /api/v1)"]
        RR["real_routes.py<br/>/routes/compare"]
        EP["endpoints.py<br/>/routes/multistop, /traffic/summary,<br/>/gps/ingest, /trips/{id}/status"]
        TR["trips.py<br/>/trips, /replay, /reset"]
        MI["model_info.py<br/>/model/metrics"]
        GC["geocode.py<br/>/geocode/*"]
        SV["services/<br/>realtime_eta, trip_state,<br/>trip_replay, multistop_optimizer"]
    end

    SRC["backend/src<br/>route_selector (chọn tuyến)"]
    ML["eta_model/inference<br/>route_eta_model"]
    OSM["osm/routing<br/>candidate_routes, route_service"]
    OSRM[("OSRM<br/>Docker riêng hoặc máy chủ demo")]
    DB[("SQLite<br/>backend/data/trips.db")]
    NOM[("Nominatim<br/>tìm địa chỉ")]

    P1 --> RR
    P2 --> EP
    P3 --> EP
    P3 --> TR
    P4 --> EP
    P4 --> TR
    P5 --> MI
    P1 --> GC
    RR --> OSM
    RR --> ML
    RR --> SRC
    EP --> SV
    TR --> SV
    SV --> OSM
    SV --> ML
    SV --> DB
    OSM --> OSRM
    GC --> NOM
```

## Luồng chính

**So sánh tuyến** (`POST /routes/compare`)
1. `osm/routing/candidate_routes.py` lấy tối đa 3 tuyến OSRM (`alternatives`) và thêm tuyến đi
   qua điểm trung gian; bỏ tuyến trùng nhau quá nhiều.
2. `eta_model/inference/route_eta_model.py` dự báo ETA từng tuyến:
   ETA = thời gian OSRM × tỉ lệ kẹt xe do Random Forest dự báo theo giờ khởi hành.
3. `backend/src/route_selector.py` chọn tuyến có ETA thấp nhất.

**Giao nhiều điểm** (`POST /routes/multistop`): `app/services/multistop_optimizer.py` lấy ma
trận thời gian OSRM rồi thử mọi thứ tự giao (tối đa 5 điểm, 120 cách); chi phí = thời gian
hành trình cộng phạt số giây trễ deadline.
Nút "Tạo chuyến" gọi `POST /trips` để lưu chuyến theo thứ tự đã tối ưu.

**Theo dõi chuyến**
- `POST /gps/ingest`: cập nhật vị trí, đánh dấu điểm đã giao khi xe cách dưới 150 m, tính lại
  ETA đường còn lại (`realtime_eta_service.py`) và rủi ro trễ so với deadline.
- `GET /trips/{id}/replay`: điểm GPS **mô phỏng** dọc đường dự kiến để phát lại trên web.
- `trip_state_service.py` lưu mỗi chuyến dạng JSON trong SQLite (đổi nơi lưu bằng `TRIP_DB_PATH`).

## Chuỗi dự phòng ETA

| Thứ tự | Nguồn (`source` / `eta_source`) | Khi nào dùng |
|---|---|---|
| 1 | ML (`ml_random_forest`; theo dõi chuyến: `ML_ROUTE_ETA`) | Model nạp được và OSRM trả về tuyến |
| 2 | OSRM (`osrm_fallback_not_ml`; theo dõi chuyến: `OSRM_NO_ML`) | Model lỗi hoặc thiếu file `route_eta_model.joblib` |
| 3 | Đường chim bay (`FALLBACK_HAVERSINE`) | Chỉ ở theo dõi chuyến, khi OSRM không trả lời; ETA = khoảng cách thẳng ÷ tốc độ giả định. So sánh tuyến thì báo lỗi vì không có tuyến để vẽ |

## Model và dữ liệu

| Thành phần | Vị trí | Ghi chú |
|---|---|---|
| Model đang dùng | `eta_model/models/route_eta_model.joblib` | Train bằng `eta_model/training/train_route_eta_model.py`; số liệu đánh giá ở `route_eta_model.metrics.json` |
| Đặc trưng | `eta_model/inference/eta_features.py` | Dùng chung cho train và backend |
| Dữ liệu | `data/trips_history.csv` (đã gộp `trips_history`, `tomtom_trips`, `tomtom_live`) | Nhãn ước tính + TomTom dự báo/trực tiếp; xem `docs/data-notes.md` |
| Báo cáo | `scripts/export_report.py`, `scripts/compare_sources.py` | Xuất bảng và hình vào `docs/report/` |

## Mã của từng người và phần trùng lặp

`backend/app/__init__.py` thêm gốc repo và `backend/src` vào `sys.path`; nhờ vậy backend import
được `eta_model.*`, `osm.*` và các module của `backend/src` dù chạy từ thư mục nào. Đây là chỗ duy nhất
trong backend làm việc này (`pytest.ini` cũng khai báo `pythonpath = . src tests` cho test).

`backend/src/` là thuật toán của Người 4, có test riêng. Ba file đang có hai bản:

| File | `backend/src/` | `backend/app/services/` | API dùng bản nào |
|---|---|---|---ch
| `route_selector.py` | `select_route` (chọn tuyến) | `calculate_haversine_distance`, `select_route_with_fallback` | `/routes/compare` dùng bản `src`; `endpoints.py` dùng bản `app` |
| `multistop_optimizer.py` | Bản gốc, cho `trip_tracker`, `reopt_experiment` | Bản đã chỉnh cho API | `/routes/multistop` dùng bản `app` |
| `osrm_client.py` | Giống hệt bản `app` | Giống hệt bản `src` | `/routes/multistop` dùng bản `app` |

Gộp về một bản là việc nên làm sau demo, cần Người 4 và người phụ trách API thống nhất vì hai
bản `route_selector.py` khác nhau về cách xử lý dự phòng.

## API cũ

`POST /routes/predict`, `POST /routes/update-eta` (model `rf_model_pipeline.joblib`, tuần 2) và
`POST /routes/compare-ml` (tuần 3) đã **gỡ bỏ** (audit hệ thống 12/2026, nhóm đã thống nhất): từng
đánh dấu `deprecated`, không còn nơi nào gọi, đã có bản thay thế thật `POST /routes/compare`.

API dưới đây vẫn giữ (đánh dấu `deprecated`, gạch ngang trong `/docs`; frontend không gọi tới):

| API | Thay bằng |
|---|---|
| `POST /gps/track` (stub tuần 3) | `POST /gps/ingest` |

## Chạy và kiểm thử

- Một lệnh: `start.ps1` (Windows) hoặc `start.sh`; OSRM riêng: `osrm/README.md`.
- Test: `cd backend && pytest` (CI chạy test backend và build frontend ở mỗi lần push).
