# Cấu trúc mã chuẩn của dự án

## 1. Sơ đồ thư mục (đích)
```
Logistics-eta-system/
├─ backend/
│  ├─ app/                  Hệ thống ETA gốc (FastAPI): api/v1, schemas, services      [giữ nguyên]
│  ├─ src/                  Mã dùng chung: mô hình, đặc trưng, OSRM, lưu chuyến       [giữ nguyên]
│  ├─ tests/                Bộ test gốc                                                [giữ nguyên]
│  ├─ logistics_ext/        PHẦN MỞ RỘNG (mới), chia tầng:
│  │   ├─ core/             cấu hình, lỗi, CSDL SQLite, bảo mật, rate limiting (ratelimit.py), hàng đợi tin nhắn (queue.py)
│  │   ├─ adapters/         cầu nối duy nhất tới app/ (legacy_eta.py)
│  │   ├─ services/         nghiệp vụ: đơn, tuyến, cảnh báo, thông báo, tài khoản, idempotency.py
│  │   ├─ schemas/          mô hình Pydantic vào/ra
│  │   ├─ api/              router mỏng, kiểm quyền
│  │   ├─ web/              giao diện /ext (html, js, css)
│  │   └─ main.py           điểm khởi chạy: uvicorn logistics_ext.main:app
│  ├─ tests_ext/            test của phần mở rộng
│  └─ pytest_ext.ini
├─ frontend/                React (Vite): pages, components, services                  [giữ nguyên; sửa UX bằng ui-fixes.patch]
├─ eta_model/  data/  gps_data/                                                        [dữ liệu và mô hình gốc, không đụng]
├─ scripts/                 eval_delay_warning.py (đánh giá cảnh báo trễ), các script gốc
├─ docs/                    extension.md, cau-truc-du-an.md, report/danh_gia_canh_bao_tre.*
└─ .github/workflows/       ci.yml (gốc), ci-ext.yml (mới)
```

## 2. Quy tắc phụ thuộc (một chiều)
`api → services → core / adapters → app/ + src/`
- `api/` chỉ: nhận request, kiểm vai trò, gọi một hàm trong `services/`, trả kết quả. Không viết SQL.
- `services/` chứa luật nghiệp vụ và SQL. Không import FastAPI Request/Response.
- `adapters/legacy_eta.py` là nơi duy nhất `import app...`. Hệ thống cũ đổi thì chỉ sửa một file.
- `core/` không import tầng nào khác của gói.

## 3. Quy ước
- Tên file/hàm: snake_case, lỗi nghiệp vụ ném `ExtError(status, detail)`, thông báo cho người dùng bằng tiếng Việt.
- Thời gian lưu UTC (ISO 8601), chỉ đổi sang giờ Việt Nam khi hiển thị.
- Mỗi tính năng mới: thêm test trong `tests_ext/`; CI yêu cầu độ phủ ≥ 85% cho `logistics_ext`.
- Không commit `*.db`, `.env`, `__pycache__` (đã có `logistics_ext/data/.gitignore`).
- Nhánh: `feature/<tên>`; commit nhỏ, thông điệp nói rõ làm gì; mở Pull Request thay vì đẩy thẳng lên `main`.

## 4. Chưa chuyển file của nhóm
Cấu trúc đích ở trên **không yêu cầu di chuyển** `app/`, `src/`, `frontend/`. Nếu nhóm muốn gom về một điểm khởi chạy duy nhất, làm riêng một Pull Request sau và chạy lại 376 test gốc.
