# So sánh các nguồn nhãn thời gian đi

Nguồn có dữ liệu: Ước tính nhập tay (741 dòng), Dự báo TomTom (2016 dòng), TomTom trực tiếp (885 dòng).

Nguồn đối chiếu: **TomTom trực tiếp**. Tỉ lệ = thời gian trung bình của nguồn ÷ nguồn đối chiếu, cùng tuyến và cùng khung giờ; 1,00 là khớp.

## Bảng 1. Quãng đường và độ lệch theo tuyến

| Tuyến | OSRM (km) | Ước tính nhập tay (km) | Dự báo TomTom (km) | TomTom trực tiếp (km) | Ước tính nhập tay / đối chiếu | Dự báo TomTom / đối chiếu |
|---|---:|---:|---:|---:|---:|---:|
| R1 | 4,94 | 5,30 | 4,96 | 4,96 | 1,41 | 0,98 |
| R2 | 3,80 | 6,60 | 3,81 | 4,16 | 1,17 | 0,88 |
| R3 | 3,94 | 5,30 | 3,54 | 3,54 | 2,48 | 0,95 |

## Bảng 2. Thời gian trung bình (phút) theo khung giờ

| Tuyến | Khung giờ | Ước tính nhập tay | Dự báo TomTom | TomTom trực tiếp |
|---|---|---:|---:|---:|
| R1 | Sáng sớm (6h) | 11,8 (n=13) | 9,6 (n=28) | 9,6 (n=12) |
| R1 | Cao điểm sáng (7-9h) | 14,8 (n=39) | 10,5 (n=84) | 10,9 (n=36) |
| R1 | Trưa (10-14h) | 14,4 (n=65) | 10,5 (n=140) | 10,6 (n=60) |
| R1 | Cao điểm chiều (15-19h) | 18,1 (n=65) | 11,7 (n=140) | 12,5 (n=60) |
| R1 | Tối (20-23h) | 15,6 (n=52) | 9,6 (n=112) | 9,6 (n=55) |
| R1 | Đêm (0-5h) | 13,5 (n=13) | 9,3 (n=168) | 9,3 (n=72) |
| R2 | Sáng sớm (6h) | 14,1 (n=13) | 10,9 (n=28) | 10,9 (n=12) |
| R2 | Cao điểm sáng (7-9h) | 15,4 (n=39) | 13,5 (n=84) | 16,0 (n=36) |
| R2 | Trưa (10-14h) | 15,7 (n=65) | 13,8 (n=140) | 16,7 (n=60) |
| R2 | Cao điểm chiều (15-19h) | 18,3 (n=65) | 16,4 (n=140) | 22,7 (n=60) |
| R2 | Tối (20-23h) | 18,6 (n=52) | 11,1 (n=112) | 12,2 (n=55) |
| R2 | Đêm (0-5h) | 15,4 (n=13) | 10,3 (n=168) | 10,3 (n=72) |
| R3 | Sáng sớm (6h) | 16,2 (n=13) | 7,7 (n=28) | 8,1 (n=12) |
| R3 | Cao điểm sáng (7-9h) | 20,2 (n=39) | 7,9 (n=84) | 8,5 (n=36) |
| R3 | Trưa (10-14h) | 19,9 (n=65) | 7,9 (n=140) | 8,0 (n=60) |
| R3 | Cao điểm chiều (15-19h) | 29,4 (n=65) | 8,7 (n=140) | 9,8 (n=60) |
| R3 | Tối (20-23h) | 22,1 (n=52) | 7,7 (n=112) | 7,7 (n=55) |
| R3 | Đêm (0-5h) | 16,3 (n=13) | 7,5 (n=168) | 7,6 (n=72) |

Nguồn TomTom trực tiếp chỉ có những giờ đã thu; ô "-" là chưa có dữ liệu.

![Thời gian đi theo giờ, mỗi nguồn](hinh6_so_sanh_nguon.png)
