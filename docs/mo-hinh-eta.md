# Mô hình dự báo ETA

## 1. Phát biểu bài toán

Dịch vụ định tuyến cho thời gian di chuyển trong điều kiện thông thoáng. Mô hình học hệ số giữa thời gian thực tế và thời gian tham chiếu đó:

```
ETA = T_osrm × r(x)
x   = (quãng đường, tốc độ tham chiếu, giờ, thứ, cuối tuần, cao điểm)
```

Hệ số được chặn trong khoảng ghi kèm tệp mô hình, hiện từ 0,896 đến 7,171; khoảng 0,5–8 chỉ dùng khi tệp mô hình không ghi. ETA tới điểm cuối không được nhỏ hơn ETA tới điểm kế cộng thời gian OSRM của phần đường còn lại, nhờ đó điểm sau không thể có giờ tới sớm hơn điểm trước. Mô hình không dùng mã tuyến, do đó áp dụng được cho tuyến bất kỳ mà OSRM trả về. ETA tới điểm thứ *n* cộng thêm thời gian giao tại các điểm trước nó.

## 2. Phương pháp đánh giá

- **Chia theo thời gian.** Tập kiểm tra là 20% chuyến cuối của từng nguồn. Trộn ngẫu nhiên sẽ làm lộ thông tin giữa các chuyến gần nhau.
- **Loại hẳn một tuyến.** Mỗi tuyến lần lượt bị loại khỏi dữ liệu huấn luyện rồi được dự báo, để ước lượng khả năng khái quát.
- **Đúng điều kiện vận hành.** Quãng đường khi huấn luyện lấy từ OSRM, giống khi suy luận.

## 3. Kết quả

9.969 chuyến, đơn vị phút, nguồn `eta_model/models/route_eta_model.metrics.json`.

| Phép kiểm tra | Trung bình theo tuyến | Rừng ngẫu nhiên theo mã tuyến | Mô hình đang dùng |
|---|---:|---:|---:|
| Chia theo thời gian, n = 1.591 | 3,23 | 2,30 | **1,67** |
| Sai lệch không quá 10 phút | 96,7% | 97,0% | 98,9% |

Trên tuyến chưa từng thấy, sai số trung bình của mô hình dao động từ 1,07 phút (R8) đến 11,46 phút (R10). Bảng đầy đủ nằm trong [Bảng so sánh](ket-qua/bang_so_sanh.md).

## 4. Diễn giải

1. Các con số trên đo độ khớp với ước tính của bản đồ. Không có chuyến đo thật nên không thể kết luận về độ chính xác ngoài đường.
2. Mô hình tốt trên tuyến đã học và kém ổn định trên tuyến lạ. Cả hai kết quả phải được trình bày cùng nhau.
3. Trên cùng ba tuyến ban đầu và trong điều kiện vận hành, chuyển sang quãng đường OSRM giảm sai số từ 4,59 xuống 2,50 phút. Đổi lại, sai số so với TomTom trực tiếp tăng từ 1,80 lên 2,51 phút, vì nhãn nhập tay cao hơn TomTom.
4. Mô hình học từ dữ liệu ô tô. Độ phù hợp với xe máy chưa được kiểm chứng.

## 5. So sánh thuật toán

Đo trên 3.642 chuyến của ba tuyến ban đầu, cùng cách chia. Đây là phép so sánh tương đối giữa các thuật toán, không so trực tiếp với bảng ở mục 3.

| Thuật toán | Sai số trung bình (phút) |
|---|---:|
| Rừng ngẫu nhiên | 1,14 |
| Tăng cường độ dốc | 1,17–1,28 |
| Cây ngẫu nhiên cực trị | 1,18 |
| Mạng nơ-ron hai lớp 32 nút | 1,97 |
| Hồi quy tuyến tính Ridge | 3,34 |
| Hệ số trung vị | 6,38 |

Sáu đặc trưng và vài nghìn dòng không đủ để học sâu phát huy ưu thế. Giới hạn hiện tại nằm ở dữ liệu, không nằm ở thuật toán. Tái lập bằng `python scripts/compare_eta_models.py`.

## 6. Dự phòng

| Tình huống | Cách tính | Mức tin cậy |
|---|---|---|
| Mô hình lỗi hoặc thiếu | Thời gian OSRM | Trung bình |
| OSRM không phản hồi | Khoảng cách chim bay chia tốc độ ước lượng, trộn dần với nhịp chạy đã quan sát | Thấp |

Tốc độ ban đầu là 25 km/h với hệ số đường vòng 1,3, sau đó hiệu chỉnh theo quãng đường xe đã chạy. Giao diện nêu rõ khi ETA là ước tính dự phòng.

## 7. Cảnh báo trễ

Quy tắc mặc định so thời gian dự phòng với ngưỡng 5 phút. Trên 30 chuyến GPS mô phỏng ở chế độ dự phòng, độ phủ đạt 0,96 và độ chính xác đạt 0,92 khi tính cả hai mức cảnh báo. Mẫu chỉ có 14 điểm giao trễ trong 116 điểm nên kết quả mang tính tham khảo.

Phương án thay thế là hồi quy phân vị, xét cả độ bất định của dự báo. Trên cùng dữ liệu, tỉ lệ phát hiện trễ tăng từ 0,896 lên 0,933 và tỉ lệ báo nhầm giảm từ 0,293 xuống 0,200. Phương án này tắt mặc định vì chưa được kiểm chứng trên dữ liệu thật; bật bằng `EXT_RISK_MODEL=1` sau khi chạy `python scripts/train_risk_model.py --offline`.

Báo cáo chi tiết: [Cảnh báo trễ](ket-qua/danh_gia_canh_bao_tre.md), [Mô hình rủi ro](ket-qua/danh_gia_mo_hinh_rui_ro.md).

## 8. Quy trình huấn luyện lại

1. Bảo đảm truy cập được OSRM, đặt `OSRM_BASE_URL`.
2. Sao lưu hai tệp `route_eta_model.*` trong `eta_model/models/`.
3. Chạy `python eta_model/training/train_route_eta_model.py`.
4. So bảng sai số mới với bảng cũ, đặc biệt ở tuyến chưa thấy và nguồn đo thật.
5. Máy chủ tự nạp mô hình mới. Nếu kết quả kém hơn, chép lại bản sao lưu.

Bộ `route_eta_model_3_tuyen.*` là mô hình của ba tuyến ban đầu, giữ để đối chiếu. `rf_model_pipeline.joblib` là mô hình theo mã tuyến, không còn được nạp.
