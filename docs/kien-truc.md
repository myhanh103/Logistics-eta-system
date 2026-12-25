# Kiến trúc

## 1. Nguyên tắc tổ chức

Mã nguồn được tổ chức theo tính năng, không theo tầng kỹ thuật. Giao diện lập trình, lược đồ dữ liệu vào ra, dịch vụ và kiểm thử của một tính năng nằm trong cùng một thư mục. Cách tổ chức này giới hạn phạm vi phải đọc khi sửa một nghiệp vụ và làm cho ranh giới giữa các nghiệp vụ trở nên kiểm tra được.

Ba quy tắc cấu thành ranh giới, đều được kiểm tra tự động:

1. Tầng nền (`core`, `shared`) không phụ thuộc bất kỳ tính năng nào.
2. Một tính năng không nạp lớp giao diện lập trình của tính năng khác.
3. Phụ thuộc giữa hai tính năng phải được khai báo trong `guardrails/dependencies.json`.

## 2. Sơ đồ tổng thể

```
Trình duyệt ─ giao diện quản trị (React)      ┐
            ─ cổng khách và shipper (/ext)    ├─► FastAPI, một tiến trình
                                              ┘        │
        ┌──────────────────────┬──────────────┬────────┴───────┐
   SQLite nghiệp vụ      SQLite chuyến    Mô hình ETA      Dịch vụ ngoài
   (tài khoản, đơn,      (trạng thái      (Random Forest)  OSRM, Photon,
    tuyến, nhật ký)       theo dõi)                        Nominatim, OpenGIS
```

## 3. Máy chủ

`logistics.main:app` là điểm khởi động duy nhất. `application.py` tạo ứng dụng, `bootstrap.py` thực hiện các việc khi khởi động, `access_guard.py` kiểm quyền trên nhóm đường dẫn `/api/v1`.

| Tính năng | Trách nhiệm |
|---|---|
| `accounts` | Đăng nhập, đăng ký, tài khoản, hồ sơ shipper |
| `orders` | Đơn hàng, vòng đời đơn, khung giờ, cân nặng |
| `delivery_routes` | Tuyến giao, điểm dừng, xác nhận giao, đề xuất đổi thứ tự |
| `dispatch` | Chia đơn cho đội xe, gán tức thời, cứu đơn khi xe hỏng |
| `tracking` | Nhận GPS, ETA thời gian thực, cảnh báo trễ, xem lại chuyến |
| `routing` | Truy vấn OSRM, chọn tuyến, tối ưu thứ tự điểm |
| `fleet` | Xe, kho, đơn giá, khu vực cấm |
| `incidents` | Sự cố trên tuyến |
| `notifications` | Thông báo tới người dùng |
| `places` | Gợi ý địa điểm, tra địa chỉ, kiểm tọa độ |
| `simulation` | Mô phỏng giả định trên tuyến |
| `analytics` | Chỉ số vận hành, độ chính xác ETA, nguyên nhân trễ |
| `audit_log` | Nhật ký hành động |
| `public_site` | Số liệu trang giới thiệu, kiểm tra tình trạng |
| `portal` | Giao diện tĩnh dành cho khách và shipper |

Tầng nền `core` giữ kết nối cơ sở dữ liệu, xác thực, giới hạn tần suất, hàng đợi, sao lưu, kiểm dữ liệu vào, khóa một tiến trình và hàm hình học dùng chung.

## 4. Giao diện

`frontend/src/app` chứa khung ứng dụng, điều hướng và trạng thái chung. Mỗi thư mục trong `features` chứa trang, thành phần, lời gọi máy chủ và kiểm thử của một nghiệp vụ. `shared` chứa thành phần giao diện cơ sở, bản đồ và hàm gọi máy chủ.

Bản đồ nền chỉ phục vụ hiển thị. Mọi đường đi và thời gian đều do máy chủ tính, giao diện không tự suy ra số liệu.

## 5. Dữ liệu trạng thái

| Kho | Nội dung | Vị trí |
|---|---|---|
| Nghiệp vụ | Tài khoản, đơn, tuyến, GPS, ETA, cảnh báo, nhật ký | `backend/data/logistics_ext.db` |
| Chuyến | Trạng thái theo dõi của từng chuyến | `backend/data/trips.db` |

Kho nghiệp vụ là nguồn sự thật. Sau mỗi giao dịch ghi, kho chuyến được khớp lại từ kho nghiệp vụ bằng một thao tác lặp lại được nhiều lần mà không đổi kết quả. Nếu còn cơ sở dữ liệu ở vị trí cũ `backend/logistics_ext/core/data/logistics_ext.db`, hệ thống tiếp tục dùng tệp đó. Khi cả hai vị trí đều có tệp, hệ thống chọn tệp có nhiều tài khoản hơn và ghi cảnh báo về tệp không dùng.

## 6. Đồng thời

- Hệ thống chạy đúng một tiến trình. Trạng thái chuyến, khóa theo tuyến, bộ đếm giới hạn và hàng đợi nằm trong bộ nhớ. Máy chủ từ chối khởi động khi được yêu cầu chạy nhiều tiến trình hoặc khi tiến trình khác đang giữ khóa của cùng cơ sở dữ liệu.
- Không gọi mạng trong khi giữ khóa cơ sở dữ liệu. Kết quả tính trước giao dịch được kiểm lại trong giao dịch trước khi ghi.
- Thứ tự khóa cố định: khóa chuyến trước, khóa cơ sở dữ liệu sau. Đảo thứ tự có thể gây khóa chết.

## 7. Khoản nợ kiến trúc

Một số tính năng của máy chủ vẫn phụ thuộc lẫn nhau theo vòng, tiêu biểu là `delivery_routes`, `dispatch`, `orders` và `tracking`. Nguyên nhân là thay đổi trạng thái đơn, tuyến và cảnh báo diễn ra trong cùng một giao dịch. Các quan hệ này đã được khai báo đầy đủ nên không thể tăng thêm một cách ngầm định. Tách vòng đòi hỏi cơ chế sự kiện nội bộ, sẽ xem xét khi có nhu cầu tách tiến trình.

Tính năng `tracking` là ngoại lệ duy nhất được nạp lớp đường dẫn của tính năng khác (`analytics`, `routing`), vì nhóm `/api/v1` ghép chung dưới một đầu mối. Ngoại lệ được ghi trong rào chắn kiến trúc; tính năng khác vi phạm vẫn bị chặn.

Một số trang giao diện còn dài. Việc chia nhỏ được thực hiện khi có thay đổi nghiệp vụ trên trang đó.
