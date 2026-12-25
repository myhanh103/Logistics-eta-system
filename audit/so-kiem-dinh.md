# Sổ kiểm định

## 1. Phương pháp

Kiểm định được thực hiện bằng cách đọc mã, chạy hệ thống, tái hiện lỗi và đối chiếu với nghiệp vụ. Mỗi vấn đề phải có bằng chứng tái hiện được trước khi ghi nhận, và phải có kiểm thử hoặc phép kiểm tra trước khi đóng.

| Mức | Định nghĩa |
|---|---|
| Cao | Sai kết quả nghiệp vụ, lộ dữ liệu, mất dữ liệu hoặc chặn người dùng |
| Trung bình | Giảm độ tin cậy, gây hiểu sai hoặc cản trở vận hành |
| Thấp | Ảnh hưởng tới bảo trì hoặc trình bày |

| Tình trạng | Định nghĩa |
|---|---|
| Đóng | Mọi phần của vấn đề đã được xử lý |
| Đóng một phần | Còn phần chưa xử lý, nêu rõ ở cột xử lý |
| Theo dõi | Đã có biện pháp phòng ngừa, chưa xác định nguyên nhân |
| Chấp nhận | Không xử lý, có lý do |
| Mở | Chưa xử lý |

## 2. Quy trình

1. **Phát hiện.** Ghi hiện tượng, bước tái hiện và ảnh hưởng.
2. **Phân tích.** Xác định nguyên nhân gốc trước khi đề xuất cách sửa.
3. **Phê duyệt.** Chủ dự án chọn phương án.
4. **Khắc phục.** Viết kiểm thử tái hiện lỗi, sửa, chạy lại toàn bộ kiểm thử.
5. **Ngăn tái diễn.** Lỗi xuất hiện lần thứ hai phải chuyển thành luật chặn tự động theo [Quy trình phát triển](../docs/quy-trinh-phat-trien.md).
6. **Đóng.** Cập nhật bảng dưới. Mã vấn đề cố định, không dùng lại.

## 3. Tổng hợp

| Tình trạng | Số vấn đề |
|---|---:|
| Đóng | 99 |
| Đóng một phần | 11 |
| Theo dõi | 1 |
| Chấp nhận | 2 |
| Mở | 1 |
| **Tổng** | **114** |

## 4. Việc còn lại theo thứ tự ưu tiên

1. Đo chuyến thật (AUD-039, AUD-034). Đây là điều kiện để đánh giá mục tiêu chính của đề tài.
2. Thử trên điện thoại thật qua HTTPS (AUD-047).
3. Đổi mật khẩu tài khoản mẫu trước khi mở ra mạng ngoài (AUD-051).
4. Mở bản đồ OpenGIS trên mạng nơi trình diễn (AUD-002).
5. Xin đồng ý và đặt thời hạn lưu dữ liệu vị trí, theo [Bảo mật](../docs/bao-mat.md).

## 5. Danh mục vấn đề

