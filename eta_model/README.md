# 🚚 Smart Logistics - ML Travel Time Prediction (ETA)

Mô hình Machine Learning dự báo thời gian di chuyển (Travel Time / ETA) hỗ trợ lựa chọn tuyến đường giao hàng trên một số hành lang giao thông tại TP.HCM.

---

## 📌 Tổng quan Tuần 02
- **Tác giả:** Nguyễn Quỳnh Phiếu
- **Nhiệm vụ:** Tiền xử lý dữ liệu, xây dựng Baseline Model, huấn luyện Random Forest Regressor và đóng gói Pipeline (`.joblib`).
- **Dữ liệu huấn luyện:** `trips_features.csv`

---

## 📊 Kết quả Huấn luyện & Đánh giá Model

| Chỉ số đánh giá | Baseline Model | Random Forest Regressor | Đánh giá |
| :--- | :--- | :--- | :--- |
| **MAE (Sai số trung bình)** | **5.63 phút** | **2.99 phút** | Giảm 46.89% sai số |
| **Tỷ lệ sai số $\le 10$ phút** | **90.9%** | **100.0%** | Đạt mục tiêu đồ án |
| **Độ phù hợp $R^2$ Score** | *N/A* | **0.836** | Giải thích tốt 83.6% dữ liệu |

---

---

## 🛣️ Model ETA cho website (tuần 4): `route_eta_model.joblib`

Model mới được backend dùng trong `POST /api/v1/routes/compare` để dự báo ETA cho **mọi tuyến OSRM trả về**.

**Vì sao cần model mới:** model `rf_model_pipeline.joblib` học theo `route_id` (R1/R2/R3). Tuyến OSRM trên website có id R01, R02… nên model cũ coi như không biết tuyến, và mọi tuyến dài hơn 7.5 km ra cùng một ETA.

**Cách hoạt động**
- Model học **hệ số kẹt xe** = thời gian thực tế / thời gian tham chiếu (thời gian OSRM của tuyến).
- Đặc trưng: `distance_km, ref_speed_kmh, time_of_day_h, day_of_week, is_weekend, is_peak`. Không dùng `route_id`.
- ETA dự báo = thời gian OSRM của tuyến × hệ số kẹt xe. Hai tuyến khác nhau ra ETA khác nhau vì thời gian OSRM, quãng đường và tốc độ tham chiếu khác nhau.
- Code: `ml/inference/eta_features.py` (đặc trưng dùng chung cho train và backend), `ml/inference/route_eta_model.py` (dự báo), `ml/training/train_route_eta_model.py` (huấn luyện + đánh giá).

**Huấn luyện lại** (từ thư mục gốc repo, máy có mạng để lấy thời gian OSRM):
```bash
python ml/training/train_route_eta_model.py
```
Script tự dùng `data/trips_history.csv`, `data/tomtom_trips.csv` và `data/measured_trips.csv` nếu có. Kết quả: `ml/models/route_eta_model.joblib` và báo cáo `ml/models/route_eta_model.metrics.json`. Backend tự nạp lại model mới, không cần khởi động lại.

**Kết quả hiện tại** (train ngày 2026-11-28, 741 chuyến, MAE tính bằng phút)

| Kiểm tra | Baseline (TB theo tuyến) | RF cũ (route_id) | RF mới |
| :--- | :---: | :---: | :---: |
| Tập test chia theo thời gian | 2.72 | 0.94 | 1.14 |
| Tuyến R1 (chưa thấy khi train) | 4.46 | 4.23 | **1.43** |
| Tuyến R2 (chưa thấy khi train) | 2.88 | 3.05 | **2.67** |
| Tuyến R3 (chưa thấy khi train) | 6.37 | 5.88 | **2.9** |

**Giới hạn cần ghi trong báo cáo**
- Thời gian tham chiếu hiện là **xấp xỉ** (`route_p05_approx`) vì lúc train không gọi được OSRM. Chạy lại lệnh trên ở máy có mạng để dùng thời gian OSRM thật.
- Nhãn `map_estimate` / `map_api_forecast` là ước tính của bản đồ, không phải thời gian đo thật. Chỉ MAE trên nguồn `measured` mới phản ánh độ chính xác thực tế.

---

## 📁 Cấu trúc Thư mục

```text
DATT_Smartlogistics/
├── trips_features.csv         # Dữ liệu chuyến đi thực tế & mô phỏng
├── baseline.py                # Script chạy mô hình Baseline
├── train_pipeline.py          # Script huấn luyện ML & đóng gói Pipeline
├── rf_model_pipeline.joblib   # Model Pipeline đã đóng gói cho Backend
└── .gitignore                 # File cấu hình bỏ qua thư mục rác Git