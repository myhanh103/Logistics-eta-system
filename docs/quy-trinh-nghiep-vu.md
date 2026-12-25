# Quy trình nghiệp vụ

## 1. Vòng đời đơn hàng

| Từ trạng thái | Sang trạng thái | Tác nhân |
|---|---|---|
| Mới tạo | Đã xác nhận, Đã hủy | Quản lý xác nhận; quản lý hoặc khách hủy |
| Đã xác nhận | Đã phân công, Đã hủy | Quản lý hoặc bộ gán tự động |
| Đã phân công | Đang giao, Đã hủy | Shipper bắt đầu tuyến |
| Đang giao | Giao thành công, Giao thất bại | Shipper |

Khách tự hủy được đơn mới tạo hoặc đã xác nhận; với đơn có điểm lấy hàng, khách còn hủy được khi đơn đã phân công nhưng chưa bắt đầu.

Ngoài các bước trên có hai bước quay lui có kiểm soát. Khi tuyến bị hủy, đơn chưa giao trở về Đã xác nhận để phân công lại. Đơn giao thất bại chỉ trở về Đã xác nhận khi quản lý chọn giao lại. Mọi lần đổi trạng thái được ghi kèm người thực hiện, thời điểm và lý do.

## 2. Đặt đơn có điểm lấy hàng

1. Khách chọn điểm lấy, điểm giao và một trong các đường được đề nghị.
2. Hệ thống đối chiếu phường, quận trong địa chỉ với vị trí trên bản đồ và cảnh báo nếu không khớp.
3. Hệ thống gán shipper có thể tới lấy hàng sớm nhất trong số người đủ điều kiện, không cần quản lý duyệt.
4. Nếu chưa có người phù hợp, khách và quản lý được báo kèm lý do; hệ thống tự thử lại khi điều kiện thay đổi.
5. Shipper có thể từ chối trước khi lấy hàng. Không phản hồi sau 5 phút thì hệ thống tìm người khác. Người đã từ chối hoặc không phản hồi không được gán lại đơn đó. Người mất đơn vì quản lý hủy tuyến có thể nhận lại sau 5 phút nếu không có ai khác; quản lý bấm tìm lại thì không phải chờ.

Điều kiện của shipper: tài khoản hoạt động, đang bật nhận đơn, có xe đang hoạt động, còn giờ làm và còn tải.

## 3. Đơn xuất từ kho

1. Quản lý xác nhận đơn và yêu cầu hệ thống đề xuất cách chia đơn.
2. Hệ thống lập phương án, nêu lý do, đơn không xếp được và mức tin cậy. Chưa có tuyến nào được tạo ở bước này.
3. Quản lý duyệt thì tuyến được tạo; bỏ thì đề xuất được lưu lại để đối chiếu.
4. Hồ sơ quyết định lưu dữ liệu vào, phương án chọn, phương án bị loại và kết quả thực hiện.

## 4. Thực hiện tuyến

1. Shipper bắt đầu tuyến và bật định vị.
2. Mỗi điểm GPS được lưu, ETA của các điểm còn lại được tính lại và nguy cơ trễ được đánh giá.
3. Xe vào bán kính 150 m quanh điểm giao thì điểm được ghi nhận là đã tới. Đã tới không đồng nghĩa với đã giao.
4. Shipper xác nhận đã giao bằng mã nhận hàng bốn chữ số của khách, hoặc ghi lý do khi không có mã.
5. Tuyến hoàn thành khi mọi điểm đã giao, thất bại hoặc bị hủy.

Mất mạng thì điểm GPS được giữ trên điện thoại và gửi bù cùng thời điểm đo ban đầu.

## 5. Cảnh báo trễ

| Mức | Điều kiện |
|---|---|
| Đúng hẹn | Thời gian dự phòng từ 5 phút trở lên, hoặc đơn không có hạn giao |
| Nguy cơ trễ | Thời gian dự phòng dưới 5 phút |
| Trễ | ETA vượt hạn giao |

Quản lý nhận cảnh báo theo từng đơn. Khách nhận một thông báo cho mỗi đơn trên một tuyến khi dự báo đã vượt hạn.

Khi có nguy cơ trễ hoặc xe lệch tuyến, hệ thống tìm thứ tự giao tốt hơn và gửi quản lý một đề xuất. Thứ tự đang chạy chỉ đổi sau khi được duyệt.

## 6. Sự cố

| Tình huống | Xử lý |
|---|---|
| Xe hỏng khi chưa lấy hàng | Xe chuyển sang bảo trì; đơn chưa lấy trở về chờ và hệ thống tìm người khác; tuyến chưa chạy bị hủy |
| Xe hỏng khi đang giữ hàng | Xe chuyển sang bảo trì; hệ thống đề xuất người tới lấy hàng; quản lý duyệt; người nhận xác nhận đã lấy hàng rồi mới giao được |
| Sai địa chỉ, khách vắng | Báo giao thất bại sẽ mở sự cố tương ứng; giao lại thì sự cố được đóng |
| Shipper nghỉ giữa chừng | Quản lý hủy tuyến kèm lý do, đơn chưa giao trở về chờ phân công |

## 7. Mô phỏng tuyến

Chuyến TRIP_101 dành cho mô phỏng. Quản lý mở trang Theo dõi chuyến, chọn chuyến này rồi chọn một tuyến đang chờ, đang chạy hoặc đã xong. Xe giả chạy theo đường và điểm giao của tuyến đó, xuất phát đúng giờ tuyến đã chạy, hoặc giờ hiện tại nếu tuyến chưa chạy; có thể đổi tốc độ phát và giả lập kẹt xe. Mô phỏng không ghi vào đơn, vị trí xe hay thông báo, và không tính vào số liệu ở Trang chủ.

## 8. Mức độ tự động của quyết định

| Quyết định | Mức độ | Cách đảo lại |
|---|---|---|
| Gán shipper cho một đơn có điểm lấy | Tự động | Shipper từ chối hoặc quản lý hủy tuyến |
| Chia nhiều đơn từ kho | Cần duyệt | Bỏ đề xuất |
| Chuyển đơn khi xe hỏng | Cần duyệt | Tính lại |
| Đổi thứ tự khi đang chạy | Cần duyệt | Từ chối |
| Khung giờ, vị trí lệch địa chỉ | Chỉ cảnh báo | Không cần |

Quyết định ảnh hưởng một đơn và dễ đảo lại được tự động hóa. Quyết định tác động nhiều khách hàng vẫn thuộc về con người.
