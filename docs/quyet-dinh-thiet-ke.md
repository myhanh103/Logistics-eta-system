# Quyết định thiết kế

Tài liệu ghi lý do của những lựa chọn không thể suy ra từ mã nguồn. Mỗi mục nêu quyết định, căn cứ và hệ quả.

## 1. Kiến trúc

**Một khối, một tiến trình.** Phép đo với 100 xe đồng thời cho trung vị xử lý GPS 57 ms khi có chạy mô hình ETA và 11 ms khi không chạy, chưa cho thấy nhu cầu tách dịch vụ. Hệ quả: trạng thái được giữ trong bộ nhớ và không mở rộng ngang được nếu chưa chuyển trạng thái ra ngoài.

**SQLite.** Dữ liệu nằm trong một tệp, sao lưu bằng cách chép, không cần máy chủ riêng. Hệ quả: các thao tác ghi tuần tự, do đó không được gọi mạng trong giao dịch.

**Kho nghiệp vụ là nguồn sự thật.** Kho chuyến được khớp lại sau mỗi giao dịch bằng cách đọc trạng thái mới nhất, không truyền thay đổi từng phần. Hệ quả: kết quả không phụ thuộc thứ tự thực hiện của các yêu cầu đồng thời.

**Tổ chức theo tính năng.** Xem [Kiến trúc](kien-truc.md), mục 1.

**Không ghi chú trong mã.** Ghi chú lỗi thời gây hiểu sai và không kiểm tra được. Lý do thiết kế được đặt tại đây, nơi có thể duyệt lại như một văn bản. Hệ quả: tên gọi trong mã phải đủ rõ, và tài liệu này phải được cập nhật cùng thay đổi.

## 2. Giao hàng

**Đã tới tách khỏi đã giao.** GPS chỉ chứng minh vị trí xe. Xe chạy ngang trong bán kính 150 m từng làm đơn bị ghi nhận đã giao và khách nhận thông báo sai. Đơn chỉ hoàn thành khi shipper xác nhận.

**Điểm đã rời đi không còn là điểm kế tiếp.** Xe đã tới rồi đi khỏi mà shipper chưa xác nhận thì điểm vẫn mở, nhưng không tham gia ETA, cảnh báo và tối ưu, để không vẽ đường quay lại.

**Đề xuất chờ duyệt.** Thay đổi ảnh hưởng nhiều khách không được áp dụng tự động. Gán một đơn được tự động hóa vì cần nhanh và đảo lại được.

**Đơn không có hạn thì không trễ.** Suy ra mức trễ từ độ dài ETA tạo cảnh báo sai với tuyến dài.

**Tải trọng tính theo số lượng.** Cân nặng khai báo là của một món, nên tổng tải bằng cân nặng nhân số lượng tại một hàm duy nhất.

**Khu vực cấm tự khai.** Bản đồ định tuyến được dựng cho ô tô, chưa có hồ sơ xe tải. Khu vực cấm theo loại xe được quản lý khai bằng tâm và bán kính, kiểm tại kho và điểm giao, không kiểm dọc đường đi.

## 3. Dự báo

**Dự báo hệ số thay vì thời gian.** Thời gian OSRM đã chứa thông tin về đường đi. Học phần chênh lệch giúp mô hình áp dụng cho tuyến mới.

**Quãng đường OSRM ở cả hai giai đoạn.** Huấn luyện bằng số nhập tay rồi suy luận bằng số OSRM làm sai số vận hành cao hơn nhiều so với sai số công bố.

**Bỏ dự báo khi trạng thái thay đổi.** Đổi thứ tự hoặc hủy điểm làm ETA cũ mất hiệu lực. Giao diện hiển thị đang tính lại thay vì số cũ.

**ETA theo đường khách chọn.** Dự báo đi qua điểm giữa của đường đã chọn. Khi shipper đã rẽ sang đường khác và tới gần điểm giao, dự báo trở về đường ngắn nhất.

## 4. Bản đồ và dịch vụ ngoài

**Tách hiển thị khỏi định tuyến.** Ô bản đồ OpenGIS Việt Nam chỉ để hiển thị, OSRM chỉ để tính. Một bên hỏng không làm bên kia ngừng.

**Suy luận trên một luồng, một lần cho mỗi điểm GPS.** Mỗi lượt chỉ dự báo hai dòng, nên dựng nhóm luồng tốn hơn phần tính. Suy luận một luồng cho cùng kết quả và giảm thời gian từ khoảng 90 ms xuống 12 ms.

**Ngắt mạch khi OSRM lỗi.** Sau một lần lỗi, phép tối ưu lại tạm dừng 30 giây cho mọi xe. Thiếu cơ chế này, mỗi lượt GPS từng mất thêm 0,5 giây.

**Gợi ý địa điểm qua Photon.** Nominatim không cho phép gợi ý theo từng phím gõ, nên chỉ được dùng khi tra cứu theo yêu cầu.

## 5. Thời gian

**Giữ nguyên hai đồng hồ.** GPS và ETA mang giờ thiết bị, cảnh báo mang giờ máy chủ. Hai mốc trả lời hai câu hỏi khác nhau: xe ở đâu vào lúc nào, và quản lý biết vào lúc nào. Phép xem lại chuyến trả đúng từng mốc và không tự hiệu chỉnh.

**So sánh theo thời điểm tuyệt đối.** Chuỗi thời gian có thể mang nhiều múi giờ, vì vậy việc sắp xếp dựa trên thời điểm đã quy đổi, không dựa trên thứ tự chữ.

## 6. Tương thích

**Giữ nguyên đường dẫn `/api/v1`.** Việc sắp xếp lại mã không làm thay đổi địa chỉ, dữ liệu vào ra hay cơ sở dữ liệu.

**Nhận cơ sở dữ liệu ở vị trí cũ.** Nếu tệp cũ còn tồn tại, hệ thống dùng tiếp để không làm mất tài khoản.
