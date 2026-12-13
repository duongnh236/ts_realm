"""Nhật ký TS Legend ghi ra file (Phó bản / Boss · Ải · Tháp · Boss TG / 2K) để còn sau khi app khởi động lại / cập nhật;
nút 📤 gom file này vào zip. ~2 MB mỗi file, giữ 1 file cũ (.1)."""
import os
import threading
import time

_LOCK = threading.Lock()
MAX = 2 * 1024 * 1024


def path():
    d = os.path.join(os.environ.get("HOME") or ".", "legend_logs")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "legend.log")


def write(kind, line):
    try:
        with _LOCK:
            p = path()
            if os.path.exists(p) and os.path.getsize(p) > MAX:
                os.replace(p, p + ".1")
            with open(p, "a", encoding="utf-8") as f:
                f.write("%s [%s] %s\n" % (time.strftime("%m-%d"), kind, line))
    except Exception:
        pass


def read_all():
    out = []
    p = path()
    for q in (p + ".1", p):
        try:
            with open(q, encoding="utf-8") as f:
                out.append(f.read())
        except OSError:
            pass
    return "".join(out)
