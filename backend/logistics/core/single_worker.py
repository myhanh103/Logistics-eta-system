from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path
from typing import IO, Mapping, Optional, Sequence

_MSG = ("Hệ thống chỉ hỗ trợ chạy 1 tiến trình (worker): trạng thái chuyến, khoá, giới hạn tần suất và hàng đợi "
        "thông báo nằm trong bộ nhớ của tiến trình. {why} Hãy chạy lại với 1 worker (bỏ --workers/WEB_CONCURRENCY) "
        "— xem docs/van-hanh.md, mục 5.")


def requested_workers(environ: Mapping[str, str], argv: Sequence[str]) -> int:
    n = 1
    wc = (environ.get("WEB_CONCURRENCY") or "").strip()
    if wc.isdigit():
        n = max(n, int(wc))
    for i, arg in enumerate(argv):
        m = re.fullmatch(r"(?:--workers|-w)(?:=?(\d+))?", arg)
        if not m:
            continue
        val = m.group(1) or (argv[i + 1] if i + 1 < len(argv) else "")
        if val.isdigit():
            n = max(n, int(val))
    return n


LOCK_WAIT_S = 5.0


def _try_lock(f: IO) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def acquire_lock(db_path: str, wait_s: float = LOCK_WAIT_S) -> IO:
    lock_path = Path(f"{db_path}.lock")
    f = open(lock_path, "a+")
    deadline, delay = time.monotonic() + wait_s, 0.05
    while not _try_lock(f):
        if time.monotonic() >= deadline:
            f.close()
            raise RuntimeError(_MSG.format(
                why=f"Đã có một tiến trình khác đang dùng CSDL {db_path} (khoá {lock_path})."))
        time.sleep(min(delay, max(0.0, deadline - time.monotonic())))
        delay = min(delay * 2, 0.5)
    return f


def release_lock(f: Optional[IO]) -> None:
    if f is None:
        return
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    finally:
        f.close()


def ensure_single_worker(db_path: str, environ: Mapping[str, str] = os.environ,
                         argv: Sequence[str] = sys.argv) -> Optional[IO]:
    n = requested_workers(environ, argv)
    if n > 1:
        raise RuntimeError(_MSG.format(why=f"Đang cấu hình {n} worker."))
    if db_path == ":memory:" or "pytest" in sys.modules:
        return None
    return acquire_lock(db_path)
