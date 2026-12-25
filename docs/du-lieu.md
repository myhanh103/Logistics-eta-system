# Dữ liệu

## 1. Nguyên tắc

Nội dung gốc trong `data/` và `gps_data/` không được sửa hoặc xóa. Mọi biến đổi tạo ra tệp mới. Mỗi dòng dữ liệu phải truy được về nguồn qua các cột `data_source`, `label_type` và `is_simulated`.

## 2. Danh mục

| Tệp | Số dòng | Bản chất |
|---|---:|---|
| `data/trips_history.csv` | 3.642 | Ước tính bản đồ: 2.016 dự báo TomTom, 885 TomTom trực tiếp, 741 nhập tay |
| `data/trips_13_routes.csv` | 6.327 | Ước tính bản đồ cho các tuyến bổ sung |
| `data/tomtom_trips.csv` | 2.016 | Dự báo thời gian của TomTom |
| `data/tomtom_live.csv` | 885 | TomTom tại thời điểm hỏi |
| `data/traffic_observations.csv` | 3.705 | Tốc độ theo giờ; mức đoạn đường là mô phỏng |
| `data/road_segments.csv` | 12 | Đoạn đường, tọa độ xấp xỉ |
| `gps_data/simulated/` | – | GPS mô phỏng, gồm sáu kịch bản |
| `data/measured/` | 0 | Nơi đặt chuyến đo thật |

`data/pipeline/` chứa quy trình chuẩn hóa và kết quả gốc; các tệp trong `output/` có mã kiểm tra toàn vẹn trong `dataset_manifest.json`.

## 3. Đánh giá chất lượng

1. **Không có nhãn đo thật.** Trong `trips_history.csv`, `actual_travel_time` bằng `est_time_min` ở toàn bộ 3.642 dòng. Tên cột gợi ý thời gian thật nhưng giá trị là ước tính. Báo cáo phải dùng cụm "nhãn của nhà cung cấp bản đồ".
2. **Quãng đường nhập tay sai lệch.** Tuyến R3 dài 3,94 km theo OSRM nhưng được ghi 4,9–7,6 km. Mô hình vì vậy dùng quãng đường OSRM cho cả huấn luyện và suy luận.
3. **Hai nguồn nhãn mâu thuẫn.** Số nhập tay cao hơn TomTom trung bình 1,47 lần ở R1, 1,28 lần ở R2 và 2,8 lần ở R3. Chỉ chuyến đo thật mới xác định được nguồn nào đúng.
4. **Tuyến R12 bị loại** vì quãng đường ghi nhận ngắn hơn đường chim bay.
5. **Từ điển dữ liệu chưa khớp.** `data_dictionary.xlsx` có 6 cột không tồn tại trong tệp và thiếu 27 trong 41 cột thực có.
6. **Đường dẫn cũ trong `gps_data/scripts`.** Hai tập lệnh đọc `gps_data/processed/traffic_observations.csv`, trong khi tệp nằm ở `data/`. Khi cần chạy lại, sao chép tệp vào vị trí đó.
7. **Năm điểm giao mô phỏng nằm trên mặt sông** (ORD017, ORD053, ORD058, ORD065, ORD076). Dữ liệu được giữ nguyên; đơn mới được kiểm tọa độ khi tạo.

## 4. Đo chuyến thật

### 4.1. Cỡ mẫu

Cần 30–60 chuyến xe máy. Với giả định độ lệch chuẩn 5 phút, sai số trung bình ước lượng được với khoảng tin cậy khoảng ±1,8 phút ở 30 chuyến và ±1,3 phút ở 60 chuyến.

| Khung giờ | Số chuyến tối thiểu |
|---|---:|
| Cao điểm sáng, 7:00–9:00 | 10 |
| Giữa ngày, 10:00–15:00 | 5 |
| Cao điểm chiều, 16:30–19:00 | 10 |
| Tối, 20:00–22:00 | 5 |

Chia đều cho R1, R2, R3 và rải ra nhiều ngày. Giữ lại cả chuyến gặp mưa hoặc kẹt xe; loại bỏ chúng sẽ tạo kết quả tốt giả.

### 4.2. Cách ghi

| Cách | Trình tự |
|---|---|
| Ứng dụng ghi GPS (khuyến nghị) | Bật trước khi đi, tắt sau khi tới, xuất GPX, đặt tên dạng `R1_20261224_0730.gpx`, chép vào `data/measured/gps_logs/` |
| Chính hệ thống này | Tạo tuyến một đơn, giữ màn hình sáng suốt chuyến, tải vết GPX ở mục Lịch sử ETA |
| Ghi tay | Điền theo `data/measured/manual_trips_template.csv` |

### 4.3. Xử lý

```bash
python data/scripts/build_measured_trips.py
python eta_model/training/train_route_eta_model.py
```

Phải tính sai số của mô hình hiện tại trên các chuyến đo trước khi dùng chính chúng để huấn luyện. Luôn báo kèm số chuyến.

Vết GPS là dữ liệu cá nhân. Chỉ đo người đã đồng ý, không đưa lên kho mã tệp có điểm đầu hoặc điểm cuối là nhà riêng. Người lái không thao tác điện thoại khi đang chạy.

## 5. Thu thập từ TomTom

`python data/scripts/collect_tomtom.py --live` hỏi thời gian hiện tại của các tuyến. Khóa truy cập đọc từ biến môi trường `TOMTOM_API_KEY` và không được lưu vào kho mã. Mỗi lần chạy dùng ba yêu cầu; chạy 15 phút một lần tương đương 288 yêu cầu mỗi ngày. Tập lệnh có khóa chống chạy chồng và bỏ qua tuyến vừa lấy trong 10 phút.

Trước khi thu thập thêm hoặc công bố dữ liệu này, cần xác nhận điều khoản của TomTom về lưu trữ và huấn luyện mô hình.

## 6. Dữ liệu địa lý

| Tệp trong `backend/logistics/features/places/data/` | Nội dung | Nguồn, giấy phép |
|---|---|---|
| `vn_geo_quality.sqlite` | Mặt nước, ranh giới phường xã TP.HCM, ranh giới tỉnh | OpenStreetMap (ODbL); ranh giới 2025: thanglequoc (MIT), HuyChuong (CC BY 4.0); đóng gói bởi OpenGIS Việt Nam |
| `hcm_wards_2025.json` | 168 phường, xã, đặc khu của TP.HCM và 441 tên trước sắp xếp | Gói `vietnamadminunits` 1.0.4 (MIT) |

Dựng lại bằng `scripts/extract_map_layers.py` và `scripts/build_ward_map.py`. Tệp thứ nhất là cơ sở dữ liệu phái sinh từ OpenStreetMap nên phải giữ ghi công khi phân phối.
