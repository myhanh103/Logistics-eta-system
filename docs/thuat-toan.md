# Thuật toán

## 1. Tổng quan

| Bài toán | Phương pháp | Mã nguồn |
|---|---|---|
| Đường đi giữa hai điểm | OSRM, phân hoạch đa mức | `routing/route_service.py` |
| Chọn tuyến | Xếp hạng theo ETA dự báo | `routing/route_selector.py` |
| Thứ tự tối đa 5 điểm | Vét cạn | `routing/multistop_optimizer.py` |
| Thứ tự 6–20 điểm | Có hạn giao: chèn regret-2 và cải thiện; không hạn: láng giềng gần nhất và 2-opt | `dispatch/heuristic.py` |
| Chia đơn cho đội xe | Chèn regret-2 và tìm kiếm lân cận lớn | `dispatch/dispatch_planner.py` |
| Gán một đơn tức thời | Cực tiểu điểm chi phí | `dispatch/instant_service.py` |
| Chuyển đơn khi xe hỏng | Chèn với chi phí tăng thêm nhỏ nhất | `dispatch/rescue_service.py` |
| Đổi thứ tự khi đang chạy | Tối ưu lại theo sự kiện | `delivery_routes/reopt_service.py` |

Đường dẫn tính từ `backend/logistics/features/`.

## 2. Chia đơn cho đội xe

Bài toán định tuyến xe có tải trọng, khung giờ, khu vực cấm và giờ làm.

```
cực tiểu   Σ thời gian chạy + 3·Σ trễ + 0,5·Σ đợi + 100.000·Σ đơn bỏ lại
ràng buộc  tải trọng, khu vực cấm, về kho trước khi hết giờ làm,
           số điểm mỗi xe ≤ mức chia đều + 2
```

Đơn gấp bị bỏ lại chịu hệ số phạt gấp 1,5 lần.

```
S ← chèn_regret2(mọi đơn);  tốt_nhất ← S
lặp tới khi hết 2 giây hoặc 300 vòng không cải thiện:
    gỡ 2..12 đơn (60% theo cụm, 40% ngẫu nhiên)
    S' ← chèn_regret2(đơn vừa gỡ và đơn chưa xếp)
    nhận S' nếu rẻ hơn, hoặc với xác suất e^(−Δ/T)
    cập nhật tốt_nhất
```

Chèn regret-2 ưu tiên đơn chịu thiệt nhiều nhất nếu phải xếp sau. Kết quả luôn được so với cách chia theo góc quanh kho và lấy phương án rẻ hơn, nhờ đó không bao giờ kém phương án cơ sở. Đơn vượt sức chở một lượt được xếp thành tối đa ba lượt.

## 3. Sắp thứ tự trong một tuyến

Vét cạn 120 hoán vị cho nghiệm tối ưu với tối đa 5 điểm, theo thứ tự ưu tiên: ít đơn trễ, ít tổng thời gian trễ, ít thời gian chạy. Từ 6 điểm trở lên, khi có ít nhất một đơn mang hạn giao hoặc giờ hẹn nhận, thứ tự được sắp bằng bộ giải của phần chia đơn, có tính trễ vào chi phí. Trên tuyến tổng hợp 8 điểm, 60% đơn có hạn, cách này để trễ trung bình 0,57 đơn mỗi tuyến, bằng vét cạn; cách không xét hạn để trễ 1,47 đơn. Khi tối ưu lại lúc đang chạy, điểm kế tiếp được giữ nguyên và phần còn lại áp dụng cùng quy tắc. Khi không đơn nào có hạn thì dùng láng giềng gần nhất rồi cải thiện 2-opt; độ lệch so với tối ưu trung bình 0,9–2,3%, xấu nhất 11%, đo ở 6–12 điểm.

## 4. Gán một đơn tức thời

```
điểm = giây chờ tới lúc lấy hàng + 3 × giây làm trễ khách khác
```

Ứng viên là shipper rảnh và tối đa 5 xe đang chạy ở gần. Người không đủ điều kiện bị loại trước khi chấm điểm, để điều kiện bắt buộc không bị bù trừ bởi điểm số. Khi bằng điểm, người ít việc hơn trong ngày được chọn. Hàm này ưu tiên thời gian tới, không ưu tiên khoảng cách.

## 5. Tối ưu lại khi đang chạy

Kích hoạt khi có đơn trễ, sắp trễ, xe lệch tuyến quá 400 m, có đơn mới hoặc xe hỏng. Hai lần tính cách nhau ít nhất 300 giây. Điểm kế tiếp được giữ nguyên vì xe đã hướng tới đó. Đề xuất chỉ được tạo khi lợi ích vượt 60 giây.

## 6. Xử lý GPS

| Phép xử lý | Quy tắc |
|---|---|
| Lọc điểm nhảy | Bỏ (0, 0) và điểm có tốc độ suy ra trên 130 km/h sau khi trừ sai số; ba điểm liên tiếp nhất quán thì tin vị trí mới |
| Nhận diện tới điểm | Đoạn nối hai điểm GPS liên tiếp cắt bán kính 150 m |
| Phân định điểm gần nhau | Không ghi nhận điểm sau khi xe còn gần điểm trước hơn; điểm cách nhau không quá 30 m được ghi nhận cùng lúc |

Trên dữ liệu mô phỏng có đáp án, hai phép đầu và cuối giảm số lần ghi nhận tới sớm từ 9 xuống 4 trên 116 điểm, không bỏ sót điểm nào.

## 7. Kết quả thực nghiệm

Dữ liệu tổng hợp, trung bình 20 ca mỗi kịch bản. Bảng đầy đủ: [Kịch bản mô phỏng](ket-qua/kich_ban_mo_phong.md). Tái lập bằng `python scripts/benchmark_scenarios.py --runs 20`.

| Kịch bản | Cơ sở | Phương pháp đang dùng |
|---|---:|---:|
| 100 đơn, 10 xe: quãng đường | 221,0 km | 198,1 km |
| Đơn gấp 25 phút: tỉ lệ đúng hạn | 30% | 95% |
| Xe hỏng giữa tuyến: tỉ lệ đúng hạn | 40% | 58% |
| Bốn đơn mới khi đang chạy: quãng đường | 109,9 km | 96,1 km |
| Một vùng tắc nghẽn: tỉ lệ đúng hạn | 95% | 99% |

Kết quả chỉ so sánh các phương pháp trong cùng điều kiện giả định, không phải hiệu quả ngoài thực tế.

## 8. Phương pháp đã xem xét và chưa dùng

| Phương pháp | Lý do | Điều kiện xem lại |
|---|---|---|
| Tìm kiếm di truyền lai (PyVRP) | Quy mô hiện tại chưa cần | Trên 150 đơn mỗi đợt |
| Tìm kiếm lân cận lớn thích nghi | Phức tạp hơn mà chưa có bằng chứng lợi ích | Kém PyVRP trên 10% |
| Khớp bản đồ bằng mô hình Markov ẩn | GPS mô phỏng không nằm trên đường thật nên không kiểm chứng được | Có GPS thật |
| Đường ngắn nhất theo giờ | Thiếu tốc độ theo giờ của từng đoạn đường | Khoảng 1.000 chuyến thật |
| Học tăng cường, mạng đồ thị | Không đủ dữ liệu | Hàng chục nghìn chuyến thật |
