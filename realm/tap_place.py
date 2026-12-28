"""Đổi vị trí nút đo trên máy của Dương (2400x1080) sang màn hình cỡ khác, khỏi setup từng máy.

Giao diện game dùng Unity CanvasScaler: chuẩn 1024x768, matchWidthOrHeight 0.5 (layout.json trong pak TSCC, lấy từ
data.unity3d của game). Nên nút to nhỏ theo căn bậc hai của rộng x cao, không theo riêng chiều cao, và mỗi nút giữ nguyên
khoảng cách tới MỐC NEO của nó (giữa màn hình, góc phải dưới, ...). Tính thử công thức ở 2400x1080 thì khớp các nút đã đo tay
trong vòng 5 px (Có / Hủy, Bắt đầu, Phái, Menu, Hủy chọn đích). Neo của từng nhóm lấy từ cùng bộ layout đó; nhóm nào layout cũ không có
thì suy ra, ghi "(đoán)".

Game không phải lúc nào cũng phủ kín màn hình: cửa sổ nhỏ có thanh tiêu đề (máy ảo cloud), viền đen, tai thỏ, thanh công cụ. Mọi hàm dưới
tính trong khung game (``frame``): hỏi Android khung cửa sổ (``window``), hoặc theo số đo bằng icon của tap_fit (``learn``) khi khung đó sai.

Cảnh game (map, quân trên sân) thì khác: camera cao 600 đơn vị trên mọi máy, nên phóng theo chiều cao, tâm giữa màn hình."""
from __future__ import annotations

import json
import math
import os
import time

W, H = 2400.0, 1080.0
RATIO = W / H
MID, LOW, TOP, CORNER, RIGHT_TOP, LEFT = (0.5, 0.5), (0.5, 1), (0.5, 0), (1, 1), (1, 0), (0, 0.5)
GROUND, SMALL = "đất", "map nhỏ"        # map rộng 832 đơn vị (phó bản): camera thu lại cho vừa bề ngang

# điểm chạm không neo giữa màn hình (bảng của game đều neo giữa)
AT = {
    LOW: [(1924, 944), (724, 944), (713, 765), (919, 715), (974, 936), (974, 846), (2030, 702)]             # hộp hỏi / hộp thoại NPC nằm sát đáy
         + [(x, 936 - 91 * k) for x in (974, 1670) for k in range(3)],              # các nút của tap_event.button_at
    CORNER: [(2330, 1010), (1552, 1000), (1682, 872), (2062, 500), (2190, 630), (2330, 750), (2192, 1005),     # menu, nút trận
             (2196, 822), (2158, 822)],                                             # hàng nút của NPC
    RIGHT_TOP: [(2350, 290)],                                                       # nút Đến ở khung nhiệm vụ
    LEFT: [(354, 330)],                                                             # hộp 350 TSL (đoán)
    GROUND: [(1500, 396), (1770, 335), (1450, 510)],                                # NPC đứng trên map
}
SEE_AT = {LOW: ("hoi", "hoiquet", "hoimua", "hopboss", "chon", "chon1"), CORNER: ("menu", "noi_npc", "noi_nguoi", "noi_ld"),
          RIGHT_TOP: ("den",), LEFT: ("hop350",)}
_POINT = {p: a for a, ps in AT.items() for p in ps}
_SEE = {n: a for a, ns in SEE_AT.items() for n in ns}


_SLIP = {}                              # cách bày -> bảng đang mở nằm lệch chỗ tính bao nhiêu (tỉ lệ màn hình), tap_eye.settle đo
_FITS = None                            # tỉ lệ màn hình -> [trái, trên, rộng, cao của khung game (0..1 màn hình), hệ số cỡ giao diện]


def _path():
    return os.path.join(os.environ.get("HOME") or ".", "tap_fit.json")


def fits():
    global _FITS
    if _FITS is None:
        try:
            with open(_path(), encoding="utf-8") as f:
                _FITS = {k: [float(n) for n in v] for k, v in json.load(f).items() if len(v) == 5}
        except (OSError, ValueError, TypeError, AttributeError):
            _FITS = {}
    return _FITS


_WINDOW = [0.0, None]                   # (lúc hỏi, khung Android trả lần cuối)


