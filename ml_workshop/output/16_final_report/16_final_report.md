# Báo cáo tổng hợp quy trình xử lý dữ liệu và mô hình ETA

## 1. Mục tiêu và phạm vi
Ước tính thời gian di chuyển trên 13 tuyến cố định bằng Random Forest.
Dữ liệu gồm 10,558 nhãn ước tính/dự báo từ bản đồ, không có nhãn đo bằng phương tiện thực tế.
Đây là báo cáo kết thúc thực nghiệm trên dữ liệu lịch sử, không phải chứng nhận mô hình chạy thực tế.

## 2. Quy trình thực hiện
| step | stage | result |
| --- | --- | --- |
| 01 | Hiểu dữ liệu | Khảo sát nguồn, cột, kiểu dữ liệu, tuyến và thời gian. |
| 02 | Kiểm tra chất lượng | Kiểm tra trùng lặp, thiếu, giá trị bất thường và nguồn nhãn. |
| 03 | Làm sạch | Giữ 10,558 dòng; bỏ 6 cột thời tiết không sử dụng. |
| 04 | Kiểm định | Đạt kiểm định cấu trúc; giữ cảnh báo nghiệp vụ, không tự sửa nhãn. |
| 05 | EDA | Phân tích phân bố ETA, tuyến, thời gian, khác biệt nguồn và độ phủ. |
| 06 | Tạo đặc trưng | 7 đặc trưng cơ bản, 9 đặc trưng chu kỳ; loại target và metadata khỏi X. |
| 07 | Chia dữ liệu | Hai giao thức thời gian period và global, không trộn các tập. |
| 08 | Huấn luyện ban đầu | Random Forest và baseline, chỉ fit train. |
| 09 | Đánh giá ban đầu | Lưu dự đoán và chỉ số test lịch sử trước khi cải tiến. |
| 10 | Kiểm toán nguồn nhãn | Tách tính chất Map Estimate, TomTom Forecast, TomTom Live. |
| 11 | Rà soát tuyến | 7,196 mẫu cần đối soát; không tự động xóa hoặc sửa. |
| 12 | Cải tiến dữ liệu | Tạo các chính sách chọn nguồn, cân bằng nguồn và trọng số QC trên dev fit. |
| 13 | Huấn luyện lại | So sánh chính sách cùng tập validation theo từng nguồn. |
| 14 | Chọn và đóng băng | Chọn mô hình theo tác vụ, refit toàn bộ dữ liệu lịch sử; chưa triển khai. |
| 15 | Tổng hợp đánh giá | Tái tính chỉ số từ dự đoán đã lưu, không dự đoán mới; test mới chưa có. |
| 16 | Báo cáo cuối | Tổng hợp minh chứng, biểu đồ, giới hạn và hướng phát triển. |

## 3. Dữ liệu và chất lượng
| label_type | samples | percent | routes | first_time | last_time | median_eta_min |
| --- | --- | --- | --- | --- | --- | --- |
| map_estimate | 7657 | 72.52 | 13 | 2026-10-01 00:00:00 | 2026-10-31 23:00:00 | 24.00 |
| map_api_forecast | 2016 | 19.09 | 3 | 2026-12-07 00:00:00 | 2026-12-13 23:45:00 | 10.05 |
| map_api_live | 885 | 8.38 | 3 | 2026-12-07 20:00:29 | 2026-12-10 21:30:03 | 10.30 |

![Cơ cấu nguồn](16_source_distribution.png)

Giữ 10,558/10,558 mẫu; số cột từ 64 xuống 58.
Loại: temp_c, humidity_pct, rain_mm_h, is_raining, weather_desc, weather_code.
Số mẫu cần đối soát ở bước 11: **7,196 (68.16%)**.
Cảnh báo không đồng nghĩa mẫu sai; không tự sửa ETA, OSRM hoặc bỏ mẫu.

