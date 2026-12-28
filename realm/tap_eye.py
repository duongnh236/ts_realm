"""👁 Tìm nút bằng hình: chụp vùng quanh chỗ dự tính, dò đúng CHỮ trên nút (hoặc hình nút X) bằng OpenCV, trả về chỗ thật của nút.

Hình mẫu (tap_words.npz, sinh bằng scripts/gen_tap_words.py) vẽ bằng chính font của game nên khỏi chụp từng nút, từng máy. Cỡ chữ
theo cỡ giao diện (tap_place), thử rộng hơn một chút để máy lạ đo lệch vẫn ra. Vị trí tính sẵn chỉ còn để khoanh vùng tìm.
Không thấy đúng chữ thì trả None: người gọi không được bấm.

Không có OpenCV (hoặc không chụp được) thì ``ready()`` là False và bot chạy cách cũ."""
from __future__ import annotations

import os

from . import tap_place as PL

try:
    import cv2
    import numpy as np
except Exception:                           # máy tính chạy test, hoặc bản app chưa đóng gói OpenCV
    cv2 = np = None

EM = 48                                     # cỡ chữ của mẫu, px
DARK = "~"
X = "✕"                                     # nút đóng bảng: hình, không phải chữ
UNIT = 1.8155                               # px của 1 đơn vị giao diện trên máy đo 2400x1080 (như tap_icon)
FINE = 1.05                                 # thu ảnh về cỡ 1 đơn vị = chừng này px: đủ nét, dò nhanh
# chữ -> cỡ chữ của game (đơn vị giao diện), nhỏ nhất và lớn nhất
# "~" đứng trước: chữ sẫm trên nền sáng (hộp hỏi), không có viền; còn lại là chữ sáng viền sẫm
WORDS = {
    "~Có": (19, 25), "~Không": (19, 25), "~Càn quét": (18, 24), "~mua thêm": (18, 24), "~Quyết Chiến": (15, 23),
    "Quét nhanh": (17, 24), "Quét VIP": (17, 24), "Mua thêm": (17, 24), "Tạo phòng": (17, 24), "Vào đơn": (17, 24),
    "Vào nhanh": (17, 24), "Bắt đầu": (17, 24), "Rời khỏi": (17, 24), "Đồng Ý": (17, 24), "Xác định": (19, 27), "Đến": (12, 19),
    "Nhận": (17, 24), "Tăng Tốc": (17, 24), "Xuất phát": (17, 24), "Hủy": (17, 23), "Chiến đấu": (17, 23),
}
SHORT = 4                                   # chữ ngắn dễ trùng với chữ khác trên màn: điểm phải cao hơn, tìm vùng hẹp hơn
SURE, SURE_MID, SURE_SHORT, SURE_X = 0.65, 0.73, 0.80, 0.80     # chữ dài, 5-6 chữ cái, ngắn, nút X
BRIGHT = 0.52                               # nút đang bị hộp khác phủ tối thì nét chữ nhạt đi: dưới mức này là không bấm được
CLOSE = 0.06                                # 2 chỗ điểm chênh nhau dưới mức này thì lấy chỗ gần nơi dự tính
_BANK = {}


def grab(x, y, w, h):
    """Ảnh xám vùng (x, y, w, h) px của màn hình, None = không chụp được."""
    from java import jclass
    v = jclass("com.fen.tsrealm.TapService").gray(int(x), int(y), int(w), int(h))
    if v is None or len(v) != w * h:
        return None
    return np.frombuffer(bytes(v), np.uint8).reshape(h, w)


def _match(im, name, k):
    """Bản đồ điểm giống của mẫu ``name`` phóng ``k`` lần trên ảnh ``im`` -> (bản đồ, rộng, cao mẫu) hoặc None."""
    g, m = bank()[name]
    w, h = max(4, round(g.shape[1] * k)), max(4, round(g.shape[0] * k))
    if h > im.shape[0] or w > im.shape[1]:
        return None
    way = cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR
    mask = (cv2.resize(m, (w, h), interpolation=way) > 127).astype(np.uint8)
    r = cv2.matchTemplate(im, cv2.resize(g, (w, h), interpolation=way), cv2.TM_CCOEFF_NORMED, mask=mask)
    r[~np.isfinite(r) | (r > 1.001)] = -1        # vùng một màu: chia cho 0
    return r, w, h


def _sizes(name):
    """Các mức phóng mẫu cho 1 đơn vị giao diện = 1 px."""
    if name == X:
        return [0.92 + 0.04 * i for i in range(5)]
    a, b = WORDS[name]
    return [s / EM for s in np.arange(a - 0.5, b + 1.0, 0.5)]


