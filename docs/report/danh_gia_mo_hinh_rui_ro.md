# Thử nghiệm cảnh báo trễ bằng hồi quy phân vị

Tách tập theo: trip. Mẫu: 2390 lần nhận GPS từ 30 chuyến mô phỏng (S01_normal, S02_long_stop, S03_traffic_jam, S04_gps_loss, S05_route_deviation, S06_bad_gps). Đường ETA: dự phòng (OSRM tắt).

## A. Sai số ETA điểm (phút, đánh giá chéo theo chuyến)

| Cách dự báo | MAE |
|---|---|
| ETA hiện tại | 3.46 |
| Hồi quy phân vị q0.5 | 2.06 |

Phân vị q0.85: tỷ lệ thời gian đến thực tế ≤ dự báo = 0.811 (mục tiêu 0.85).

## B. Cảnh báo với hạn thay đổi (hạn = giờ tới thật + k phút; k<0: thật sự trễ)

Cảnh báo cố định: slack < 5 phút. Cảnh báo ML: giờ đến ở phân vị cao vượt hạn (slack_q = k + actual − q_hi < 0).

| k (phút) | Thật sự trễ | Cố định: tỷ lệ báo | ML: tỷ lệ báo |
|---|---|---|---|
| -5 | có | 0.939 | 0.959 |
| -3 | có | 0.904 | 0.939 |
| -1 | có | 0.846 | 0.900 |
| +1 | không | 0.739 | 0.554 |
| +3 | không | 0.537 | 0.268 |
| +5 | không | 0.188 | 0.121 |
| +10 | không | 0.002 | 0.039 |
| +15 | không | 0.000 | 0.016 |

Gộp: phát hiện trễ (recall) cố định 0.896 so với ML 0.933; báo nhầm (k≥0) cố định 0.293 so với ML 0.200.

Cùng mức báo nhầm (0.195): ngưỡng cố định phải đặt 3.5 phút mới đạt recall 0.853; ML đạt 0.933.

Lưu ý: dữ liệu là mô phỏng, ETA ở chế độ dự phòng; chưa phải dữ liệu đo thật.
