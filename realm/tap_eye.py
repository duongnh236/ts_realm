"""👁 Tìm nút bằng hình: chụp vùng quanh chỗ dự tính, dò đúng CHỮ trên nút (hoặc hình nút X) bằng OpenCV, trả về chỗ thật của nút.

Hình mẫu ghép từ các chữ cái vẽ bằng chính font của game (tap_words.npz, sinh bằng scripts/gen_tap_words.py) nên tìm được mọi chữ, kể cả
tên nút server gửi, khỏi chụp từng nút, từng máy. Cỡ chữ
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
    "Vào": (13, 18), "~40 NPC": (14, 19), "~18 Tầng Địa Ngục": (14, 19), "~18 Tầng Thiên Đường": (14, 19), "~Đường Thiên Giới": (14, 19), "~Đường Địa Ngục": (14, 19),
    "~Vượt Tam Giới 20 Cửa": (14, 19), "~Vực Sâu Địa Tầng": (14, 19), "~Tháp Luân Hồi": (14, 19), "~Boss TG": (14, 19),
    "~Boss Đặc Biệt": (14, 19), "~Thách đấu": (15, 20), "~Tự đánh": (15, 20), "Nói": (17, 23), "K.Bạn": (15, 23), "Tìm Người": (12, 23),
    "Mua": (15, 24), "Thay đổi": (15, 24), "Đổi 1": (13, 24), "Quay": (15, 24), "Nhân Đôi": (13, 24), "Quay 3 Lần": (12, 24),
    "C.Đặt": (19, 24), "Ký Lục": (18, 23), "D.Thám": (15, 20),
}
ANY = (15, 25)                              # cỡ chữ của các chữ không ghi trong WORDS
LIGHT, RIM = 245, 95                        # chữ sáng, viền sẫm
PAPER, INK = 235, 95                        # nền sáng, chữ sẫm
SHORT = 4                                   # chữ ngắn dễ trùng với chữ khác trên màn: điểm phải cao hơn, tìm vùng hẹp hơn
SURE, SURE_MID, SURE_SHORT, SURE_X = 0.65, 0.73, 0.80, 0.80     # chữ dài, 5-6 chữ cái, ngắn, nút X
BRIGHT = 0.52                               # nút đang bị hộp khác phủ tối thì nét chữ nhạt đi: dưới mức này là không bấm được
CLOSE = 0.06                                # 2 chỗ điểm chênh nhau dưới mức này thì lấy chỗ gần nơi dự tính
_BANK, _FONT = {}, {}


def grab(x, y, w, h):
    """Ảnh xám vùng (x, y, w, h) px của màn hình, None = không chụp được."""
    from java import jclass
    v = jclass("com.fen.tsrealm.TapService").gray(int(x), int(y), int(w), int(h))
    if v is None or len(v) != w * h:
        return None
    return np.frombuffer(bytes(v), np.uint8).reshape(h, w)


def _match(im, name, k):
    """Bản đồ điểm giống của mẫu ``name`` phóng ``k`` lần trên ảnh ``im`` -> (bản đồ, rộng, cao mẫu) hoặc None."""
    g, m = art(name)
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
    a, b = WORDS.get(name, ANY)
    step = 0.25 if len(name) > 14 else 0.5         # dòng chữ dài thì lệch cỡ một chút là trật
    return [s / EM for s in np.arange(a - 0.5, b + 1.0, step)]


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
    g, m = art(name)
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


def seek(names, fx, fy, ratio, high, look=None, far=None, sure=0.0):
    """Tìm nút mang 1 trong các chữ ``names`` quanh chỗ dự tính (fx, fy) (tỉ lệ màn hình).
    -> ((chữ, fx, fy thật, điểm) hoặc None, chữ / điểm giống nhất để ghi nhật ký). Không chụp được: (None, None).
    ``far``: tìm xa hơn / gần hơn mức thường mỗi phía (ngang, dọc), đơn vị giao diện. ``sure``: điểm thấp nhất, 0 = theo ``limit``."""
    wide = round(ratio * high)
    u = UNIT * high / PL.H * PL.grow(ratio)
    rx, ry = (max((far or reach(n))[i] for n in names) + e for i, e in ((0, 90), (1, 20)))    # chừa thêm nửa chiều dài chữ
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
        rx, ry = far or reach(n)
        near = [s for s in _spots(im, n, v) if abs(s[1] - cx) <= rx * v and abs(s[2] - cy) <= ry * v]
        if near and near[0][0] > top[1]:
            top = n, near[0][0]
        good += [(s, n) for s in near if s[0] >= (sure or limit(n)) and _gain(im, n, *s[1:3], s[3] * v) >= BRIGHT]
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
        g = art(n)[0]
        w, h = g.shape[1] * size * u / 2 + 6, g.shape[0] * size * u / 2 + 6
        part = im[max(0, int(y - h)):int(y + h) + 1, max(0, int(x - w)):int(x + w) + 1]
        got = _spots(part, n, u, [size * 0.96, size, size * 1.04])
        if got and got[0][0] > score:
            return n, got[0][0]
    return None


def cross(ratio, high, look=None):
    """Nút X của bảng nào đó đang mở, ở bất cứ đâu trong khung game: (fx, fy) tỉ lệ màn hình, None = không có bảng nào.
    Bảng bị bảng khác phủ tối thì bỏ qua, nên trúng cái nằm trên cùng."""
    left, top, w, h = PL.frame(ratio)[:4]
    wide = round(ratio * high)
    x0, y0 = max(0, int(left * wide)), max(0, int(top * high))
    x1, y1 = min(wide, int((left + w) * wide)), min(high, int((top + h) * high))
    im = (look or grab)(x0, y0, x1 - x0, y1 - y0)
    if im is None:
        return None
    u = UNIT * high / PL.H * PL.grow(ratio)
    z = min(1.0, FINE / u)
    if z < 1:
        im = cv2.resize(im, None, fx=z, fy=z, interpolation=cv2.INTER_AREA)
    for v, x, y, size in _spots(im, X, u * z):
        if v < SURE_X:
            break
        if _gain(im, X, x, y, size * u * z) >= BRIGHT:
            return (x0 + x / z) / wide, (y0 + y / z) / high
    return None


def odd(ratio, high):
    """Màn hình (hoặc cửa sổ game) khác cỡ máy đo, và tìm được bằng hình."""
    return (round(ratio * high) != PL.W or high != PL.H or PL.window() is not None) and ready()


def settle(xy, ratio, high, look=None):
    """Bảng có nút X ở ``xy`` đang mở: X nằm lệch chỗ tính bao nhiêu thì cả bảng lệch bấy nhiêu, nhớ lại cho tap_place.
    -> True = thấy nút X."""
    old = PL.slip(ratio)
    PL.slip(ratio, (0.0, 0.0))
    at = PL.place(*xy, ratio)
    got = seek((X,), *at, ratio, high, look, (25, 25))[0]
    if got is None:
        PL.slip(ratio, old)
        return False
    dx, dy = got[1] - at[0], got[2] - at[1]
    if max(abs(dx) * ratio, abs(dy)) * PL.H > 3:            # lệch 1, 2 px là sai số lúc dò
        PL.slip(ratio, (dx, dy))
    return True


# chữ dưới mấy nút luôn hiện trong trận: (chữ, chỗ trên máy đo, góc neo)
HUD = (("C.Đặt", (63, 282), (0, 0)), ("Ký Lục", (2332, 676), PL.CORNER), ("D.Thám", (2332, 1053), PL.CORNER))


def hud(ratio, high, look=None):
    """Đang trong trận: đo khung game bằng 3 nút ở góc trái trên và góc phải dưới. Lệch thì nhớ khung đúng (tap_place.learn).
    -> None = không thấy đủ 3 nút, số px lệch nhiều nhất (theo màn cao 1080) trước khi sửa."""
    got = []
    for name, xy, at in HUD:
        want = PL.place(*xy, ratio, at)
        hit = seek((name,), *want, ratio, high, look, (120, 100))[0]
        if hit is None:
            return None
        got.append((hit[1], hit[2], max(abs(hit[1] - want[0]) * ratio, abs(hit[2] - want[1])) * PL.H))
    off = max(g[2] for g in got)
    if off <= 6:
        return off
    (lx, ly, _), (ax, ay, _), (bx, by, _) = got
    k = (by - ay) * PL.H / (HUD[2][1][1] - HUD[1][1][1])        # giao diện to gấp mấy lần máy đo
    left, top = lx - HUD[0][1][0] / PL.H * k / ratio, ly - HUD[0][1][1] / PL.H * k
    right, low = bx + (PL.W - HUD[2][1][0]) / PL.H * k / ratio, by + (PL.H - HUD[2][1][1]) / PL.H * k
    w, h = right - left, low - top
    if not (0.3 < w <= 1.02 and 0.3 < h <= 1.02) or not 0.8 < k / PL.grow(ratio) < 1.25:
        return None
    PL.learn(ratio, (left, top, w, h, k / (h * (ratio * w / h / PL.RATIO) ** 0.5)))
    return off


def ready():
    return cv2 is not None and bool(font())


def font():
    if not _FONT and np is not None:
        try:
            with np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tap_words.npz")) as f:
                got = {k: f[k] for k in f.files}
            got["at"] = {chr(c): i for i, c in enumerate(got["chars"])}
            got["left"] = np.concatenate([[0], np.cumsum(got["wide"])])
            _FONT.update(got)
        except (OSError, ValueError, KeyError):
            pass
    return _FONT


def readable(text):
    """Phần đầu của ``text`` mà font vẽ được (nhãn nút có khi kết thúc bằng ký hiệu lạ như ▶)."""
    n = next((i for i, c in enumerate(text) if c != " " and c not in font()["at"]), len(text)) if font() else 0
    return text[:n].strip()


def known(text):
    """Vẽ được hết các chữ cái của ``text``?"""
    return bool(font()) and bool(text.strip(" ")) and all(c == " " or c in _FONT["at"] for c in text)


def art(name):
    """(hình mẫu, mặt nạ) của ``name`` ở cỡ chữ EM, đã cắt sát."""
    if name in _BANK:
        return _BANK[name]
    f = font()
    if name == X:
        _BANK[name] = f["x"], f["xm"]
        return _BANK[name]
    dark = name[0] == DARK
    text, pad = name[1:] if dark else name, int(f["pad"])
    steps = [float(f["step"][0 if c == " " else f["at"][c] + 1]) for c in text]
    fill = np.zeros((f["fill"].shape[0], int(sum(steps)) + 2 * pad + 2), np.uint8)
    edge, x = fill.copy(), 0.0
    for c, step in zip(text, steps):
        if c != " ":
            i, at = f["at"][c], round(x)
            a, w = int(f["left"][i]), int(f["wide"][i])
            for to, sheet in ((fill, f["fill"]), (edge, f["edge"])):
                np.maximum(to[:, at:at + w], sheet[:, a:a + w], out=to[:, at:at + w])
        x += step
    on = fill if dark else edge
    ys, xs = np.nonzero(on.max(1) > 40)[0], np.nonzero(on.max(0) > 40)[0]
    more = 4 if dark else 0                         # chữ sẫm: lấy thêm chút nền quanh chữ
    cut = slice(max(0, ys[0] - more), ys[-1] + 1 + more), slice(max(0, xs[0] - more), xs[-1] + 1 + more)
    on = fill[cut] / 255.0
    if dark:
        g = PAPER + (INK - PAPER) * on
        m = np.full(g.shape, 255, np.uint8)
    else:
        g, m = RIM * (edge[cut] / 255.0) * (1 - on) + LIGHT * on, edge[cut].copy()
    _BANK[name] = g.astype(np.uint8), m
    return _BANK[name]