def _spots(im, name, u, sizes=None):
    """[(điểm, tâm x, tâm y, mức phóng)] các chỗ giống ``name`` nhất trong ``im`` (1 đơn vị giao diện = ``u`` px)."""
    out = []
    for z in sizes or _sizes(name):
        got = _match(im, name, z * u)
        if got is None:
            continue
        r, w, h = got
        for _i in range(3):
            _a, v, _b, (x, y) = cv2.minMaxLoc(r)
            if v < 0.4:
                break
            out.append((float(v), x + (w - 1) / 2, y + (h - 1) / 2, z))
            r[max(0, y - h // 2):y + h // 2 + 1, max(0, x - w // 2):x + w // 2 + 1] = -1
    return sorted(out, reverse=True)


def _gain(im, name, x, y, k):
    """Chữ ở (x, y) đậm nét bằng mấy phần hình mẫu (1 = sáng rõ)."""
    g, m = bank()[name]
    w, h = max(4, round(g.shape[1] * k)), max(4, round(g.shape[0] * k))
    way = cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR
    on = cv2.resize(m, (w, h), interpolation=way) > 127
    x0, y0 = round(x - (w - 1) / 2), round(y - (h - 1) / 2)
    return float(im[y0:y0 + h, x0:x0 + w][on].std() / max(1.0, cv2.resize(g, (w, h), interpolation=way)[on].std()))


def limit(name):
    return SURE_X if name == X else SURE_SHORT if len(name) <= SHORT or name[0] == DARK else SURE_MID if len(name) <= SHORT + 2 else SURE


def reach(name):
    """Tìm xa chỗ dự tính bao nhiêu mỗi phía (đơn vị giao diện)."""
    return (90, 70) if name == X else (60, 45) if len(name) <= SHORT else (120, 100)


def seek(names, fx, fy, ratio, high, look=None):
    """Tìm nút mang 1 trong các chữ ``names`` quanh chỗ dự tính (fx, fy) (tỉ lệ màn hình).
    -> ((chữ, fx, fy thật, điểm) hoặc None, chữ / điểm giống nhất để ghi nhật ký). Không chụp được: (None, None)."""
    wide = round(ratio * high)
    u = UNIT * high / PL.H * PL.grow(ratio)
    rx, ry = (max(reach(n)[i] for n in names) + e for i, e in ((0, 90), (1, 20)))    # chừa thêm nửa chiều dài chữ
    x0, y0 = max(0, int(fx * wide - rx * u)), max(0, int(fy * high - ry * u))
    x1, y1 = min(wide, int(fx * wide + rx * u)), min(high, int(fy * high + ry * u))
    im = (look or grab)(x0, y0, x1 - x0, y1 - y0) if x1 - x0 > 20 and y1 - y0 > 10 else None
    if im is None:
        return None, None
    z = min(1.0, FINE / u)
    if z < 1:
        im = cv2.resize(im, None, fx=z, fy=z, interpolation=cv2.INTER_AREA)
    cx, cy, v = (fx * wide - x0) * z, (fy * high - y0) * z, u * z
    good, top = [], ("", 0.0)
    for n in names:
        far = reach(n)
        near = [s for s in _spots(im, n, v) if abs(s[1] - cx) <= far[0] * v and abs(s[2] - cy) <= far[1] * v]
        if near and near[0][0] > top[1]:
            top = n, near[0][0]
        good += [(s, n) for s in near if s[0] >= limit(n) and _gain(im, n, *s[1:3], s[3] * v) >= BRIGHT]
    if not good:
        return None, top
    best = max(s[0] for s, _n in good)
    (score, x, y, size), name = min((g for g in good if g[0][0] >= best - CLOSE),
                                    key=lambda g: (g[0][1] - cx) ** 2 + (g[0][2] - cy) ** 2)
    other = _rival(im, name, score, x, y, size, v)
    if other:
        return None, other
    return (name, (x0 + x / z) / wide, (y0 + y / z) / high, score), (name, score)


def _rival(im, name, score, x, y, size, u):
    """Chỗ này giống chữ khác hơn chữ đang tìm thì trả (chữ đó, điểm)."""
    if name == X:
        return None
    for n in WORDS:
        if n == name or n in name or name in n or (n[0] == DARK) != (name[0] == DARK):
            continue
        g = bank()[n][0]
        w, h = g.shape[1] * size * u / 2 + 6, g.shape[0] * size * u / 2 + 6
        part = im[max(0, int(y - h)):int(y + h) + 1, max(0, int(x - w)):int(x + w) + 1]
        got = _spots(part, n, u, [size * 0.96, size, size * 1.04])
        if got and got[0][0] > score:
            return n, got[0][0]
    return None


def ready():
    return cv2 is not None and bool(bank())


def bank():
    if not _BANK and np is not None:
        try:
            with np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tap_words.npz")) as f:
                for k in f.files:
                    if k[:2] == "g:":
                        _BANK[k[2:]] = f[k], f["m:" + k[2:]]
        except (OSError, ValueError, KeyError):
            pass
    return _BANK
