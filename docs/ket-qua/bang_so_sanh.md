# Kết quả đánh giá model ETA

Model `route_eta_ratio_v2`, train lúc 2026-12-22T14:10:25+00:00, 9969 chuyến: Ước tính bản đồ 7068, Dự báo TomTom 2016, TomTom trực tiếp 885.

Mục tiêu đề tài: MAE ≤ 10 phút và ≥ 70% dự báo sai lệch ≤ 10 phút.

> Dữ liệu map_estimate / map_api_forecast là ước tính của bản đồ, không phải thời gian đo thật; chỉ MAE trên nguồn 'measured' phản ánh độ chính xác thực tế.

### Bảng 1. So sánh trên tập test (chia theo thời gian)

| Chỉ số | Baseline (TB theo tuyến) | RF cũ (theo route_id) | RF mới (đang dùng) |
|---|---:|---:|---:|
| MAE (phút) | 3,23 | 2,30 | 1,67 |
| Sai ≤ 10 phút (%) | 96,7 | 97,0 | 98,9 |
| Số chuyến test | 1591 | 1591 | 1591 |

_Tập test: 20% chuyến cuối cùng theo thời gian của từng nguồn; dữ liệu TomTom chỉ dùng để train._

### Bảng 2. MAE (phút) theo nguồn dữ liệu

|  | Baseline (TB theo tuyến) | RF cũ (theo route_id) | RF mới (đang dùng) | Số chuyến |
|---|---:|---:|---:|---:|
| TomTom trực tiếp | 3,25 | 3,91 | 2,49 | 177 |
| Ước tính bản đồ | 3,23 | 2,09 | 1,57 | 1414 |

### Bảng 3. MAE (phút) theo khung giờ

|  | Baseline (TB theo tuyến) | RF cũ (theo route_id) | RF mới (đang dùng) | Số chuyến |
|---|---:|---:|---:|---:|
| Sáng sớm (6h) | 2,38 | 1,38 | 1,17 | 72 |
| Cao điểm sáng (7-9h) | 2,74 | 2,62 | 2,05 | 252 |
| Trưa (10-14h) | 2,38 | 1,86 | 1,28 | 420 |
| Cao điểm chiều (15-19h) | 4,82 | 3,03 | 2,27 | 420 |
| Tối (20-23h) | 2,85 | 2,07 | 1,38 | 355 |
| Đêm (0-5h) | 3,30 | 1,46 | 1,05 | 72 |

### Bảng 4. MAE (phút) khi gặp tuyến chưa từng thấy

|  | Baseline (TB theo tuyến) | RF cũ (theo route_id) | RF mới (đang dùng) | Số chuyến |
|---|---:|---:|---:|---:|
| Tuyến R1 | 9,77 | 2,09 | 1,96 | 884 |
| Tuyến R10 | 4,03 | 7,62 | 11,46 | 589 |
| Tuyến R11 | 2,50 | 1,41 | 2,77 | 589 |
| Tuyến R13 | 36,21 | 25,03 | 9,23 | 589 |
| Tuyến R2 | 7,33 | 3,52 | 5,27 | 884 |
| Tuyến R3 | 8,25 | 5,94 | 5,13 | 884 |
| Tuyến R4 | 7,06 | 2,15 | 1,80 | 589 |
| Tuyến R5 | 2,75 | 6,74 | 3,16 | 589 |
| Tuyến R6 | 7,01 | 3,68 | 3,12 | 589 |
| Tuyến R7 | 11,97 | 7,96 | 5,84 | 589 |
| Tuyến R8 | 3,16 | 1,74 | 1,07 | 589 |
| Tuyến R9 | 17,68 | 4,97 | 7,63 | 589 |

_Mỗi dòng: bỏ tuyến đó khỏi dữ liệu train rồi dự báo tuyến đó._

### Hình

![hinh1_mae.png](hinh1_mae.png)
![hinh2_sai_duoi_10.png](hinh2_sai_duoi_10.png)
![hinh3_khung_gio.png](hinh3_khung_gio.png)
![hinh4_tuyen_chua_thay.png](hinh4_tuyen_chua_thay.png)
