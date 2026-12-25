# Quy trình phát triển

## 1. Hai tầng kiểm soát

| Tầng | Hình thức | Thời điểm tác động | Khi bị vi phạm |
|---|---|---|---|
| Rào chắn mềm | `AGENTS.md`, tài liệu trong `docs/`, lời dặn khi giao việc | Trước và trong khi viết | Người duyệt nhắc |
| Rào chắn cứng | `guardrails/`, ruff, vulture, ESLint, kiểm thử, cổng kiểm tra tự động | Trước khi gộp | Cổng kiểm tra thất bại |

Rào chắn mềm linh hoạt nhưng phụ thuộc sự chú ý. Rào chắn cứng chỉ diễn đạt được điều đo đếm được nhưng không bỏ sót. Hai tầng bổ sung cho nhau.

## 2. Quy tắc chuyển tầng

1. Lỗi xuất hiện lần đầu: ghi vào `guardrails/registry.json` với `occurrences` bằng 1, mức `soft`, và bổ sung lời dặn vào `AGENTS.md`.
2. Lỗi bị nhắc lần thứ hai: tăng `occurrences` lên 2, viết phép kiểm tra, đổi mức thành `hard`.
3. Viết kiểm thử chứng minh phép kiểm tra bắt được vi phạm và không chặn nhầm trường hợp hợp lệ.

Bước 2 được cưỡng chế: phép kiểm tra `registry` thất bại nếu một luật có từ hai lần vi phạm mà vẫn ở mức mềm, hoặc ở mức cứng mà không có phép kiểm tra. Việc đếm số lần do người duyệt thực hiện.

## 3. Luật đang có hiệu lực

| Mã | Nội dung | Tầng | Công cụ |
|---|---|---|---|
| G01 | Mã nguồn không chứa ghi chú hoặc docstring | Cứng | `comments.py`, ESLint |
| G02 | Mã của một tính năng nằm trọn trong một thư mục | Cứng | `check.py` |
| G03 | Tầng nền không phụ thuộc tính năng; không nạp lớp giao diện lập trình của tính năng khác | Cứng | `architecture.py` |
| G04 | Phụ thuộc giữa các tính năng phải được khai báo | Cứng | `architecture.py` |
| G05 | Tài liệu mô tả nghiệp vụ và quy trình | Cứng | `documents.py` |
| G06 | Không giữ mã không còn được sử dụng | Cứng | ruff, vulture, ESLint |
| G07 | Viết kiểm thử thất bại trước khi viết mã | Mềm | Người duyệt |
| G08 | Không trình bày số liệu minh họa như số liệu thật | Mềm | Người duyệt |
| G09 | Không thay đổi dữ liệu gốc | Mềm | Người duyệt |

Chỉ thị dành cho công cụ, ví dụ `noqa`, không bị coi là ghi chú.

## 4. Trình tự một thay đổi

1. **Đề xuất.** Nêu vấn đề, nguyên nhân, phương án, phạm vi ảnh hưởng và rủi ro. Chờ phê duyệt.
2. **Kiểm thử trước.** Viết kiểm thử mô tả hành vi mong muốn và xác nhận nó thất bại đúng lý do.
3. **Cài đặt.** Viết lượng mã nhỏ nhất làm kiểm thử đạt, trong thư mục của tính năng.
4. **Dọn dẹp.** Loại bỏ trùng lặp và mã thừa trong khi kiểm thử vẫn đạt.
5. **Tài liệu.** Cập nhật tài liệu liên quan. Lý do của lựa chọn ghi vào [Quyết định thiết kế](quyet-dinh-thiet-ke.md), lỗi đã sửa ghi vào [Sổ kiểm định](../audit/so-kiem-dinh.md).
6. **Kiểm tra.** Chạy toàn bộ lệnh ở mục cuối của `AGENTS.md`.
7. **Duyệt.** Mở yêu cầu gộp, chờ cổng kiểm tra đạt và chờ chủ dự án quyết định.

## 5. Thêm một tính năng

1. Tạo `backend/logistics/features/<tên>` gồm `api.py`, `schemas.py`, dịch vụ và thư mục `tests`.
2. Gắn bộ định tuyến trong `logistics/main.py`.
3. Tạo `frontend/src/features/<tên>` nếu có giao diện.
4. Khai báo phụ thuộc trong `guardrails/dependencies.json`.
5. Bổ sung một dòng vào bảng tính năng trong [Kiến trúc](kien-truc.md).
