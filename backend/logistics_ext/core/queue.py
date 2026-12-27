"""Hàng đợi tin nhắn trong tiến trình (message queue), xử lý bằng một luồng nền.

Mục đích: tách việc "giao" thông báo (gửi qua kênh ngoài: email/app di động...) ra khỏi luồng xử
lý request chính. Request tạo thông báo chỉ cần ghi 1 dòng vào bảng `notifications` (nhanh) rồi
đẩy việc giao vào hàng đợi; một luồng nền xử lý việc giao đó độc lập, không làm chậm response.

Đây là hàng đợi trong bộ nhớ (`queue.Queue`), đủ minh hoạ đúng khái niệm và đủ dùng cho một tiến
trình backend. Nếu sau này chạy nhiều instance phía sau load balancer thì cần hàng đợi dùng chung
ngoài tiến trình (RabbitMQ/Kafka/Redis Streams...) vì mỗi instance có hàng đợi riêng của nó.

Giới hạn đã biết: job được đẩy vào hàng đợi ngay khi gọi `enqueue()`, kể cả khi lệnh gọi đó đang ở
trong một `db.tx()` chưa commit xong. Nếu giao dịch đó sau đó bị rollback, job đã enqueue vẫn chạy
nhưng không còn dữ liệu để cập nhật (không gây lỗi, chỉ là một job vô ích) — chấp nhận được ở quy
mô đồ án; hệ thống lớn cần cơ chế "chỉ enqueue sau khi transaction commit thành công".
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Any, Callable, Optional

logger = logging.getLogger("logistics_ext.queue")


class BackgroundQueue:
    """Hàng đợi FIFO xử lý bởi 1 luồng nền (worker)."""

    def __init__(self, delay_s: float = 0.0):
        self._q: "queue.Queue[tuple]" = queue.Queue()
        self._delay_s = delay_s
        self._stop = threading.Event()
        self._worker = threading.Thread(target=self._run, daemon=True, name="logistics-ext-queue-worker")
        self._worker.start()

    def enqueue(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        """Đưa một việc (hàm + tham số) vào hàng đợi, xử lý sau bởi luồng nền."""
        self._q.put((fn, args, kwargs))

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                fn, args, kwargs = self._q.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                if self._delay_s:
                    time.sleep(self._delay_s)  # mô phỏng độ trễ gửi qua kênh ngoài (email/push...)
                fn(*args, **kwargs)
            except Exception:
                logger.exception("Lỗi khi xử lý job nền trong hàng đợi")
            finally:
                self._q.task_done()

    def wait_until_empty(self, timeout: Optional[float] = 5.0) -> bool:
        """Chờ hàng đợi xử lý hết các job đã nhận tới thời điểm gọi. Dùng trong test để kiểm tra
        kết quả xử lý ngầm một cách xác định (không đoán thời gian chờ bằng sleep).
        Trả về True nếu đã xử lý hết trước khi hết `timeout`, False nếu còn job dang dở."""
        deadline = None if timeout is None else time.monotonic() + timeout
        while self._q.unfinished_tasks > 0:
            if deadline is not None and time.monotonic() >= deadline:
                return False
            time.sleep(0.01)
        return True

    def size(self) -> int:
        return self._q.qsize()
