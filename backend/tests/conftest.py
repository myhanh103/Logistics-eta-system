import os
import sys

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
sys.path.insert(0, os.path.normpath(SRC))

# Test không ghi vào backend/data/trips.db: trạng thái chuyến chỉ giữ trong RAM
os.environ["TRIP_DB_PATH"] = ":memory:"