| route_id | samples | review_union | recorded_below_straight | distance_gap_gt20 | snap_gt100 | endpoint_only |
| --- | --- | --- | --- | --- | --- | --- |
| R1 | 1556 | 0 | 0 | 0 | 0 | 0 |
| R2 | 1556 | 717 | 0 | 653 | 0 | 0 |
| R3 | 1556 | 589 | 0 | 589 | 0 | 0 |
| R4 | 589 | 589 | 0 | 0 | 0 | 589 |
| R5 | 589 | 589 | 0 | 0 | 0 | 589 |
| R6 | 589 | 589 | 0 | 0 | 589 | 589 |
| R7 | 589 | 589 | 0 | 589 | 0 | 589 |
| R8 | 589 | 589 | 0 | 0 | 0 | 589 |
| R9 | 589 | 589 | 0 | 0 | 0 | 589 |
| R10 | 589 | 589 | 0 | 0 | 0 | 589 |
| R11 | 589 | 589 | 0 | 0 | 0 | 589 |
| R12 | 589 | 589 | 589 | 589 | 0 | 589 |
| R13 | 589 | 589 | 0 | 589 | 0 | 589 |

## 4. Đặc trưng, nhãn và chia dữ liệu
- X: route_id, osrm_distance_km, osrm_time_min, hour, day_of_week, is_peak, is_weekend.
- One-hot route_id được fit trong tập huấn luyện; không mã hóa số thứ tự tuyến.
- Nhãn đích: hệ số = ETA bản đồ / thời gian OSRM; ETA dự đoán = hệ số dự đoán × thời gian OSRM.
- Loại bỏ biến nhãn đích, nguồn nhãn, metadata và biến suy ra trực tiếp từ nhãn khỏi X.
- period: chia theo thời gian trong từng giai đoạn, không phải dự báo tương lai toàn cục.
- global: train trước test toàn cục, nhưng test chỉ bao phủ API trên 3 tuyến.
- Validation bước 13 nằm trong train lịch sử; hai giao thức không được cộng gộp.

| protocol | subset | samples | routes | label_types | first_time | last_time |
| --- | --- | --- | --- | --- | --- | --- |
| period | train | 7779 | 13 | 3 | 2026-10-01 00:00:00 | 2026-12-10 06:45:02 |
| period | test | 2779 | 13 | 3 | 2026-10-25 20:00:00 | 2026-12-13 23:45:00 |
| global | train | 8443 | 13 | 3 | 2026-10-01 00:00:00 | 2026-12-08 18:30:02 |
| global | test | 2115 | 3 | 2 | 2026-12-08 18:45:00 | 2026-12-13 23:45:00 |

## 5. Kiểm thử lịch sử – bước 09
MAE = trung bình |dự đoán − nhãn|; RMSE = căn bậc hai trung bình bình phương sai số.
Bias = dự đoán − nhãn; dương là dự đoán cao hơn nhãn. Các chỉ số sai số tính bằng phút, within_5_pct là tỷ lệ mẫu sai số không quá 5 phút.
Số liệu dưới đây tính lại từ dự đoán lưu trước refit. Không chọn mô hình cải tiến bằng tập test này.

