# Dữ liệu đo thật (`label_type = measured`)

Đây là dữ liệu duy nhất được dùng để nói về **độ chính xác thực tế** trong báo cáo.
Dữ liệu `map_estimate` / `map_api_forecast` chỉ là ước tính của bản đồ.

Mục tiêu: **30-60 chuyến**, rải đều các khung giờ (sáng sớm, cao điểm sáng, trưa,
cao điểm chiều, tối), ưu tiên 3 tuyến R1-R3; có thêm cặp điểm khác càng tốt
(model không cần route_id).

## Cách thu (chọn cách phù hợp)

| Cách | Ưu điểm | Lưu ý |
|---|---|---|
| **Xe máy của thành viên + app ghi GPS** (GPS Logger, Geo Tracker, Strava) | Chính xác nhất, có vết đường đi, gần với xe giao hàng ở TP.HCM | Đi bình thường, không dừng giữa đường; bật app trước khi xuất phát |
| **Xe ôm công nghệ** (GrabBike, Be, Xanh SM Bike) | Không cần tự lái; lịch sử chuyến có giờ đón/trả | Chọn điểm đón/trả trùng điểm đầu-cuối tuyến; ghi giờ đón và giờ trả vào file ghi tay; mất phí |
| **Nhờ shipper / người quen đi ngang tuyến** bật app GPS | Có dữ liệu ở nhiều giờ mà nhóm không đi được | Cần họ đồng ý; trừ thời gian dừng giao hàng (chỉ lấy đoạn chạy) |
| **Xe buýt** | Rẻ | **Không khuyến nghị làm nhãn**: tuyến buýt khác tuyến giao hàng, có thời gian dừng trạm. Nếu dùng, ghi `vehicle=bus` để tách riêng khi phân tích |

Không thêm dữ liệu mô phỏng vào đây (đề tài yêu cầu không dùng mô phỏng làm bằng chứng
về độ chính xác thực tế).

## Ghi lại chuyến đi

**Cách A - file GPS**: chép file `.gpx` hoặc `.csv` của app vào `data/measured/gps_logs/`,
mỗi file một chuyến. Script tự cắt phần đứng yên đầu/cuối và tính quãng đường.

**Cách B - ghi tay**: sao chép `manual_trips_template.csv` thành `manual_trips.csv`,
mỗi chuyến một dòng:

| Cột | Ý nghĩa |
|---|---|
| `date`, `departure_time`, `arrival_time` | Ngày (YYYY-MM-DD), giờ bắt đầu chạy và giờ tới nơi (HH:MM hoặc HH:MM:SS) |
| `origin_lat/lon`, `dest_lat/lon` | Tọa độ điểm đi/đến (lấy từ Google Maps: nhấn giữ lên bản đồ) |
| `route_id` | R1/R2/R3/ODxx nếu đúng tuyến đó; bỏ trống thì script tự gán theo tọa độ |
| `distance_km` | Quãng đường thực đi (nếu biết), bỏ trống thì ước lượng |
| `vehicle` | motorbike / car / bus |
| `method` | phone_gps / grabbike_receipt / manual_stopwatch... |

## Tạo file cho model

```bash
python data/scripts/build_measured_trips.py      # -> data/measured_trips.csv
python eta_model/training/train_route_eta_model.py      # tự dùng file trên, in MAE nguồn "measured"
```

Trang "Đánh giá mô hình" trên website sẽ hiện thêm dòng **Đo thật (measured)**.
