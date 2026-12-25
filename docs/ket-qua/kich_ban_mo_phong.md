# Bảng đo 7 kịch bản vận hành

Tạo bằng `python scripts/benchmark_scenarios.py --runs 20`. Mỗi dòng là trung bình 20 ca.

**Dữ liệu tổng hợp**: điểm giao rải quanh hai kho giả định ở TP.HCM, đường chim bay x 1,3, 25 km/h, giao 2–5 phút mỗi điểm, đơn giá giả định 5,000 đ/km và 40,000 đ/giờ. Chỉ dùng để so hai cách trong cùng điều kiện, không phải kết quả ngoài đời. Sai số ETA không có trong bảng vì chưa có chuyến đo thật.

| Kịch bản | Cách | Đơn giao được | Km | Phút chạy | Chi phí (nghìn đ) | Đúng hạn | Dùng tải | Khả thi | Giây tính |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **A.** 1 kho, 10 đơn, 1 xe | chia theo góc | 10.0 | 59.4 | 143 | 415 | 72% | 54% | 100% | 0.05 |
|  | bộ chia đơn | 10.0 | 60.1 | 144 | 420 | 76% | 54% | 100% | 0.05 |
| **B.** 1 kho, 100 đơn, 10 xe | chia theo góc | 100.0 | 221.0 | 530 | 1694 | 99% | 53% | 100% | 0.50 |
|  | bộ chia đơn | 100.0 | 198.1 | 475 | 1543 | 100% | 55% | 100% | 0.72 |
| **B2.** như B, xe nhỏ 60 kg, 30% đơn hẹn khung 2 giờ | chia theo góc | 5.5 | 16.8 | 40 | 151 | 5% | 88% | 100% | 0.03 |
|  | bộ chia đơn, nhiều lượt | 100.0 | 467.4 | 1122 | 3427 | 97% | 83% | 100% | 0.76 |
| **C.** 2 kho, 50 đơn, 6 xe | dồn về một kho | 50.0 | 175.6 | 421 | 1276 | 98% | 46% | 100% | 0.63 |
|  | kho gần nhất | 50.0 | 154.8 | 372 | 1140 | 99% | 45% | 100% | 0.43 |
| **D.** 1 đơn gấp 25 phút trong 12 đơn | đường ngắn nhất | 12.0 | 30.0 | 72 | 225 | 30% | 31% | 100% | 0.07 |
|  | có xét hạn | 12.0 | 30.2 | 73 | 226 | 95% | 31% | 100% | 0.07 |
| **E.** xe hỏng sau điểm thứ 3 | chờ sửa 60 phút | 9.0 | 52.2 | 125 | 406 | 40% | – | 100% | 0.00 |
|  | xe rảnh tới lấy hàng | 9.0 | 59.6 | 143 | 418 | 58% | – | 100% | 0.00 |
| **F.** 4 đơn mới khi 3 xe đang chạy | nối vào cuối | 28.0 | 109.9 | 264 | 792 | 95% | 24% | 100% | 0.00 |
|  | chèn chỗ tốt nhất | 28.0 | 96.1 | 231 | 700 | 97% | 24% | 100% | 0.00 |
| **G.** một vùng tắc, chậm gấp 4 | giữ nguyên | 40.0 | 108.7 | 332 | 859 | 95% | 43% | 100% | 0.00 |
|  | xếp lại | 40.0 | 114.9 | 308 | 875 | 99% | 43% | 100% | 0.58 |

Đơn có hạn mà không giao được tính là không đúng hạn. "Khả thi": mọi tuyến lượt đầu đủ tải, đúng vùng, trong 8 giờ làm.
