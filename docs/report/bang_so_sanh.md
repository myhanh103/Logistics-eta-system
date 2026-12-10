# Kết quả đánh giá model ETA

Model `route_eta_ratio_v1`, train lúc 2026-12-10T16:57:37+00:00, 3642 chuyến: Dự báo TomTom 2016, TomTom trực tiếp 885, Ước tính bản đồ 741.

Mục tiêu đề tài: MAE ≤ 10 phút và ≥ 70% dự báo sai lệch ≤ 10 phút.

> Dữ liệu map_estimate / map_api_forecast là ước tính của bản đồ, không phải thời gian đo thật; chỉ MAE trên nguồn 'measured' phản ánh độ chính xác thực tế.

### Bảng 1. So sánh trên tập test (chia theo thời gian)

| Chỉ số | Baseline (TB theo tuyến) | RF cũ (theo route_id) | RF mới (đang dùng) |
|---|---:|---:|---:|
| MAE (phút) | 4,64 | 1,02 | 1,14 |
| Sai ≤ 10 phút (%) | 87,4 | 99,7 | 100,0 |
| Số chuyến test | 326 | 326 | 326 |

_Tập test: 20% chuyến cuối cùng theo thời gian của từng nguồn; dữ liệu Dữ liệu TomTom Forecast chỉ được sử dụng để huấn luyện. Dữ liệu TomTom Live và Map Estimate được chia theo thời gian để huấn luyện và đánh giá mô hình._

### Bảng 2. MAE (phút) theo nguồn dữ liệu

|  | Baseline (TB theo tuyến) | RF cũ (theo route_id) | RF mới (đang dùng) | Số chuyến |
|---|---:|---:|---:|---:|
| TomTom trực tiếp | 2,77 | 1,05 | 0,92 | 177 |
| Ước tính bản đồ | 6,86 | 0,99 | 1,41 | 149 |

### Bảng 3. MAE (phút) theo khung giờ

|  | Baseline (TB theo tuyến) | RF cũ (theo route_id) | RF mới (đang dùng) | Số chuyến |
|---|---:|---:|---:|---:|
| Sáng sớm (6h) | 2,88 | 0,98 | 1,17 | 6 |
| Cao điểm sáng (7-9h) | 2,46 | 0,43 | 0,47 | 54 |
| Trưa (10-14h) | 3,25 | 0,74 | 0,78 | 98 |
| Cao điểm chiều (15-19h) | 7,05 | 1,72 | 1,81 | 105 |
| Tối (20-23h) | 4,91 | 0,85 | 1,22 | 57 |
| Đêm (0-5h) | 3,64 | 0,20 | 0,76 | 6 |

### Bảng 4. MAE (phút) khi gặp tuyến chưa từng thấy

|  | Baseline (TB theo tuyến) | RF cũ (theo route_id) | RF mới (đang dùng) | Số chuyến |
|---|---:|---:|---:|---:|
| Tuyến R1 | 2,65 | 6,88 | 7,93 | 542 |
| Tuyến R2 | 5,08 | 3,15 | 3,25 | 542 |
| Tuyến R3 | 6,90 | 4,99 | 6,58 | 542 |

_Mỗi dòng: bỏ tuyến đó khỏi dữ liệu train rồi dự báo tuyến đó._

### Bảng 5. Thời gian phản hồi API (mili giây)

| API | Thành công | Trung bình | p50 | p95 | Lớn nhất |
|---|---:|---:|---:|---:|---:|
| GET /health | 50/50 | 3 | 3 | 5 | 5 |
| GET /traffic/summary | 50/50 | 46 | 47 | 76 | 88 |
| POST /routes/compare (OSRM + ML) | 50/50 | 222 | 200 | 402 | 424 |
| GET /model/metrics | 50/50 | 4 | 3 | 5 | 5 |

_Đo lúc 2026-12-11T00:09:08, 50 lần mỗi API, máy chủ http://127.0.0.1:8000._

### Hình

![hinh1_mae.png](hinh1_mae.png)
![hinh2_sai_duoi_10.png](hinh2_sai_duoi_10.png)
![hinh3_khung_gio.png](hinh3_khung_gio.png)
![hinh4_tuyen_chua_thay.png](hinh4_tuyen_chua_thay.png)
![hinh5_phan_hoi_api.png](hinh5_phan_hoi_api.png)
