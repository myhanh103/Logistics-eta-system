# Phần mở rộng: quản lý giao hàng nhiều điểm

Gói `backend/logistics_ext` bổ sung tài khoản, khách hàng, đơn hàng, shipper, tuyến nhiều điểm, cảnh báo giao trễ và thông báo.
Nó **chạy cạnh** hệ thống ETA gốc và không sửa `app/`, `src/`, `eta_model/` hay dữ liệu; chỉ gọi các hàm công khai
(tạo chuyến, nhận GPS + tính ETA, tối ưu thứ tự giao). Hướng dẫn chạy và danh sách chức năng: `backend/logistics_ext/README.md`.

## Vị trí trong kiến trúc
```
Giao diện /ext (HTML tĩnh)  ->  /ext/api/*  (logistics_ext: tài khoản, đơn, tuyến, cảnh báo, thông báo; SQLite riêng)
                                      |  gọi hàm công khai
                                      v
                    app.api.v1 (tạo chuyến, /gps/ingest, /routes/multistop)  ->  OSRM + Random Forest ETA
```

## Phân quyền
| Thao tác | Khách | Nhân viên | Shipper | Admin |
|---|---|---|---|---|
| Đăng ký / đăng nhập | có | tạo bởi admin | tạo bởi admin | tạo bởi admin |
| Tạo, sửa (khi Mới tạo), hủy đơn của mình | có | – | – | – |
| Xác nhận, sửa, hủy đơn; phân công; xem cảnh báo và tiến độ | – | có | – | có |
| Bắt đầu giao, gửi GPS, báo giao thất bại (tuyến của mình) | – | – | có | – |
| Tạo tài khoản nhân viên/shipper | – | – | – | có |

## Đánh giá cảnh báo trễ
`scripts/eval_delay_warning.py` phát lại 30 chuyến GPS mô phỏng (6 kịch bản S01–S06), gọi đúng hàm tính ETA của hệ thống và đo
sai số ETA, precision/recall của cảnh báo, tỉ lệ bỏ sót. Kết quả: `docs/report/danh_gia_canh_bao_tre.md`.
Chạy `--offline` để đo đường ETA dự phòng; đặt `OSRM_BASE_URL` tới OSRM thật để đo đường ML.

## Kiểm thử
`cd backend && python -m pytest tests_ext -c pytest_ext.ini --cov=logistics_ext` (CI: `.github/workflows/ci-ext.yml`).

## Mô hình cảnh báo trễ bằng học máy (tùy chọn)
Hồi quy phân vị cho cảnh báo trễ, tắt mặc định: `python scripts/train_risk_model.py --offline`, rồi chạy với `EXT_RISK_MODEL=1`.
Kết quả đo và giới hạn: `docs/danh_gia_ml_dl.md`.
