# Hướng dẫn làm việc trong dự án

Tệp này là rào chắn mềm: lời dặn cho mọi người và mọi công cụ tham gia sửa mã. Rào chắn cứng nằm trong `guardrails/` và chạy tự động ở cổng kiểm tra. Khi hai tầng mâu thuẫn, rào chắn cứng có hiệu lực.

## Quy tắc vàng

Sai lần thứ nhất có thể xử lý bằng lời dặn trong tệp này. Cùng một lỗi bị nhắc lần thứ hai thì phải chuyển thành luật chặn tự động: tăng `occurrences` trong `guardrails/registry.json`, viết phép kiểm tra, viết kiểm thử cho phép kiểm tra đó. Cổng kiểm tra từ chối mọi luật có từ hai lần vi phạm mà vẫn để ở mức mềm.

## Trước khi sửa

1. Trình bày vấn đề, nguyên nhân, phương án và chờ chủ dự án phê duyệt.
2. Đọc `docs/kien-truc.md` và tài liệu của tính năng liên quan.
3. Chỉ làm trên nhánh đã được chỉ định; hỏi trước khi tạo nhánh mới.

## Khi viết mã

- Mã của một tính năng nằm trọn trong `backend/logistics/features/<tính năng>` hoặc `frontend/src/features/<tính năng>`, kể cả kiểm thử.
- Không viết ghi chú hoặc docstring. Tên hàm và tên biến phải tự nói lên ý nghĩa; lý do thiết kế ghi vào `docs/quyet-dinh-thiet-ke.md`.
- Viết kiểm thử trước, xác nhận kiểm thử thất bại đúng lý do, rồi mới viết mã.
- Không thêm thư viện chạy thật, không đổi giao diện lập trình đang có, không đổi cấu trúc cơ sở dữ liệu nếu chưa được duyệt.
- Phụ thuộc mới giữa hai tính năng phải khai báo trong `guardrails/dependencies.json` và nêu lý do khi xin duyệt.
- Xóa mã không còn được gọi trong cùng lần thay đổi.

## Dữ liệu và số liệu

- Không sửa, không xóa nội dung gốc trong `data/` và `gps_data/`.
- Không đưa số liệu minh họa vào giao diện như số liệu thật. Không có dữ liệu thì hiển thị là chưa có.
- Không gọi nhãn ước tính của bản đồ là dữ liệu đo thật.
- Không tải hàng loạt ô bản đồ; tôn trọng giới hạn và ghi công của nhà cung cấp.
- Không đưa khóa truy cập, mật khẩu hoặc cơ sở dữ liệu vào kho mã.

## Khi viết tài liệu

- Dùng văn phong học thuật, câu trọn ý, mỗi thuật ngữ một nghĩa.
- Mô tả trạng thái hiện tại và quy trình. Không kể lịch sử lưu mã, không đặt nhãn phiên bản cho nội dung, không nêu công cụ sinh nội dung.
- Mỗi con số phải có nguồn hoặc lệnh tái lập.

## Trước khi báo hoàn thành

```bash
python guardrails/check.py
python guardrails/unused.py
python -m pytest guardrails -q
ruff check .
cd backend && python -m pytest -q
cd frontend && npm run lint && npm run format:check && npm run test && npm run build
```

Báo đúng kết quả của lần chạy vừa thực hiện, kể cả phần chưa kiểm được. Việc gộp thay đổi vào nhánh chính do chủ dự án quyết định.
