# Nghiệm thu 4.6 — Theo dõi chuyến giao hàng

Patch này được tạo từ các blob gốc của commit `4ceb31bd0909fbf03d96f6185f085419bee23bc2` (merge PR #9). Không thay đổi thuật toán định tuyến, dữ liệu, model, SQLite, schema hoặc API backend. Các trường ETA, GPS, risk, stops đã có trong API trạng thái chuyến được dùng trực tiếp.

## 1. Chạy kiểm thử trước khi merge

Từ thư mục gốc repo (PowerShell, đã kích hoạt .venv):

```powershell
cd backend
python -m pytest -q
cd ..\frontend
node --test tests/liveTrackingStatus.test.mjs
npm run build
cd ..
```

Mốc backend trước patch: 337 passed. Patch không thêm pytest backend. Frontend có 10 unit test mới, chạy bằng Node 22, không cần cài thư viện test. Unit test không thay thế kiểm thử giao diện thật.

## 2. Checklist trên trình duyệt

Chạy hệ thống bằng `powershell -ExecutionPolicy Bypass -File .\start.ps1 -NoOsrm` từ root. Nếu server cũ còn chạy, dừng chúng trước. Mở URL được script thông báo.

| Mã | Thao tác | Kết quả cần quan sát |
|---|---|---|
| 4.6.1 | Mở Theo dõi chuyến, chọn TRIP_101 hoặc chuyến vừa tạo | Hiện ID xe, tọa độ trên bản đồ, thời điểm GPS cuối; nếu chưa có GPS thì ghi rõ |
| 4.6.2 | Giao nhiều điểm → Tối ưu → Tạo chuyến và theo dõi → Phát lại | Marker xe và tuyến còn lại cập nhật, điểm tiếp theo được đổi khi giao xong; marker cũ/có dữ liệu chưa xác minh có màu khác; tuyến fallback ghi là ước lượng |
| 4.6.3 | DevTools Network, thử Slow 3G; đổi mã chuyến trong khi GET chạy; thử Offline rồi Online hoặc tắt/bật backend | Không chồng GET trạng thái cùng một chuyến; request cũ bị hủy khi đổi chuyến; đang tải/lỗi API/timeout/mất kết nối được phân biệt; dữ liệu cuối giữ lại khi cùng chuyến lỗi; tự thử lại khi API phục hồi |
| 4.6.3 | Gửi GPS mô phỏng, dừng cập nhật hơn 60 giây mà chưa giao xong | GPS mô phỏng cũ, cảnh báo ETA/vị trí dựa trên dữ liệu cuối. Với GPS ngoài trang dùng timestamp thiết bị; giờ tương lai không gắn nhãn GPS mới |
| 4.6.4 | Gửi GPS khi còn điểm giao; so giờ đến với timestamp GPS + số phút ETA | Hiện ETA, giờ dự kiến đến (giờ Việt Nam), GPS cuối, lần lấy trạng thái thành công, nguồn ML/OSRM/fallback. Khi GPS cũ ghi rõ là ước tính tại GPS cuối |
| 4.6.5 | Tạo các chuyến có deadline rộng, sát ETA (< 5 phút dự phòng), và nhỏ hơn ETA; gửi GPS khi còn cách điểm giao | Đối chiếu delay_risk trong Network/Swagger với nhãn Đúng giờ/Có nguy cơ trễ/Trễ; từng đơn có nhãn Đã giao/Điểm tiếp theo/Chờ giao |
| 4.6.6 | Mở lại Giao thông, đổi bộ lọc; So sánh tuyến, tìm tuyến; Giao nhiều điểm, tối ưu và tạo chuyến | Các màn hình cũ vẫn thao tác được; chạy lại toàn bộ pytest |
| 4.6.7 | DevTools Device Toolbar thử 390px, 768px và desktop; phát lại chuyến 3 điểm đến hết | Không có cuộn ngang toàn trang, nút dùng được, bản đồ thấy xe, 3/3 điểm đã giao, COMPLETED và ETA 0 |

## 3. Quy ước và giới hạn

- Polling: đợi GET trước kết thúc rồi 10 giây mới gọi định kỳ tiếp. GET có timeout 15 giây; làm mới thủ công và cập nhật sau GPS dùng cùng bộ điều phối.
- Giờ đến dự kiến = timestamp GPS cuối + ETA do backend trả về; đây không phải đồng hồ đếm ngược hay thời điểm tính ETA riêng của server. Giờ lấy trạng thái thành công khác giờ GPS.
- GPS thực: cũ khi timestamp cách giờ trình duyệt hơn 60 giây; cần đồng bộ đồng hồ thiết bị. GPS mô phỏng gửi từ trang này: xét hơn 60 giây từ lúc POST thành công (chỉ trong phiên trang hiện tại). Sau tải lại trang, API hiện không có cờ lưu nguồn GPS mô phỏng; timestamp tương lai được gắn nhãn riêng, không suy đoán chắc chắn nguồn GPS.
- Nguồn ETA là nguồn dự báo, không phải nguồn GPS. TomTom Live thu thập dữ liệu để huấn luyện/đánh giá, không phải GPS xe giao hàng.
- Kiểm tra UI, responsive, E2E và build trên repository đầy đủ trước khi commit; không đánh dấu hoàn tất nghiệm thu chỉ dựa trên unit test.
