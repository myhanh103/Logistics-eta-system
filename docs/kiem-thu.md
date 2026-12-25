# Kiểm thử

## 1. Chiến lược

Mỗi hành vi được kiểm tại mức thấp nhất đủ sức phát hiện sai lệch. Kiểm thử của một tính năng nằm cùng thư mục với tính năng; kiểm thử liên tính năng nằm trong `backend/tests`.

| Mức | Phạm vi | Công cụ |
|---|---|---|
| Đơn vị | Hàm tính toán, thuật toán, định dạng | pytest, Vitest |
| Tính chất | Bất biến trên dữ liệu ngẫu nhiên | Hypothesis |
| Tích hợp | Giao diện lập trình và cơ sở dữ liệu thật trong bộ nhớ | pytest, TestClient |
| Thành phần giao diện | Tương tác của người dùng | Vitest, Testing Library |
| Rào chắn | Ghi chú, ranh giới tính năng, tài liệu, mã thừa | `guardrails/`, ruff, vulture, ESLint |
| Đo đạc | Tải, chất lượng tối ưu, sai số dự báo | `scripts/` |

## 2. Lệnh

```bash
cd backend && python -m pytest -q --cov=logistics
cd frontend && npm run test
python -m pytest guardrails -q
```

Cổng kiểm tra chạy bộ kiểm thử máy chủ trên cả Linux và Windows, yêu cầu độ phủ mã tối thiểu 90%, không tính tệp kiểm thử.

## 3. Nguyên tắc viết

1. Viết trước mã và xác nhận kiểm thử thất bại đúng lý do.
2. Khẳng định trên hành vi quan sát được, không trên cách cài đặt.
3. Chỉ thay thế dịch vụ bên ngoài tiến trình, ví dụ OSRM; không thay thế mã nội bộ.
4. Kiểm cả đường lỗi: thiếu quyền, sai trạng thái, hai yêu cầu đồng thời, dịch vụ ngoài ngừng phản hồi.
5. Thời gian trong kiểm thử là giá trị cố định, có múi giờ. Khi máy chủ xét tuổi của mốc thời gian, mốc được tính lùi từ giờ hiện tại.

## 4. Đo hiệu năng

Máy hai nhân, mỗi xe gửi GPS 5 giây một lần trong 30 giây, ba người mở trang Điều phối. Bảng thứ nhất tắt OSRM nên không chạy mô hình ETA.

| Số xe | GPS, trung vị | GPS, phân vị 95 | Điều phối, trung vị | Điều phối, phân vị 95 |
|---:|---:|---:|---:|---:|
| 10 | 12 ms | 128 ms | 9 ms | 19 ms |
| 30 | 11 ms | 25 ms | 19 ms | 31 ms |
| 60 | 12 ms | 42 ms | 32 ms | 52 ms |
| 100 | 11 ms | 75 ms | 52 ms | 77 ms |

Bảng thứ hai có OSRM giả lập trên cùng máy, nên mỗi lượt GPS đều chạy mô hình ETA.

| Số xe | GPS, trung vị | GPS, phân vị 95 | Điều phối, trung vị | Điều phối, phân vị 95 |
|---:|---:|---:|---:|---:|
| 10 | 29 ms | 103 ms | 9 ms | 21 ms |
| 30 | 31 ms | 79 ms | 20 ms | 57 ms |
| 60 | 30 ms | 225 ms | 49 ms | 103 ms |
| 100 | 57 ms | 1.462 ms | 83 ms | 384 ms |

Ở 60 và 100 xe có lần lượt 1 và 3 lượt gửi mất kết nối; ứng dụng của shipper giữ điểm chưa gửi được và gửi lại. OSRM thật cộng thêm thời gian mạng. Tái lập bằng `python scripts/load_test.py --vehicles 10 30 60 100`, thêm `--osrm <địa chỉ>` cho bảng thứ hai.

## 5. Kiểm tra thủ công

Các mục dưới đây chưa thể thay bằng kiểm thử tự động:

- [ ] Đặt đơn trên điện thoại thật, qua HTTPS.
- [ ] Shipper nhận đơn, di chuyển, tắt mạng rồi bật lại; vết GPS còn đầy đủ.
- [ ] Ô bản đồ của OpenGIS Việt Nam hiển thị đúng trên mạng nơi trình diễn.
- [ ] Báo xe hỏng, duyệt người tới lấy hàng.
- [ ] Ngắt mạng máy chủ; hệ thống vẫn phục vụ và nêu rõ ETA là ước tính.
