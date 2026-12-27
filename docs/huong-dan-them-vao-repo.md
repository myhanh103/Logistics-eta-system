# Cách thêm phần mở rộng vào repo (Git)

Giả sử bạn đã clone repo về `Logistics-eta-system/` và đã giải nén `logistics_ext_them_vao_repo.zip`.

## 1. Tạo nhánh riêng (không làm trên main)
```bash
cd Logistics-eta-system
git checkout main && git pull
git checkout -b feature/ext-quan-ly-giao-hang
```

## 2. Chép file vào đúng chỗ
Giải nén zip **ngay tại thư mục gốc repo** (thư mục chứa `backend/`, `frontend/`, `docs/`). Zip chỉ chứa file mới, không ghi đè file nào của nhóm.
- Windows (PowerShell): `Expand-Archive -Path ..\logistics_ext_them_vao_repo.zip -DestinationPath . -Force`
- macOS/Linux: `unzip ../logistics_ext_them_vao_repo.zip`

Kiểm tra chỉ có file mới: `git status` phải liệt kê toàn `Untracked files`, không có `modified`.

## 3. Chạy test trước khi commit
```bash
cd backend
pip install -r requirements.txt
OSRM_BASE_URL=http://127.0.0.1:9 python -m pytest tests_ext -q -c pytest_ext.ini --cov=logistics_ext
OSRM_BASE_URL=http://127.0.0.1:9 TRIP_DB_PATH=:memory: python -m pytest -q      # bộ test gốc vẫn phải xanh
```
PowerShell: `$env:OSRM_BASE_URL="http://127.0.0.1:9"` rồi chạy các lệnh `python -m pytest ...`.

## 4. Commit và đẩy lên GitHub
```bash
git add backend/logistics_ext backend/tests_ext backend/pytest_ext.ini .github/workflows/ci-ext.yml docs scripts
git commit -m "Thêm phần mở rộng quản lý giao hàng nhiều điểm (logistics_ext)"
git push -u origin feature/ext-quan-ly-giao-hang
```
Sau đó vào GitHub → **Compare & pull request** → nhờ một bạn trong nhóm xem rồi **Merge**. Nếu `git push` hỏi đăng nhập, dùng tài khoản GitHub của bạn (hoặc Personal Access Token).

## 5. (Tùy chọn) Sửa giao diện React
Phần sửa giao diện React nằm ở nhánh `fix/ui-ux` (4 file trong `frontend/src`); cũng có bản `ui-fixes.patch` kèm gói zip. Từ thư mục gốc repo:
```bash
git checkout -b fix/ui-ux
git apply --check ui-fixes.patch      # không in gì = áp dụng được
git apply ui-fixes.patch
cd frontend && npm ci && npm run build   # phải build thành công
cd .. && git add frontend && git commit -m "Sửa UX: nhãn tuần, giờ Việt Nam, màu rủi ro, chọn mã chuyến, lỗi bản đồ"
git push -u origin fix/ui-ux
```
Nếu `git apply` báo xung đột (file đã bị sửa sau bản của mình), mở `ui-fixes.patch` và sửa tay từng đoạn, mỗi đoạn rất ngắn.

## 6. Chạy thử
```bash
cd backend
export EXT_ADMIN_USER=admin EXT_ADMIN_PASSWORD='mật-khẩu-của-bạn'
uvicorn logistics_ext.main:app --port 8000
```
Mở http://127.0.0.1:8000/ext/ (giao diện mới) và http://127.0.0.1:8000/docs (API).
