"""Hằng số cấu hình nghiệp vụ."""

import os
import re

MAX_OPTIMIZE_STOPS = 5          # bộ tối ưu thứ tự của hệ thống ETA cũ chỉ hỗ trợ tối đa 5 điểm
USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,32}$")
MIN_PASSWORD_LEN = 8

# Nối delay_risk_detector + multistop_optimizer.replan (backend/src) vào luồng GPS thật (xem
# logistics_ext/services/reopt.py). Giá trị MINH HOẠ, có thể chỉnh qua biến môi trường.
REOPT_AT_RISK_BUFFER_S = float(os.environ.get("EXT_REOPT_AT_RISK_BUFFER_S", "600"))
REOPT_MIN_INTERVAL_S = float(os.environ.get("EXT_REOPT_MIN_INTERVAL_S", "300"))
REOPT_MIN_IMPROVEMENT_S = float(os.environ.get("EXT_REOPT_MIN_IMPROVEMENT_S", "60"))
# Ngưỡng lệch tuyến để tính là "off_route" (audit 12/2026, nối tiếp phần delay_risk_detector ở
# trên): khoảng cách (m) từ GPS hiện tại đến đoạn [điểm giao gần nhất đã hoàn thành (hoặc kho nếu
# chưa giao điểm nào) -> điểm đang tới]. 400m là giả định MINH HOẠ cho giao hàng đô thị (đường
# vòng nhỏ/ùn tắc vẫn trong ngưỡng; rẽ sang hẳn tuyến khác mới vượt) — không có yêu cầu nghiệp vụ
# cụ thể nào cho con số này, chỉnh qua biến môi trường nếu cần.
REOPT_OFF_ROUTE_M = float(os.environ.get("EXT_REOPT_OFF_ROUTE_M", "400"))