| protocol | model | samples | mae_min | rmse_min | bias_min | within_5_pct |
| --- | --- | --- | --- | --- | --- | --- |
| period | baseline_osrm | 2779 | 10.2641 | 12.7364 | -10.2641 | 28.5714 |
| period | baseline_route_mean | 2779 | 3.3755 | 4.3292 | 0.5368 | 76.9341 |
| period | rf_basic_direct | 2779 | 4.2124 | 6.0070 | 2.5379 | 66.0309 |
| period | rf_basic_factor | 2779 | 4.1045 | 5.9002 | 2.4157 | 66.8226 |
| period | rf_cyclical_direct | 2779 | 4.3056 | 6.1175 | 2.6221 | 62.8284 |
| period | rf_cyclical_factor | 2779 | 4.1812 | 5.9685 | 2.4859 | 67.4703 |
| global | baseline_osrm | 2115 | 4.6399 | 5.9157 | -4.6399 | 62.4113 |
| global | baseline_route_mean | 2115 | 5.7122 | 6.3360 | 5.2714 | 40.1891 |
| global | rf_basic_direct | 2115 | 7.0861 | 8.2519 | 6.9214 | 36.6430 |
| global | rf_basic_factor | 2115 | 6.9499 | 8.1876 | 6.7877 | 37.5414 |
| global | rf_cyclical_direct | 2115 | 7.3357 | 8.4742 | 7.1778 | 29.9291 |
| global | rf_cyclical_factor | 2115 | 7.2152 | 8.4450 | 7.0528 | 39.6690 |

![MAE test lịch sử](16_historical_test_mae.png)

Mô hình có MAE thấp nhất theo từng test lịch sử:
| protocol | model | mae_min |
| --- | --- | --- |
| global | baseline_osrm | 4.6399 |
| period | baseline_route_mean | 3.3755 |
Do đó không thể khẳng định Random Forest gộp nguồn tốt hơn baseline ở bước 09.

## 6. Cải tiến chiến lược dữ liệu – bước 12/13
Cùng một cấu hình Random Forest và bộ đặc trưng cơ bản, thay đổi dữ liệu fit:
- pooled_control: gộp các nguồn.
- qc_weighted: giảm trọng số các mẫu có cờ cảnh báo; không xóa mẫu.
- source_balanced: cân bằng tổng trọng số theo loại nhãn.
- estimate_only, forecast_only, live_only và api_only: chọn phạm vi nguồn phù hợp tác vụ.
- QC rule: 0.25 physical impossibility; 0.5 distance/snap/raw-clean/pair conflict; 0.75 endpoint-only; else 1.0; priority in that order. Fixed hypotheses, not probabilities. Trọng số chỉ là giả thuyết thực nghiệm, không phải xác suất đúng.
- Source rule: Fit-only count balancing: N/(number of label types * count of label_type). Equal total mass per source.

MAE của ba chính sách gộp trên cùng tập validation của từng tác vụ:
| protocol | label_type | samples | pooled_control | qc_weighted | source_balanced |
| --- | --- | --- | --- | --- | --- |
| global | map_api_forecast | 105 | 7.3211 | 7.3840 | 6.1036 |
| global | map_api_live | 105 | 7.2574 | 7.4439 | 6.0514 |
| period | map_api_forecast | 192 | 6.3783 | 5.8771 | 3.9367 |
| period | map_api_live | 192 | 6.1467 | 5.6405 | 3.6488 |
| period | map_estimate | 1235 | 0.9316 | 1.1103 | 1.2157 |

## 7. Lựa chọn mô hình – bước 13/14
So sánh **trên đúng cùng validation IDs** trong từng giao thức, từng loại nhãn.
reduction_pct = 100 × (MAE RF gộp − MAE RF được chọn) / MAE RF gộp.
Không lấy tỷ lệ giảm giữa bước 09 và bước 13 vì khác tập đánh giá.

| protocol | label_type | samples | routes | selected_model | pooled_mae_min | selected_mae_min | baseline_mae_min | reduction_pct | selected_rmse_min | selected_within_5_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| global | map_api_forecast | 105 | 3 | forecast_only | 7.3211 | 0.4168 | 1.8762 | 94.3062 | 0.6687 | 100.0000 |
| global | map_api_live | 105 | 3 | api_only | 7.2574 | 1.8488 | 4.0343 | 74.5259 | 3.1568 | 89.5238 |
| period | map_api_forecast | 192 | 3 | forecast_only | 6.3783 | 0.1997 | 1.5698 | 96.8690 | 0.3896 | 100.0000 |
| period | map_api_live | 192 | 3 | api_only | 6.1467 | 0.4525 | 2.0938 | 92.6385 | 1.0678 | 98.9583 |
| period | map_estimate | 1235 | 13 | estimate_only | 0.9316 | 0.7615 | 1.8826 | 18.2611 | 1.2920 | 99.1093 |