| Mã | Mức | Vấn đề | Xử lý | Tình trạng |
|---|---|---|---|---|
| AUD-001 | Thấp | Nhịp chạy dự phòng bỏ qua điểm giao thất bại | Tính cả điểm thất bại có thời điểm báo | Đóng |
| AUD-002 | Trung bình | Chưa kiểm tra máy chủ ô bản đồ OpenGIS trong điều kiện thật | Cần mở trên mạng nơi trình diễn; mã tích hợp đã kiểm bằng máy chủ giả lập | Mở |
| AUD-003 | Trung bình | Hai bộ kiểm thử không chạy chung được | Hợp nhất thành một bộ, một cấu hình | Đóng |
| AUD-004 | Thấp | Năm điểm giao mô phỏng nằm trên mặt sông | Giữ nguyên dữ liệu gốc; đơn mới được kiểm tọa độ | Chấp nhận |
| AUD-005 | Cao | Người dùng báo mất tài khoản sau khi khởi động | Ghi đường dẫn và số tài khoản khi khởi động, tự sao lưu, nhận cơ sở dữ liệu ở vị trí cũ; chưa xác định được nguyên nhân của lần báo đầu | Theo dõi |
| AUD-006 | Cao | Ghi dữ liệu qua `/api/v1` không cần đăng nhập | Yêu cầu token với mọi thao tác ghi | Đóng |
| AUD-007 | Trung bình | Hai bản của mô-đun chọn tuyến | Giữ một bản | Đóng |
| AUD-008 | Thấp | Công thức khoảng cách viết lại ở nhiều nơi | Máy chủ dùng `core/geo.py`; tập lệnh trong `gps_data` giữ nguyên | Đóng một phần |
| AUD-009 | Thấp | Tiện ích trùng lặp ở giao diện và máy chủ | Gom về một nơi | Đóng |
| AUD-010 | Trung bình | Nuốt lỗi không ghi nhật ký | Ghi cảnh báo kèm ngữ cảnh | Đóng |
| AUD-011 | Thấp | Mã không còn được gọi | Xóa; vulture và ruff chặn tái diễn | Đóng |
| AUD-012 | Trung bình | Tệp và hàm quá dài | Chia khi có thay đổi nghiệp vụ trên trang tương ứng | Chấp nhận |
| AUD-013 | Thấp | Token trong bộ nhớ trình duyệt và một số điểm bảo mật nhỏ | Tài khoản mẫu ẩn mặc định, giới hạn tần suất tra địa chỉ; chưa chuyển sang cookie | Đóng một phần |
| AUD-014 | Trung bình | Không ràng buộc số tiến trình | Từ chối khởi động khi có nhiều tiến trình | Đóng |
| AUD-015 | Trung bình | Gọi OSRM khi giữ khóa cơ sở dữ liệu | Tính trước giao dịch, kiểm lại trong giao dịch | Đóng |
| AUD-016 | Trung bình | Trang giám sát truy vấn lặp theo số tuyến | Bốn câu truy vấn cố định; chưa phân trang | Đóng một phần |
| AUD-017 | Trung bình | Hai cổng ghi vào cùng một chuyến | `/api/v1` từ chối chuyến do điều phối quản lý, kho chuyến khớp lại sau mỗi lần ghi; chưa có đối soát định kỳ | Đóng một phần |
| AUD-018 | Thấp | Tài liệu kiến trúc lệch thực tế | Viết lại theo cấu trúc hiện hành | Đóng |
| AUD-019 | Thấp | Hai cách gọi OSRM khác chính sách | Một cấu hình chung | Đóng |
| AUD-020 | Thấp | Ranh giới giữa các mô-đun lỏng | Luật G03 và G04 kiểm tra tự động | Đóng |
| AUD-021 | Cao | Đơn đang giao không có lối thoát khi xe hỏng | Hủy tuyến có lý do, đơn trở về chờ phân công | Đóng |
| AUD-022 | Cao | Xe chạy ngang điểm giao làm đơn thành đã giao | Tách đã tới khỏi đã giao | Đóng |
| AUD-023 | Trung bình | Cảnh báo chỉ xét điểm kế tiếp | Xét mọi điểm còn lại, một ngưỡng chung | Đóng |
| AUD-024 | Trung bình | Tuyến trên 5 điểm không được tối ưu | Láng giềng gần nhất và 2-opt | Đóng |
| AUD-025 | Trung bình | Kiểm tải trọng và khu vực cấm bị bỏ qua | Bắt buộc có xe hoạt động trước khi tạo tuyến | Đóng |
| AUD-026 | Trung bình | Trang giao thông không nêu dữ liệu mô phỏng | Gắn nhãn; chưa nối nguồn giao thông trực tiếp | Đóng một phần |
| AUD-027 | Trung bình | Một shipper có thể nhận hai tuyến cùng lúc | Kiểm lại trong giao dịch | Đóng |
| AUD-028 | Thấp | Sự cố báo trùng, không nối với giao thất bại | Chống trùng, hoàn trả xe, giao thất bại mở sự cố tương ứng | Đóng |
| AUD-029 | Trung bình | Trang chủ hiển thị số liệu cố định như số liệu thật | Chỉ hiển thị số từ máy chủ | Đóng |
| AUD-030 | Trung bình | Không có thiết bị gửi GPS thật | Trang shipper gửi vị trí của điện thoại | Đóng |
| AUD-031 | Thấp | Khách không thấy ETA và nguy cơ trễ | Hiển thị ETA, thông báo khi dự báo vượt hạn | Đóng |
| AUD-032 | Trung bình | Đơn thất bại là trạng thái cụt; thiếu bằng chứng giao | Giao lại, mã lý do, mã nhận hàng; chưa có ảnh hoặc chữ ký | Đóng một phần |
| AUD-033 | Trung bình | Chức năng điều phối chưa có giao diện | Bổ sung trang Điều phối | Đóng |
| AUD-034 | Trung bình | Không đo lại chất lượng ETA và cảnh báo | Báo cáo so với giờ tới; chưa có chuyến thật để đánh giá | Đóng một phần |
| AUD-035 | Trung bình | Từ điển dữ liệu và đường dẫn trong `gps_data` lỗi thời | Ghi nhận trong tài liệu dữ liệu, không sửa dữ liệu gốc | Đóng một phần |
| AUD-036 | Thấp | Gọi máy chủ OSRM công cộng không giới hạn | Một yêu cầu mỗi giây, có định danh dự án | Đóng |
| AUD-037 | Thấp | Tra địa chỉ giữ khóa khi gọi mạng; giao diện không có thời hạn chờ | Thu hẹp phạm vi khóa, đặt thời hạn | Đóng |
| AUD-038 | Thấp | `order_id` mang hai nghĩa | Ghi rõ trong giao diện lập trình, nối theo `order_code` | Đóng |
| AUD-039 | Trung bình | Nhãn ước tính bị gọi là dữ liệu thật | Sửa cách gọi; chưa có dữ liệu đo thật | Đóng một phần |
| AUD-040 | Thấp | Xóa chuyến của tuyến đang chạy | Từ chối khi tuyến chưa kết thúc | Đóng |
| AUD-041 | Thấp | Nhận GPS đọc tuyến ngoài khóa | Đọc lại trong khóa | Đóng |
| AUD-042 | Thấp | Hủy đơn cuối không hủy tuyến | Dùng chung quy tắc hủy tuyến | Đóng |
| AUD-043 | Thấp | Mức rủi ro đếm cả điểm đã rời đi | Loại khỏi phép đếm | Đóng |
| AUD-044 | Thấp | Thiếu mô tả lỗi 401 | Bổ sung vào giao diện lập trình | Đóng |
| AUD-045 | Cao | Mô phỏng dừng giữa đường, giả lập kẹt xe không chạy | Tính tại máy chủ, không gửi GPS giả | Đóng |
| AUD-046 | Trung bình | Biểu tượng xe đứng ở vị trí cũ | Cập nhật vị trí ở từng bước chuyển động | Đóng |
| AUD-047 | Cao | GPS điện thoại không bền | Hàng đợi gửi bù, giữ màn hình sáng; trình duyệt vẫn ngừng định vị khi khóa máy | Đóng một phần |
| AUD-048 | Cao | Kiểm tải bỏ qua số lượng món | Một hàm tính cân nặng duy nhất | Đóng |
| AUD-049 | Cao | Xe hỏng chỉ được sắp lại thứ tự | Đề xuất người tới lấy hàng | Đóng |
| AUD-050 | Cao | Địa chỉ và vị trí lệch nhau không được phát hiện | Đối chiếu phường, quận và cảnh báo | Đóng |
| AUD-051 | Cao | Không đổi được mật khẩu | Đổi, đặt lại, thu hồi phiên; tài khoản mẫu mới chỉ được nhắc đổi | Đóng một phần |
| AUD-052 | Trung bình | Thiếu nút đăng xuất và thông báo trên điện thoại | Hiển thị lại | Đóng |
| AUD-053 | Thấp | Nút tìm tuyến thay thế không chuyển trang | Sửa điều hướng | Đóng |
| AUD-054 | Cao | Không có gợi ý địa điểm | Gợi ý khi gõ và chọn trên bản đồ | Đóng |
| AUD-055 | Trung bình | Màu sắc không thống nhất | Khai báo màu tại một nơi | Đóng |
| AUD-056 | Cao | Shipper bị khóa vẫn nhận tuyến | Kiểm trạng thái tài khoản khi chia đơn | Đóng |
| AUD-057 | Trung bình | Thiếu khung giờ, giờ làm và nhiều lượt | Bổ sung vào mô hình tối ưu | Đóng |
| AUD-058 | Trung bình | OSRM lỗi làm chậm mỗi lượt GPS 0,5 giây | Ngắt mạch 30 giây | Đóng |
| AUD-059 | Cao | Quản lý không được báo khi có đơn mới | Thông báo mọi đơn mới | Đóng |
| AUD-060 | Trung bình | Không dùng được tuyến khác tuyến đề xuất | Dùng tuyến người dùng đã chọn | Đóng |
| AUD-061 | Cao | Đơn có điểm lấy hàng phải chờ duyệt | Gán ngay shipper tới sớm nhất | Đóng |
| AUD-062 | Thấp | Bảng màu và độ tương phản | Đổi bảng màu, kiểm độ tương phản | Đóng |
| AUD-063 | Cao | Mô hình học và suy luận bằng hai loại quãng đường | Dùng quãng đường OSRM ở cả hai giai đoạn | Đóng |
| AUD-064 | Cao | Shipper không từ chối được đơn | Từ chối và tự chuyển khi không phản hồi | Đóng |
| AUD-065 | Trung bình | ETA không theo đường khách chọn | Dự báo đi qua đường đã chọn | Đóng |
| AUD-066 | Trung bình | Điều hướng khó dùng trên điện thoại | Bố cục lại theo vai trò | Đóng |
| AUD-067 | Cao | Đọc được vị trí xe khi chưa đăng nhập | Yêu cầu quyền trên từng chuyến | Đóng |
| AUD-068 | Cao | Đơn không có hạn vẫn bị báo trễ | Không có hạn thì không đánh giá trễ | Đóng |
| AUD-069 | Cao | Chờ duyệt lẫn với bị khóa; nhật ký thiếu người thực hiện | Tách hai trạng thái, bổ sung nhật ký | Đóng |
| AUD-070 | Trung bình | Lỗi nhập liệu làm lộ mật khẩu vừa gõ | Loại giá trị nhập khỏi phản hồi | Đóng |
| AUD-071 | Cao | Gửi lại yêu cầu tạo hai đơn | Khóa chống trùng ở cả hai phía | Đóng |
| AUD-072 | Cao | Shipper tạm nghỉ vẫn bị gán đơn | Lưu trạng thái nhận đơn tại máy chủ | Đóng |
| AUD-073 | Cao | Đơn giao lại sau khi đã lấy hàng bị kẹt | Xem hàng đã ở kho, theo quy trình chia đơn | Đóng |
| AUD-074 | Cao | Shipper chưa có xe không được báo lý do; tải lại trang mất trạng thái | Nêu lý do, cho tự khai xe, nhớ vị trí | Đóng |
| AUD-075 | Trung bình | Mã của một nghiệp vụ nằm rải ở nhiều thư mục, trùng lặp giữa hai gói máy chủ | Tổ chức lại theo tính năng, xóa mã thừa, dựng rào chắn cứng | Đóng |
| AUD-076 | Thấp | `start.sh --no-venv` ghép sai đường dẫn Python nên không khởi động được | Dùng đường dẫn tuyệt đối | Đóng |
| AUD-077 | Cao | Bản dựng giao diện chỉ gọi được máy chủ ở `127.0.0.1:8000` | Gọi theo địa chỉ đang mở | Đóng |
| AUD-078 | Cao | Đơn có điểm lấy bị kẹt vĩnh viễn sau khi quản lý hủy tuyến hoặc khóa rồi mở shipper | Chỉ loại hẳn người đã từ chối hoặc không phản hồi | Đóng |
| AUD-079 | Cao | Tự gán vượt tải khi xe còn hàng chưa giao | Tính tải mọi điểm chưa giao, kiểm lại trong giao dịch | Đóng |
| AUD-080 | Cao | Điểm GPS gửi bù sau khi tuyến hoàn thành bị mất | Lưu điểm đo trong thời gian chạy tuyến | Đóng |
| AUD-081 | Cao | Vị trí đã chọn trên bản đồ lấn át vị trí thật khi xét shipper | Dùng vị trí mới nhất, bỏ vị trí đã chọn khi bắt đầu tuyến | Đóng |
| AUD-082 | Cao | Cơ sở dữ liệu ở vị trí cũ lọt vào ảnh Docker và được dùng thay cho kho bền | Loại khỏi ảnh, đặt đường dẫn tường minh | Đóng |
| AUD-083 | Trung bình | Có hai cơ sở dữ liệu thì bản cũ luôn được dùng mà không cảnh báo | Chọn bản nhiều tài khoản hơn, ghi cảnh báo | Đóng |
| AUD-084 | Trung bình | Tập lệnh khởi động và Docker bỏ qua `backend/.env`; OSRM riêng không được dùng trên Windows | Đọc cấu hình trước khi đặt giá trị mặc định | Đóng |
| AUD-085 | Trung bình | Xe hỏng khi chưa lấy hàng: không có phương án, vẫn bắt đầu và nhận thêm đơn được | Trả đơn về chờ, hủy tuyến chưa chạy, kiểm xe ở mọi lối vào | Đóng |
| AUD-086 | Trung bình | Gán xe, thêm đơn và mô phỏng kiểm điều kiện ngoài giao dịch hoặc thiếu điều kiện | Dùng chung bộ kiểm, kiểm lại trong giao dịch | Đóng |
| AUD-087 | Trung bình | Gán cho shipper hết giờ làm; đơn đã từ chối vẫn xác nhận lấy hàng được; yêu cầu bị từ chối vẫn đổi trạng thái đơn | Bổ sung điều kiện, kiểm trước khi ghi | Đóng |
| AUD-088 | Trung bình | Điểm GPS bị loại vẫn đổi ETA; điểm đầu tiên không được kiểm | Không tính lại khi điểm bị loại; giới hạn 100 km cho điểm đầu | Đóng |
| AUD-089 | Trung bình | Xóa xe từng hỏng và tải trọng vô cực gây lỗi máy chủ | Gỡ tham chiếu, đặt trần tải trọng | Đóng |
| AUD-090 | Trung bình | Khách thấy giờ tới đã qua; sửa điểm giao vẫn giữ đường cũ | Báo mất tín hiệu, xóa đường đã chọn | Đóng |
| AUD-091 | Trung bình | Số liệu vận hành trong ngày mâu thuẫn; tải trọng quá khứ đổi theo xe hiện tại | Dùng chung mốc đầu ngày, lưu xe lúc xuất phát | Đóng |
| AUD-092 | Trung bình | Chuyến TRIP_101 được đếm như chuyến thật | Dành cho mô phỏng, cho chọn tuyến trong hệ thống, loại khỏi số liệu | Đóng |
| AUD-093 | Trung bình | Gán xe thất bại hiện như đã gán; giờ khởi hành ghi cứng; đơn hết hiệu lực vẫn được chọn; đề xuất cũ không mở lại được | Hiện lý do, lấy giờ hiện tại, lọc theo danh sách, mở lại từ lịch sử | Đóng |
| AUD-094 | Trung bình | Theo dõi chuyến không đổi theo tìm nhanh; chuyến hủy vẫn có ETA; Trang chủ báo không có chuyến khi lỗi mạng | Đồng bộ chuyến được mở, thêm trạng thái hủy, báo lỗi kèm thử lại | Đóng |
| AUD-095 | Trung bình | Nút quay lại và tải lại làm mất trang; quản trị không mở được trang so sánh tuyến; bảng thông báo tràn màn hình | Ghi trang vào địa chỉ, bổ sung quyền xem, cho cuộn | Đóng |
| AUD-096 | Trung bình | Cổng khách và shipper: chuông không thấy phản hồi, thông báo che nút chính, shipper không biết đơn đã bị bỏ, lời báo sau đăng ký bị cắt | Cuộn tới hộp thông báo, đưa thông báo lên trên, gửi thông báo, hiện đủ nội dung | Đóng |
| AUD-097 | Trung bình | Luật tài liệu chặn nhầm tiếng Việt; tập lệnh chuẩn bị OSRM lỗi mã hóa trên Windows | Thu hẹp mẫu, lưu tệp có dấu thứ tự byte và kiểm tự động | Đóng |
| AUD-098 | Thấp | Rào chắn ghi chú và kiến trúc còn lối vượt | Siết mẫu nhận diện, thêm kiểm thử từng lối vượt | Đóng |
| AUD-099 | Thấp | Số nguyên hoặc thời gian ngoài phạm vi gây lỗi máy chủ; mốc giờ khác múi giờ bị sắp sai | Trả 422, sắp theo thời điểm đã quy đổi | Đóng |
| AUD-100 | Thấp | Shipper đã từ chối vẫn đọc được đơn; xóa trắng số điện thoại không có tác dụng; thông báo sai giai đoạn hoặc sai trang | Chặn quyền đọc, ghi nhận giá trị trống, sửa câu theo giai đoạn | Đóng |
| AUD-101 | Thấp | Bấm đúp báo lỗi giả; hủy đơn thiếu lý do không báo; ETA cũ, kết quả tối ưu cũ và danh sách tài khoản cũ còn hiển thị | Khóa nút khi đang gửi, nêu lý do, làm mới đúng lúc | Đóng |
| AUD-102 | Thấp | Chú thích số liệu sai; tìm nhanh thiếu gõ không dấu; thiếu tên trợ năng, chế độ tối và câu hỏi lại khi xóa | Đếm đúng đoạn đường, bổ sung các phần thiếu | Đóng |
| AUD-103 | Thấp | Mô hình rủi ro ở vị trí cũ bị bỏ qua; kiểm toàn vẹn dữ liệu báo sai do kiểu xuống dòng; tài liệu mô tả sai mã trạng thái | Dò cả vị trí cũ, chuẩn hóa khi băm, sửa tài liệu | Đóng |
| AUD-104 | Cao | Thêm khoảng trắng vào tên đăng nhập là vượt giới hạn dò mật khẩu | Chuẩn hóa tên trước khi đếm số lần thử | Đóng |
| AUD-105 | Trung bình | Tuyến từ 6 điểm bỏ qua hạn giao, cả khi lập và khi tối ưu lại | Dùng bộ giải có tính trễ khi có hạn giao | Đóng |
| AUD-106 | Trung bình | Giờ tới của điểm sau có thể sớm hơn điểm trước | Chặn dưới bằng thời gian OSRM của phần đường còn lại | Đóng |
| AUD-107 | Trung bình | Quản trị không mở được các trang của quản lý, trái với mô tả vai trò | Bổ sung menu của quản lý cho quản trị | Đóng |
| AUD-108 | Trung bình | Khách không có ô nhập hạn giao nên đơn không có cảnh báo trễ | Thêm ô hạn giao không bắt buộc, nhắc khi hạn quá sát | Đóng |
| AUD-109 | Trung bình | Bắt đầu giao không bật GPS, khách không có giờ tới | Tự bật GPS sau khi bắt đầu; từ chối quyền vẫn giao được | Đóng |
| AUD-110 | Trung bình | Mỗi điểm GPS chạy mô hình hai lần, nghẽn từ khoảng 30 xe | Dự báo một lần trên một luồng | Đóng |
| AUD-111 | Trung bình | Thiếu chỉ mục theo đơn và tuyến ở các bảng con | Thêm bảy chỉ mục, tự tạo trên cơ sở dữ liệu có sẵn | Đóng |
| AUD-112 | Thấp | Phản hồi lớn không được nén | Nén phản hồi từ 1.000 byte | Đóng |
| AUD-113 | Thấp | Tài liệu ghi sức chứa đo khi không chạy mô hình; sai khoảng chặn hệ số | Bổ sung bảng đo có mô hình, sửa khoảng chặn | Đóng |
| AUD-114 | Thấp | Tuyến chưa chạy hiện câu đang tính lại ETA | Chỉ hiện khi tuyến đang chạy | Đóng |
