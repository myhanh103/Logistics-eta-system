import os
import re

MAX_OPTIMIZE_STOPS = 5
USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,32}$")
MIN_PASSWORD_LEN = 8
DEMO_PASSWORD = "12345678"

REOPT_MIN_INTERVAL_S = float(os.environ.get("EXT_REOPT_MIN_INTERVAL_S", "300"))
REOPT_MIN_IMPROVEMENT_S = float(os.environ.get("EXT_REOPT_MIN_IMPROVEMENT_S", "60"))
REOPT_OFF_ROUTE_M = float(os.environ.get("EXT_REOPT_OFF_ROUTE_M", "400"))

DEFAULT_SERVICE_S = 120.0
GPS_LOST_AFTER_MIN = 5.0
DISPATCH_PLAN_S = float(os.environ.get("EXT_DISPATCH_PLAN_S", "2"))
DELIVERY_CODE = os.environ.get("EXT_DELIVERY_CODE", "1").strip() != "0"
RELOAD_S = 900.0
MAX_TRIPS_PER_DAY = 3
PICKUP_S = 300.0
AUTO_DISPATCH = os.environ.get("EXT_AUTO_DISPATCH", "1").strip() != "0"
ANSWER_MIN = float(os.environ.get("EXT_ANSWER_MIN", "5"))
DEFAULT_START = {"lat": 10.7769, "lng": 106.7009}
