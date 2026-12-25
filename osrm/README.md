# Máy chủ OSRM riêng

Website, API multistop và script train đều cần OSRM. Mặc định repo dùng máy chủ demo
công cộng `router.project-osrm.org`: máy chủ này giới hạn lượt gọi, không cam kết hoạt động
liên tục, nên **khi demo hãy chạy OSRM riêng** theo các bước dưới đây.

Dữ liệu bản đồ: OpenStreetMap Việt Nam từ Geofabrik (đúng nguồn đề tài đã chọn), giấy
phép ODbL; ghi công "© OpenStreetMap contributors".

## Yêu cầu

- Docker Desktop, cấp **≥ 6 GB RAM** cho Docker (Settings → Resources).
- Khoảng 3 GB dung lượng trống.

## Cài đặt (một lần)

```powershell
# Windows, từ thư mục gốc repo
powershell -ExecutionPolicy Bypass -File osrm\prepare_osrm.ps1
```
```bash
# macOS / Linux
bash osrm/prepare_osrm.sh
```

Script tải `vietnam-latest.osm.pbf` vào `osrm/data/` rồi chạy osrm-extract → osrm-partition →
osrm-customize (pipeline MLD). Thư mục `osrm/data/` đã có trong `.gitignore`.

## Chạy máy chủ

```bash
docker compose -f osrm/docker-compose.yml up -d
```

Kiểm tra trên trình duyệt:
`http://127.0.0.1:5000/route/v1/driving/106.697935,10.773233;106.72195,10.79482`
→ phải trả về `"code":"Ok"`.

## Cho backend dùng OSRM riêng

Tạo file `backend/.env` (mẫu: `backend/.env.example`):

```
OSRM_BASE_URL=http://127.0.0.1:5000
```

Backend tự đọc file này khi khởi động. Script train (`eta_model/training/train_route_eta_model.py`)
đọc biến môi trường, nên trước khi train hãy đặt thêm:

```powershell
$env:OSRM_BASE_URL="http://127.0.0.1:5000"
```

## Đường riêng cho xe máy (tuỳ chọn)

Mặc định mọi xe dùng đường ô tô: không đi hẻm hẹp và có thể bị dẫn lên cao tốc. Bản đồ xe máy dùng hồ sơ
`motorbike.lua` (đi được hẻm và lối ghi `motorcycle=yes`, tránh cao tốc và đường cấm xe máy):

```powershell
powershell -ExecutionPolicy Bypass -File osrm\prepare_osrm.ps1 -Motorbike
docker compose -f osrm/docker-compose.yml --profile motorbike up -d
```
```bash
bash osrm/prepare_osrm.sh motorbike
docker compose -f osrm/docker-compose.yml --profile motorbike up -d
```

Rồi thêm `OSRM_MOTORBIKE_URL=http://127.0.0.1:5001` vào `backend/.env`. Không đặt biến này thì hệ thống chạy như cũ.

Giới hạn: tốc độ xe máy lấy theo ô tô, chặn 60 km/h, chưa đo thật; mô hình kẹt xe cũng học từ dữ liệu ô tô. Vì vậy
đường đi đúng loại xe hơn, nhưng số phút dự báo chưa được kiểm bằng chuyến xe máy thật.

Kiểm hồ sơ bằng OSRM thật trên bản đồ nhỏ tự vẽ: `pip download osrm-bindings --no-deps`, giải nén, rồi
`python osrm/test_motorbike.py <thư mục osrm/bin> <thư mục osrm/share/profiles>`.

## Cập nhật bản đồ

Xóa `osrm/data/vietnam-latest.osm.pbf` rồi chạy lại script chuẩn bị. Sau khi đổi bản đồ,
nên train lại model ETA vì thời gian OSRM tham chiếu có thể thay đổi.
