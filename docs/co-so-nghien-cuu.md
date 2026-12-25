# Cơ sở nghiên cứu

Truy cập ngày 22/12/2026. Cột mức độ phân biệt nguồn đã đọc nội dung với nguồn chỉ xem được đoạn trích; nguồn loại sau không được dùng làm căn cứ duy nhất.

## 1. Định tuyến và tối ưu

| Nguồn | Mức độ | Nội dung sử dụng |
|---|---|---|
| [Hồ sơ ô tô của OSRM](https://github.com/Project-OSRM/osrm-backend/blob/master/profiles/car.lua) | Đã đọc | Cách tính tốc độ và hạn chế đường |
| [Tốc độ lịch sử, Valhalla](https://valhalla.github.io/valhalla/concepts/historical-traffic/) | Đã đọc | Mô hình tốc độ theo giờ |
| [Khớp bản đồ bằng mô hình Markov ẩn, Microsoft Research](https://microsoft.com/en-us/research/wp-content/uploads/2016/12/map-matching-ACM-GIS-camera-ready.pdf) | Đã đọc | Phương án chưa áp dụng |
| [Tùy chọn định tuyến, OR-Tools](https://developers.google.com/optimization/routing/routing_options) | Đã đọc | Đối chiếu phương pháp |
| [PyVRP, Wouda, Lan và Kool](https://arxiv.org/pdf/2403.13795) | Đã đọc | Đối chiếu chất lượng nghiệm |
| [Bài toán định tuyến xe động, Pillac và cộng sự](https://www.cirrelt.ca/DocumentsTravail/CIRRELT-2011-62.pdf) | Đã đọc | Tối ưu lại theo sự kiện |
| [Luận án của Ropke](https://backend.orbit.dtu.dk/ws/portalfiles/portal/3155278/Heuristic+and+exact+algorithms+for+vehicle+routing+problems_Ropke.pdf) | Đọc một phần | Tìm kiếm lân cận lớn, chèn theo độ tiếc |

## 2. Dự báo thời gian đến

| Nguồn | Mức độ | Nội dung sử dụng |
|---|---|---|
| [DeepETA, Uber](https://www.uber.com/en-US/blog/deepeta-how-uber-predicts-arrival-times/) | Đã đọc | Dự báo phần chênh so với máy định tuyến |
| [So sánh mô hình trong giao đồ ăn](https://arxiv.org/pdf/2503.15177) | Đã đọc | Lựa chọn mô hình theo quy mô dữ liệu |
| [LightGBM](https://lightgbm.readthedocs.io/en/latest/Features.html) | Đã đọc | Nguy cơ quá khớp khi ít dữ liệu |
| [XGBoost](https://xgboost.readthedocs.io/en/stable/tutorials/model.html), [CatBoost](https://arxiv.org/pdf/1706.09516) | Đoạn trích | Tham khảo |

## 3. Kiến trúc và vận hành

| Nguồn | Mức độ | Nội dung sử dụng |
|---|---|---|
| [MonolithFirst, Martin Fowler](https://martinfowler.com/bliki/MonolithFirst.html) | Đã đọc | Lựa chọn một khối |
| [Ngắt mạch, Microsoft](https://learn.microsoft.com/en-us/azure/architecture/patterns/circuit-breaker) | Đã đọc | Xử lý khi OSRM lỗi |
| [Nghị định 356/2025/NĐ-CP](https://vbpl.moj.gov.vn/TW/Lists/vbpq/Attachments/187276/ND.356.2025.doc) | Đọc phần đầu | Dữ liệu vị trí |

## 4. Thực tiễn ngành

| Nguồn | Mức độ | Nhận định rút ra |
|---|---|---|
| [Grab: vì sao không luôn chọn tài xế gần nhất](https://www.grab.com/inside-grab/stories/matching-driver-partners-and-riders-allocation/) | Đã đọc | Ưu tiên thời gian tới, không ưu tiên khoảng cách |
| [Grab: cải tiến ghép cặp](https://engineering.grab.com/using-real-world-patterns-to-improve-matching) | Đã đọc | Ghép cặp theo lô |
| [Be: tin tuyển dụng mảng bản đồ](https://be.com.vn/be_recruitment/associate-product-manager-map/) | Đã đọc | Chuỗi bản đồ, tìm đường, ETA |
| [Haskoning: trung tâm phân loại Shopee Xpress](https://www.haskoning.com/en/projects/data-driven-solutions-for-new-shopee-xpress-thailand-automated-sortation-centre) | Đã đọc | Mô phỏng trước khi triển khai |

Không khẳng định một doanh nghiệp dùng thuật toán cụ thể khi doanh nghiệp đó chưa công bố.

## 5. Câu hỏi còn mở

| Câu hỏi | Cách trả lời |
|---|---|
| ETA lệch bao nhiêu so với thực tế | 30–60 chuyến đo thật |
| Nguồn nhãn nào đúng: nhập tay hay TomTom | So với chuyến đo thật |
| Xe máy khác ô tô thế nào | Đo riêng bằng xe máy |
| Thời gian lấy và giao hàng thực tế | Mốc giờ sau khoảng 100 đơn |
| Độ lệch tối ưu của bộ chia đơn trên đường thật | So với PyVRP trên ma trận OSRM |
| Điều khoản sử dụng của OpenGIS và TomTom | Liên hệ nhà cung cấp |
