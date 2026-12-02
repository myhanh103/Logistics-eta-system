# Kết quả đánh giá model ETA

Model `route_eta_ratio_v1`, train lúc 2026-12-01T15:23:42+00:00, 2757 chuyến: Dự báo TomTom 2016, Ước tính bản đồ 741.

Mục tiêu đề tài: MAE ≤ 10 phút và ≥ 70% dự báo sai lệch ≤ 10 phút.

> Dữ liệu map_estimate / map_api_forecast là ước tính của bản đồ, không phải thời gian đo thật; chỉ MAE trên nguồn 'measured' phản ánh độ chính xác thực tế.

### Bảng 1. So sánh trên tập test (chia theo thời gian)

| Chỉ số | Baseline (TB theo tuyến) | RF cũ (theo route_id) | RF mới (đang dùng) |
|---|---:|---:|---:|
| MAE (phút) | 6,60 | 0,95 | 1,35 |
| Sai ≤ 10 phút (%) | 78,5 | 99,3 | 100,0 |
| Số chuyến test | 149 | 149 | 149 |

_Tập test: 20% chuyến cuối cùng theo thời gian của từng nguồn; dữ liệu TomTom chỉ dùng để train._

### Bảng 2. MAE (phút) theo nguồn dữ liệu

|  | Baseline (TB theo tuyến) | RF cũ (theo route_id) | RF mới (đang dùng) | Số chuyến |
|---|---:|---:|---:|---:|
| Ước tính bản đồ | 6,60 | 0,95 | 1,35 | 149 |

### Bảng 3. MAE (phút) theo khung giờ

|  | Baseline (TB theo tuyến) | RF cũ (theo route_id) | RF mới (đang dùng) | Số chuyến |
|---|---:|---:|---:|---:|
| Sáng sớm (6h) | 2,70 | 0,98 | 1,22 | 6 |
| Cao điểm sáng (7-9h) | 4,38 | 0,52 | 0,87 | 18 |
| Trưa (10-14h) | 4,60 | 0,91 | 0,88 | 38 |
| Cao điểm chiều (15-19h) | 10,31 | 1,30 | 1,81 | 45 |
| Tối (20-23h) | 6,38 | 0,91 | 1,63 | 36 |
| Đêm (0-5h) | 3,38 | 0,20 | 0,86 | 6 |

### Bảng 4. MAE (phút) khi gặp tuyến chưa từng thấy

|  | Baseline (TB theo tuyến) | RF cũ (theo route_id) | RF mới (đang dùng) | Số chuyến |
|---|---:|---:|---:|---:|
| Tuyến R1 | 2,85 | 4,02 | 7,09 | 247 |
| Tuyến R2 | 5,08 | 3,42 | 2,39 | 247 |
| Tuyến R3 | 9,71 | 5,93 | 6,42 | 247 |

_Mỗi dòng: bỏ tuyến đó khỏi dữ liệu train rồi dự báo tuyến đó._

### Hình

![hinh1_mae.png](hinh1_mae.png)
![hinh2_sai_duoi_10.png](hinh2_sai_duoi_10.png)
![hinh3_khung_gio.png](hinh3_khung_gio.png)
![hinh4_tuyen_chua_thay.png](hinh4_tuyen_chua_thay.png)
