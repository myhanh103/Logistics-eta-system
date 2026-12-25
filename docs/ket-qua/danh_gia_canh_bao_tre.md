# Đánh giá ETA và cảnh báo trễ hạn trên kịch bản GPS mô phỏng

Dữ liệu: 6 kịch bản, 30 chuyến, 2390 mẫu ping (mỗi 60 giây). Nguồn ETA: {'FALLBACK_HAVERSINE': 2390}.
Lưu ý: GPS là mô phỏng với hình học tổng hợp; giờ tới thật đo từ chính GPS của kịch bản; 'trễ thật' = xe tới điểm giao sau hạn giao. Nếu nguồn ETA không phải ML (ML_ROUTE_ETA) thì kết quả chưa phản ánh mô hình học máy.

## A. Sai số ETA (ETA dự báo − thời gian tới thật, phút)

| Nhóm | Mẫu | MAE | Sai số trung bình (âm = báo sớm) | % sai số ≤ 5 phút |
|---|---|---|---|---|
| Tất cả | 2390 | 3.46 | -2.96 | 81.1 |
| S01_normal | 341 | 1.95 | -1.35 | 96.5 |
| S02_long_stop | 541 | 6.77 | -6.43 | 59.1 |
| S03_traffic_jam | 425 | 2.55 | -1.94 | 86.1 |
| S04_gps_loss | 438 | 2.92 | -2.55 | 82.6 |
| S05_route_deviation | 374 | 2.41 | -1.93 | 88.2 |
| S06_bad_gps | 271 | 2.51 | -1.71 | 85.6 |
| còn 0-5 phút tới điểm kế | 550 | 0.74 | +0.08 | 99.8 |
| còn 5-15 phút tới điểm kế | 1006 | 2.11 | -1.45 | 97.4 |
| còn ≥15 phút tới điểm kế | 834 | 6.88 | -6.78 | 49.2 |

## B. Cảnh báo với hạn giao thật

Số mẫu: 2390; mẫu thuộc điểm giao trễ thật: 453 (19.0%). Nhưng các mẫu của cùng một điểm giao tương quan mạnh: chỉ có **14 điểm giao trễ thật trên 116 điểm**, nên kết quả chỉ mang tính tham khảo; xem phần C để so sánh ổn định hơn.

| Mức cảnh báo coi là 'cảnh báo' | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| late | 335 | 3 | 118 | 1934 | 0.99 | 0.74 | 0.85 |
| late hoặc at_risk | 433 | 38 | 20 | 1899 | 0.92 | 0.96 | 0.94 |

## C. Độ nhạy: hạn = giờ tới thật + k phút (k < 0: thật sự trễ; k > 0: đúng hạn)

Cảnh báo = `late` hoặc `at_risk`. Với k < 0 đo **bỏ sót** (1 − Recall); với k > 0 đo **báo nhầm** (tỉ lệ cảnh báo trong các mẫu thật ra đúng hạn). Hệ thống đặt `at_risk` khi dư địa < 5 phút, nên hạn sát giờ tới thật (k nhỏ dương) bị cảnh báo là do thiết kế, không phải lỗi.

| k (phút) | Mẫu | Tỉ lệ có cảnh báo | Ý nghĩa |
|---|---|---|---|
| -15 | 2390 | 0.98 | Recall = 0.98, bỏ sót 0.02 |
| -10 | 2390 | 0.97 | Recall = 0.97, bỏ sót 0.03 |
| -5 | 2390 | 0.94 | Recall = 0.94, bỏ sót 0.06 |
| -2 | 2390 | 0.88 | Recall = 0.88, bỏ sót 0.12 |
| +2 | 2390 | 0.65 | báo nhầm 0.65 |
| +5 | 2390 | 0.19 | báo nhầm 0.19 |
| +10 | 2390 | 0.00 | báo nhầm 0.00 |
| +15 | 2390 | 0.00 | báo nhầm 0.00 |

Gộp mọi k (nửa trễ, nửa đúng hạn theo cách dựng): Precision **0.82**, Recall **0.94**, F1 **0.87**. Các số này phụ thuộc cách chọn tập k nên dùng để so sánh giữa các phiên bản hệ thống, không phải xác suất ngoài thực tế.

Bỏ sót trễ thật theo khoảng thời gian còn lại tới điểm kế (phần C, k < 0):

| Còn lại (phút) | Mẫu trễ thật | Recall | Bỏ sót |
|---|---|---|---|
| 0-5 | 2200 | 1.00 | 0.00 |
| 5-15 | 4024 | 1.00 | 0.00 |
| ≥15 | 3336 | 0.83 | 0.17 |

Theo kịch bản (phần C, gộp mọi k):

| Kịch bản | Precision | Recall | F1 |
|---|---|---|---|
| S01_normal | 0.80 | 1.00 | 0.89 |
| S02_long_stop | 0.84 | 0.81 | 0.82 |
| S03_traffic_jam | 0.81 | 0.98 | 0.88 |
| S04_gps_loss | 0.83 | 0.97 | 0.89 |
| S05_route_deviation | 0.81 | 0.98 | 0.89 |
| S06_bad_gps | 0.80 | 0.98 | 0.88 |