![Cải tiến MAE validation](16_validation_improvement.png)

Giảm MAE ở validation cho thấy tách tác vụ theo nguồn là hướng phù hợp hơn cho dữ liệu này;
chưa chứng minh khả năng tổng quát hóa sau selection/refit.
Global không có validation Map Estimate nên không báo MAE cho tác vụ đó.

## 8. Mô hình cuối cùng và lưu trữ
| label_type | selected_model | fit_rows | routes | training_label_types | independent_test | status |
| --- | --- | --- | --- | --- | --- | --- |
| map_estimate | estimate_only | 7657 | 13 | map_estimate | NOT_EVALUATED | FROZEN_CANDIDATE_NOT_DEPLOYED |
| map_api_forecast | forecast_only | 2016 | 3 | map_api_forecast | NOT_EVALUATED | FROZEN_CANDIDATE_NOT_DEPLOYED |
| map_api_live | api_only | 2901 | 3 | map_api_forecast;map_api_live | NOT_EVALUATED | FROZEN_CANDIDATE_NOT_DEPLOYED |

Tham số RF: {"n_estimators": 200, "max_depth": 12, "min_samples_leaf": 5, "max_features": 1.0, "random_state": 42, "n_jobs": 2}.
Đóng băng: 2026-12-27T08:50:30.221005+00:00.
Mô hình API Only dùng cả Forecast và Live, nên các lượng mẫu huấn luyện không cộng thành tổng số mẫu duy nhất.
Bước 14 refit cả dữ liệu test cũ. Không dùng dữ liệu đã fit để tạo thêm số liệu test.
Model ở output/14_model_selection/frozen_models; không thay model website.

## 9. Kiểm tra và giới hạn
| step | pass_checks | warn_checks |
| --- | --- | --- |
| 04 | 17 | 7 |
| 06 | 14 | 0 |
| 07 | 23 | 0 |
| 08 | 40 | 0 |
| 09 | 32 | 0 |
| 10 | 14 | 7 |
| 11 | 14 | 9 |
| 12 | 52 | 2 |
| 13 | 220 | 0 |
| 14 | 96 | 0 |
| 15 | 180 | 0 |

Các kiểm tra PASS xác nhận tính nhất quán kỹ thuật trong phạm vi kiểm tra, không bảo đảm chất lượng nghiệp vụ.
- Các nhãn đều là proxy bản đồ; chưa có đối chứng bằng chuyến xe thực tế.
- Dữ liệu nguồn, tuyến và thời gian không đồng nhất; kết quả có thể chịu ảnh hưởng của khác biệt phân bố.
- Hình học tuyến, các sai lệch khoảng cách và điểm snap vẫn cần xác minh; historical Map Estimate chưa xác định phương tiện.
- Dữ liệu TomTom chỉ có 3 tuyến; không suy rộng kết quả API sang 10 tuyến còn lại.
- Validation đã được dùng để lựa chọn; tập test sau đóng băng không có do giới hạn thời gian.

## 10. Kết luận
Hoàn thành phân tích, xử lý, huấn luyện, so sánh, chọn và đóng băng mô hình ứng viên
trên dữ liệu lịch sử. Kết quả giảm MAE được ghi nhận trên tập validation cùng mẫu.
Kiểm thử độc lập sau khi đóng băng: **NOT_EVALUATED**.
Đánh giá thời gian xe thực: **NOT_AVAILABLE**.
Hướng tiếp theo: xác minh hình học tuyến, thu thập chuyến đi độc lập và đánh giá mô hình đã khóa trước triển khai.
Không điền nhãn giả, không ghi đè mô hình website, không xuất notebook.