def window():
    """Khung cửa sổ game theo Android, (trái, trên, rộng, cao) theo tỉ lệ màn hình, None = phủ kín hoặc không hỏi được. Hỏi lại mỗi
    giây vì người dùng kéo / đổi cỡ cửa sổ lúc nào cũng được."""
    now = time.monotonic()
    if now - _WINDOW[0] > 1.0 or not _WINDOW[0]:
        got = _WINDOW[1]                    # hỏi hụt (game vừa mất tiêu điểm) thì giữ khung lần trước
        try:
            from java import jclass
            svc = jclass("com.fen.tsrealm.TapService")
            v = svc.window()
            if v is not None:
                x, y, w, h = (int(n) for n in v)
                high = int(svc.high())
                wide = round(float(svc.ratio()) * high)
                got = (x / wide, y / high, w / wide, h / high)
                if max(abs(a - b) for a, b in zip(got, (0, 0, 1, 1))) < 0.004:
                    got = None
        except Exception:
            pass
        _WINDOW[:] = [now, got]
    return _WINDOW[1]


def key(ratio):
    """Tên của cách bày hiện giờ: tỉ lệ màn hình và khung cửa sổ game."""
    w = window()
    return "%.3f" % ratio + ("" if w is None else "|%.3f,%.3f,%.3f,%.3f" % w)


def measured(ratio):
    """Khung game đã đo bằng icon trên màn hình (và cửa sổ) này, None = chưa đo."""
    return fits().get(key(ratio))


def learn(ratio, fit):
    fits()[key(ratio)] = [round(float(n), 5) for n in fit]
    try:
        with open(_path() + ".tmp", "w", encoding="utf-8") as f:
            json.dump(_FITS, f)
        os.replace(_path() + ".tmp", _path())
    except OSError:
        pass


def frame(ratio):
    """(trái, trên, rộng, cao, hệ số cỡ) của khung game."""
    return measured(ratio) or (window() or (0.0, 0.0, 1.0, 1.0)) + (1.0,)


def shape(ratio):
    """Rộng / cao của khung game (bằng ``ratio`` khi game phủ kín màn hình)."""
    _x, _y, w, h, _z = frame(ratio)
    return ratio * w / h


def grow(ratio):
    """Giao diện to gấp mấy lần so với máy đo, khi 2 màn hình cao bằng nhau."""
    _x, _y, _w, h, z = frame(ratio)
    return math.sqrt(shape(ratio) / RATIO) * h * z


def point(x, y):
    return _POINT.get((x, y), MID)


def seen(name):
    return _SEE.get(name, MID)


def slip(ratio, move=None):
    """Bảng của game (neo giữa) lệch bao nhiêu so với chỗ tính; ``move``: ghi số đo mới."""
    if move is not None:
        _SLIP[key(ratio)] = move
    return _SLIP.get(key(ratio), (0.0, 0.0)) if _SLIP else (0.0, 0.0)


def back(fx, fy, ratio, at=MID):
    """Ngược của ``place``: điểm (fx, fy) trên màn hình -> (x, y) của máy đo."""
    x0, y0 = place(0, 0, ratio, at)
    x1, y1 = place(W, H, ratio, at)
    return (fx - x0) / (x1 - x0) * W, (fy - y0) / (y1 - y0) * H


def place(x, y, ratio, at=MID):
    """Điểm (x, y) trên màn 2400x1080 -> tỉ lệ (0..1) theo rộng / cao của màn hình có rộng / cao = ``ratio``."""
    left, top, w, h, _z = frame(ratio)
    k = h if at == GROUND else h * shape(ratio) / RATIO if at == SMALL else grow(ratio)
    ax, ay = MID if at in (GROUND, SMALL) else at
    dx, dy = slip(ratio) if at == MID else (0.0, 0.0)
    return dx + left + ax * w + (x - ax * W) / H * k / ratio, dy + top + ay * h + (y - ay * H) / H * k


def bare(fx, fy, ratio, chat=True):
    """Chỗ này là đất, không có nút hay khung chat của game đè lên (chat: nửa trái màn hình, sát đáy)."""
    left, top, w, h, _z = frame(ratio)
    k, x, y, wide, high = grow(ratio), (fx - left) * ratio * H, (fy - top) * H, w * ratio * H, h * H
    return (420 * k - 1 <= x <= wide - 470 * k + 1 and 210 * k - 1 <= y <= high - 210 * k + 1
            and not (chat and x < wide / 2 and y > high - 480 * k))
