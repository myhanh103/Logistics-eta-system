# Bảo mật và quản trị dữ liệu

## 1. Biện pháp đang áp dụng

| Lĩnh vực | Biện pháp |
|---|---|
| Mật khẩu | PBKDF2-SHA256, 200.000 vòng, muối riêng cho từng tài khoản |
| Phiên | Token ký HMAC, hiệu lực 8 giờ; đổi mật khẩu hoặc khóa tài khoản làm mọi phiên cũ hết hiệu lực |
| Phân quyền | Bốn vai trò, kiểm tra tại máy chủ trên từng thao tác |
| Phạm vi dữ liệu | Khách chỉ thấy đơn của mình; shipper chỉ thấy tuyến của mình |
| Chống dò | Giới hạn số lần đăng nhập và số lần nhập mã nhận hàng |
| Lỗi nhập liệu | Không phản hồi lại giá trị người dùng đã gõ |
| Nhật ký | Người thực hiện, hành động, đối tượng, thời điểm |
| Kênh thời gian thực | Token đi trong giao thức con, không nằm trên địa chỉ |
| Tài liệu và mã nguồn | Không chứa khóa truy cập; cơ sở dữ liệu bị loại khỏi kho mã |

## 2. Điều kiện trước khi mở ra mạng ngoài

1. Đổi mật khẩu bốn tài khoản mẫu và không bật `EXT_BOOTSTRAP_DEMO`.
2. Đặt `EXT_SECRET` cố định, đủ dài.
3. Chạy sau HTTPS. Trình duyệt chỉ cho phép định vị trên kết nối an toàn, và token không được đi trên kết nối không mã hóa.
4. Khai báo `EXT_CORS_ORIGINS` đúng tên miền.
5. Hoàn tất các yêu cầu về dữ liệu vị trí ở mục 3.

## 3. Dữ liệu vị trí

Theo Nghị định 356/2025/NĐ-CP, có hiệu lực từ ngày 01/01/2026, vị trí thu qua dịch vụ định vị thuộc dữ liệu cá nhân nhạy cảm. Bảng dưới đối chiếu theo cách hiểu của nhóm; cần người có chuyên môn pháp lý xác nhận trước khi vận hành thật.

| Yêu cầu | Tình trạng |
|---|---|
| Phân quyền truy cập dữ liệu vị trí | Đã có |
| Sự đồng ý kiểm chứng được, có thông báo đây là dữ liệu nhạy cảm | Chưa có |
| Thời hạn lưu giữ và cách xóa | Chưa có; vết GPS hiện được giữ không thời hạn |
| Văn bản quy trình bảo vệ | Chưa có |

Hướng xử lý đề nghị: màn hình xin đồng ý khi shipper bật định vị lần đầu, lưu thời điểm và nội dung đồng ý; thời hạn lưu giữ do chủ dự án quyết định, kèm thao tác xóa của quản trị.

## 4. Rủi ro được chấp nhận

| Rủi ro | Lý do chấp nhận | Điều kiện xem lại |
|---|---|---|
| Token lưu trong bộ nhớ cục bộ của trình duyệt | Mọi giá trị người dùng nhập đều được thoát ký tự; token có hạn ngắn | Khi mở ra mạng ngoài, chuyển sang cookie `httpOnly` kèm chống giả mạo yêu cầu |
| Bản sao lưu không mã hóa | Nằm trên máy của chủ dự án | Khi có máy chủ dùng chung |
