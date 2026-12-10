import os
import sys

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
sys.path.insert(0, os.path.normpath(SRC))

# Test không ghi vào backend/data/trips.db: trạng thái chuyến chỉ giữ trong RAM
os.environ["TRIP_DB_PATH"] = ":memory:"
# Tắt cache OSRM để mỗi test thấy đúng phản hồi của máy chủ giả (test cache bật lại riêng)
os.environ["OSRM_CACHE_TTL_S"] = "0"
