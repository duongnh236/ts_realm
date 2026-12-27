"""📍 Setup nút đánh (game 2.7): vị trí các nút trong trận theo từng cỡ màn hình.

Bình thường bot tự tính (tap_place). Màn hình cỡ khác mà chạm hụt 2 lượt liền, hoặc người dùng bấm 📍, thì app vẽ các vòng tròn lên
game (KeySetup.java); người dùng kéo cho khớp nút thật rồi Lưu. Chỉ kéo vài điểm mốc (``HANDLES``), các nút giữa tự chia đều, ô trên sân tự nghiêng theo. Chưa lưu thì dùng vị trí tính sẵn
(tap_fight.layout). Lưu ở <HOME>/tap_layout.json: {"2400x1080": {mốc: [x, y]}}, x y là tỉ lệ theo màn hình thật."""
from __future__ import annotations

import json
import os

HANDLES = (("hk1", "Skill 1"), ("hk10", "Skill 10"), ("it1", "Đồ 1"), ("it8", "Đồ 8"), ("attack", "Đánh"), ("cancel", "Hủy"),
           ("u0_0", "Địch A"), ("u0_4", "Địch B"), ("u3_4", "Ta"))
ROWS = (("hk", 10), ("it", 8))
FIELD = ("u0_0", "u0_4", "u3_4")        # 3 góc sân -> phép biến đổi cho cả 20 ô


def _path():
    return os.path.join(os.environ.get("HOME") or ".", "tap_layout.json")


def _all():
    try:
        with open(_path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def size():
    """Cỡ màn hình thật lúc này, "2400x1080", kèm khung cửa sổ khi game không phủ kín."""
    from . import tap_place as PL
    from .tap_fight import _java
    try:
        high, w = int(_java("high")), PL.window()
        return "%dx%d" % (round(float(_java("ratio")) * high), high) + ("" if w is None else " cửa sổ %.3f,%.3f,%.3f,%.3f" % w)
    except Exception:
        return "2400x1080"


def fit(base, marks):
    """Vị trí mọi nút khi các mốc nằm ở ``marks``; mốc không có thì giữ như ``base``."""
    out = dict(base)
    at = {k: list(marks.get(k) or base[k]) for k, _n in HANDLES}
    for name, n in ROWS:
        a, b = at[name + "1"], at["%s%d" % (name, n)]
        for i in range(n):
            out["%s%d" % (name, i + 1)] = [a[j] + (b[j] - a[j]) * i / (n - 1) for j in (0, 1)]
    out["attack"], out["cancel"] = at["attack"], at["cancel"]
    (ox, oy), (ax, ay), (bx, by) = (base[k] for k in FIELD)
    ax, ay, bx, by = ax - ox, ay - oy, bx - ox, by - oy
    det = ax * by - ay * bx
    o, a, b = (at[k] for k in FIELD)
    for k, p in base.items():
        if k[0] == "u":
            x, y = p[0] - ox, p[1] - oy
            s, t = (x * by - y * bx) / det, (ax * y - ay * x) / det
            out[k] = [o[j] + s * (a[j] - o[j]) + t * (b[j] - o[j]) for j in (0, 1)]
    return out


def saved(key=None):
    m = _all().get(key or size())
    return m if isinstance(m, dict) else None


LOST = 0        # số lượt liền bot chạm mà game không nhận lệnh nào (tap_fight)


def known():
    """Máy này khỏi cần nhắc setup: đã lưu, hoặc vị trí tính sẵn cho cỡ màn hình này (tap_place) đang chạm trúng."""
    return saved() is not None or size() == "2400x1080" or LOST < 2


def load(base):
    m = saved()
    return fit(base, m) if m else base


def view(marks=None):
    """Cho app vẽ: các mốc và mọi điểm chạm. ``marks``: mốc đang kéo dở, None = đang dùng."""
    from . import tap_fight as TF
    base = TF.base_layout()
    lay = fit(base, marks if marks is not None else saved() or {})
    return {"ok": True, "size": size(), "saved": saved() is not None,
            "handles": [[k, n] + list(lay[k]) for k, n in HANDLES],
            "points": [list(p) for k, p in lay.items() if k != "ratio"]}


def save(marks):
    """Lưu mốc của cỡ màn hình này; ``marks`` rỗng = về vị trí tính sẵn. -> True khi ghi được."""
    d = _all()
    clean = {k: [float(marks[k][0]), float(marks[k][1])] for k, _n in HANDLES if k in marks}
    if any(not 0 <= v <= 1 for p in clean.values() for v in p):
        return False
    d[size()] = clean
    tmp = _path() + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, _path())
    except OSError:
        return False
    return True
