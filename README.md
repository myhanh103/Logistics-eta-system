# Hệ thống dự báo thời gian đến và điều phối giao hàng tại TP.HCM

Hệ thống giải ba bài toán liên kết với nhau trong giao hàng nội đô: dự báo thời gian di chuyển (ETA) bằng học máy, lựa chọn tuyến đường và phân công đơn cho đội xe, và giám sát chuyến giao theo thời gian thực để phát hiện sớm nguy cơ trễ hạn.

## Khởi động

| Hệ điều hành | Lệnh |
|---|---|
| Windows | `powershell -ExecutionPolicy Bypass -File start.ps1` |
| macOS, Linux | `bash start.sh` |
| Docker | `docker compose up --build` |

Tập lệnh khởi động tự cài thư viện, dựng giao diện và chạy máy chủ tại `http://127.0.0.1:8000`. Yêu cầu Python 3.14 và Node.js 20 trở lên. Tham số và cấu hình được trình bày trong [Vận hành](docs/van-hanh.md).

## Vai trò người dùng

| Vai trò | Phạm vi |
|---|---|
| Khách hàng | Tạo đơn, chọn đường, theo dõi đơn, giữ mã nhận hàng |
| Shipper | Nhận tuyến, gửi vị trí, xác nhận giao, báo sự cố |
| Quản lý | Điều phối, duyệt đề xuất, quản lý đội xe, giám sát |
| Quản trị | Quyền của quản lý, cùng với quản lý tài khoản |

## Tổ chức mã nguồn

```
backend/logistics/   Máy chủ: core (nền chung) và features (mỗi tính năng một thư mục)
frontend/src/        Giao diện: app (khung), features (mỗi tính năng một thư mục), shared
eta_model/           Mô hình dự báo: huấn luyện, suy luận, tệp mô hình
data/, gps_data/     Dữ liệu gốc và mã thu thập
osrm/                Máy chủ định tuyến riêng
scripts/             Công cụ đo đạc và dựng báo cáo
guardrails/          Rào chắn cứng: phép kiểm tra tự động
docs/, audit/        Tài liệu và sổ kiểm định
```

## Tài liệu

| Nhu cầu | Tài liệu |
|---|---|
| Hiểu cấu trúc và nguyên tắc phụ thuộc | [Kiến trúc](docs/kien-truc.md) |
| Hiểu vòng đời đơn, tuyến và sự cố | [Quy trình nghiệp vụ](docs/quy-trinh-nghiep-vu.md) |
| Thay đổi hệ thống đúng cách | [Quy trình phát triển](docs/quy-trinh-phat-trien.md) |
| Tích hợp với máy chủ | [Giao diện lập trình](docs/giao-dien-lap-trinh.md) |
| Nguồn gốc, chất lượng dữ liệu, cách đo chuyến thật | [Dữ liệu](docs/du-lieu.md) |
| Phương pháp và kết quả dự báo | [Mô hình dự báo ETA](docs/mo-hinh-eta.md) |
| Tối ưu tuyến và phân công | [Thuật toán](docs/thuat-toan.md) |
| Bảo mật và dữ liệu cá nhân | [Bảo mật](docs/bao-mat.md) |
| Phương pháp kiểm thử | [Kiểm thử](docs/kiem-thu.md) |
| Cài đặt, cấu hình, sao lưu | [Vận hành](docs/van-hanh.md) |
| Lý do của các lựa chọn kỹ thuật | [Quyết định thiết kế](docs/quyet-dinh-thiet-ke.md) |
| Nguồn học thuật và kỹ thuật | [Cơ sở nghiên cứu](docs/co-so-nghien-cuu.md) |
| Vấn đề đã phát hiện và cách xử lý | [Sổ kiểm định](audit/so-kiem-dinh.md) |

## Giới hạn cần nêu khi trình bày kết quả

Chưa có chuyến đo thật nào trong tập dữ liệu. Mọi nhãn thời gian là ước tính của nhà cung cấp bản đồ, vì vậy các chỉ số sai số phản ánh độ khớp với ước tính đó, không phải độ chính xác ngoài đường. Kết quả tối ưu tuyến được đo trên dữ liệu tổng hợp.

Dữ liệu bản đồ © OpenStreetMap contributors (ODbL).
