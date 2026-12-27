# Thu thập dữ liệu TomTom trực tiếp trên VPS

`data/scripts/collect_tomtom.py --live` hỏi TomTom thời gian đi **ngay lúc chạy** cho các
tuyến R1-R3, tức là tính cả giao thông đang diễn ra (kẹt xe, sự cố). Chạy 15 phút một lần
trong vài ngày sẽ có bộ nhãn gần thực tế hơn dự báo lịch sử (`map_api_forecast`).

- Kết quả: `data/tomtom_live.csv`, `label_type = map_api_live`, `data_source = tomtom_live`.
- Dữ liệu thô (để dựng lại khi cần): `data/raw/tomtom/tomtom_live_raw.csv`.
- Mỗi lần chạy: 3 request. 15 phút/lần = 288 request/ngày, dưới mức miễn phí 2.500/ngày.
- Script train tự dùng `data/tomtom_live.csv` nếu có; nguồn này được chia train/test và có
  MAE riêng (khác `map_api_forecast` chỉ dùng để train).

## Cổng mạng

Không cần mở thêm cổng nào. VPS chỉ gọi **ra** `api.tomtom.com` (HTTPS, cổng 443); kéo file
về máy dùng SSH (cổng 22) vốn đã mở.

## 1. Cài trên VPS (Ubuntu / Debian)

```bash
sudo apt update && sudo apt install -y python3 python3-venv git
git clone https://github.com/myhanh103/Logistics-eta-system.git ~/eta
cd ~/eta
python3 -m venv .venv
.venv/bin/pip install requests pandas

# API key chỉ lưu trên VPS, không commit
echo 'TOMTOM_API_KEY=DAN_KEY_VAO_DAY' > ~/eta/.tomtom.env
chmod 600 ~/eta/.tomtom.env
```

## 2. Chạy thử một lần

```bash
cd ~/eta
set -a; . ./.tomtom.env; set +a
.venv/bin/python data/scripts/collect_tomtom.py --live
```

Kết quả đúng sẽ in thời gian từng tuyến, ví dụ `R1: 12.4 phút (trễ do giao thông 2.1 phút)`.
Lỗi `HTTP 403` = key sai hoặc chưa bật Routing API.

## 3. Đặt lịch 15 phút một lần

```bash
crontab -e
```

Thêm một dòng (đổi `/home/USER` thành thư mục home thật, xem bằng `echo $HOME`):

```
*/15 * * * * cd /home/USER/eta && set -a && . ./.tomtom.env && .venv/bin/python data/scripts/collect_tomtom.py --live >> /home/USER/eta/collect.log 2>&1
```

- Hai lần chạy không chồng nhau (script có khóa) và tuyến vừa lấy trong 10 phút sẽ được bỏ qua.
- Giờ luôn ghi theo giờ Việt Nam, VPS đặt ở đâu cũng được.

## 4. Theo dõi (mỗi ngày một lần)

```bash
tail -n 20 ~/eta/collect.log            # lần chạy gần nhất
wc -l ~/eta/data/tomtom_live.csv         # số dòng: tăng khoảng 288 mỗi ngày
grep -c "LỖI\|DỪNG" ~/eta/collect.log    # số lần lỗi
```

## 5. Dừng và kéo dữ liệu về máy

Trên VPS: `crontab -e`, xóa (hoặc thêm `#` trước) dòng đã thêm ở bước 3.

Trên máy (PowerShell hoặc Terminal, từ thư mục gốc repo):

```powershell
scp USER@IP_VPS:~/eta/data/tomtom_live.csv data/
scp USER@IP_VPS:~/eta/data/raw/tomtom/tomtom_live_raw.csv data/raw/tomtom/
```

## 6. Train lại và đánh giá

```powershell
copy eta_model\models\route_eta_model.joblib eta_model\models\route_eta_model.backup.joblib
copy eta_model\models\route_eta_model.metrics.json eta_model\models\route_eta_model.metrics.backup.json
python eta_model/training/train_route_eta_model.py
python scripts/export_report.py
```

Xem dòng `nguồn map_api_live` trong bảng 1: đây là MAE trên giao thông trực tiếp, số nên
đưa vào báo cáo. Nếu kết quả bất thường ngay trước demo, chép lại hai file `.backup` để
quay về model cũ.
