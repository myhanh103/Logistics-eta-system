# Rà soát thuật toán: chỗ nào nên dùng học máy / học sâu

Tất cả số liệu dưới đây do chạy thật trên dữ liệu của nhóm (script trong `scripts/`). Không sửa mô hình, dữ liệu hay mã gốc.

## 1. Kết luận ngắn
| Thành phần | Hiện tại | Dùng ML/DL được không | Đã làm |
|---|---|---|---|
| Hệ số kẹt xe (ETA = OSRM × hệ số) | Random Forest, 6 đặc trưng | **Đổi thuật toán không có lợi.** Học sâu (MLP) kém hơn. Nút thắt là dữ liệu: 3 tuyến, nhãn phần lớn là ước tính của bản đồ | Đo và ghi lại (mục 2) |
| Cảnh báo trễ | Ngưỡng cố định: `at_risk` khi dư địa < 5 phút | **Có: hồi quy phân vị** cho ETA ở mức tin cậy cao | Cài đặt, tắt mặc định (mục 3) |
| Cộng 4 phút khi xe chậm (<10 km/h) | Hằng số viết tay | Có, nhưng cần dữ liệu GPS đo thật có nhãn kẹt xe | Chưa làm, cần dữ liệu |
| ETA dự phòng khi OSRM lỗi (25 km/h × 1.3) | Hằng số | Có thể học, nhưng chỉ có GPS mô phỏng: học trên đó là học lại chính bộ mô phỏng | Chưa làm |
| Bộ tối ưu thứ tự giao (≤ 5 điểm) | Vét cạn trên ma trận thời gian OSRM tĩnh | Không cần ML để tìm thứ tự (vét cạn đã tối ưu). Có thể dùng model hệ số kẹt xe để nhân ma trận theo giờ xuất phát | Đề xuất, chưa làm vì phải sửa mã gốc |
| Chọn tuyến (route_selector) | Luật so sánh ETA | Không cần | – |

## 2. So sánh thuật toán cho hệ số kẹt xe
`python scripts/compare_eta_models.py` (cùng dữ liệu, cùng cách chia thời gian và cách tính MAE như `train_route_eta_model.py`; tái hiện đúng MAE 1.14 phút của nhóm).

| Thuật toán | MAE chia theo thời gian (phút) | MAE tuyến chưa thấy R1 / R2 / R3 |
|---|---|---|
| Random Forest (hiện tại) | **1.14** | 7.97 / 3.29 / 6.60 |
| Extra Trees | 1.18 | 8.97 / 3.93 / 7.33 |
| Gradient Boosting (HistGB) | 1.17 | 8.59 / 3.06 / 6.68 |
| Gradient Boosting (sklearn) | 1.28 | 8.73 / 3.12 / 7.39 |
| Mạng nơ-ron 2×32 (MLP) | 1.97 | 8.83 / 5.77 / 4.06 |
| Hồi quy tuyến tính (Ridge) | 3.34 | 2.98 / 24.2 / 5.79 |
| Hằng số (hệ số trung vị) | 6.38 | 2.74 / 8.69 / 6.94 |

Điều rút ra:
- Random Forest đã là lựa chọn tốt. Mạng nơ-ron không thắng: 3 642 dòng và 6 đặc trưng quá ít cho học sâu.
- **Điểm yếu thật nằm ở tuyến chưa thấy.** Khi bỏ hẳn tuyến R1, mọi mô hình (kể cả RF) sai 8–9 phút, trong khi hằng số chỉ sai 2.74 phút. Chỉ có 3 tuyến nên mô hình không học được quy luật chung. Cách cải thiện là **thêm tuyến và dữ liệu đo thật**, không phải đổi thuật toán.
- Nhãn `map_estimate`/`map_api_forecast` là ước tính của bản đồ; MAE 1.14 phút là sai số so với ước tính đó, chưa phải so với thực tế.

## 3. Cải tiến đã cài: cảnh báo trễ có xét độ bất định
Quy tắc cũ coi ETA 40 phút và ETA 5 phút như nhau (đều chỉ so với 5 phút dư địa). Mô hình mới (`logistics_ext/ml/risk_model.py`) dùng hồi quy phân vị (HistGradientBoosting, loss=quantile, q=0.85) từ ETA, quãng còn lại, tốc độ, giờ, số điểm còn lại và cờ xe chậm. Cảnh báo `at_risk` khi giờ đến ở phân vị 0.85 vượt deadline; mức `late` giữ nguyên.

Đánh giá (`python scripts/eval_risk_model.py --offline`, 2 390 lần nhận GPS, 30 chuyến, đánh giá chéo): hạn thay đổi = giờ tới thật + k phút.

| | Quy tắc cũ | Hồi quy phân vị |
|---|---|---|
| MAE ETA điểm (phút) | 3.46 | 2.06 |
| Phát hiện trễ (k < 0), gộp | 0.896 | **0.933** |
| Báo nhầm (k ≥ 0), gộp | 0.293 | **0.200** |
| Cùng mức báo nhầm 0.195: recall | 0.853 (phải đặt ngưỡng 3.5 phút) | **0.933** |

Kết quả giữ nguyên khi tách tập theo kịch bản (bỏ hẳn kịch bản khi kiểm tra): recall 0.927, báo nhầm 0.200.

Giới hạn cần biết trước khi tin con số:
1. Dữ liệu là GPS **mô phỏng**, và trong môi trường đo OSRM tắt nên ETA là đường dự phòng thô. Phần giảm MAE 3.46 → 2.06 có thể một phần do model học sửa độ lệch của ETA dự phòng. Trên ETA của model ML thật, mức cải thiện có thể nhỏ hơn.
2. Phân vị 0.85 thực tế phủ 0.81 (mục tiêu 0.85): hơi lạc quan.
3. Thử khoảng tin cậy conformal cho ETA của model hệ số kẹt xe: phủ thực tế chỉ 0.65–0.81 khi mục tiêu 0.8–0.9, vì sai số lúc huấn luyện (0.6 phút) nhỏ hơn sai số tập kiểm tra theo thời gian (1.3 phút). Không nên công bố "khoảng tin cậy 90%" từ dữ liệu hiện có; cần sai số trên dữ liệu đo thật.

Cách dùng: `python scripts/train_risk_model.py --offline` rồi chạy server với `EXT_RISK_MODEL=1`. Thiếu file model hoặc model lỗi thì tự quay về quy tắc cũ. Mặc định tắt.

## 4. Việc nên làm tiếp (theo thứ tự lợi ích)
1. Thu **dữ liệu đo thật** (GPS thật, giờ tới thật) ở ít nhất 10–20 tuyến, rồi huấn luyện lại cả hai mô hình. Đây là cách duy nhất cải thiện tuyến chưa thấy và kiểm chứng cảnh báo trễ.
2. Chạy lại `eval_risk_model.py` không dùng `--offline` trên máy có OSRM để đo đúng đường ETA của model ML.
3. Nhân ma trận thời gian của bộ tối ưu với hệ số kẹt xe theo giờ xuất phát (cần sửa `plan_multistop_route`, nên làm trong một Pull Request riêng).
4. Chỉ cân nhắc học sâu (LSTM/Transformer cho chuỗi GPS) khi có hàng chục nghìn chuyến đo thật; với dữ liệu hiện tại không có cơ sở.
