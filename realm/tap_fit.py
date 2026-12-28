"""📐 Tự đo màn hình: game đang vẽ to nhỏ bao nhiêu và nằm lệch ở đâu, để mọi nút của tap_place đúng trên mọi máy.

tap_place tính chỗ nút với giả định game phủ kín màn hình. Máy có viền đen, tai thỏ, thanh công cụ (giả lập, máy ảo) thì sai. Ở đây
bot tìm hình 3 icon Đặc Kỹ, Túi, T.Thái ở góc phải dưới (lúc nào ngoài trận cũng hiện, menu lớn đóng hay mở đều cùng chỗ), suy ra cỡ
giao diện và mép phải / mép dưới của game, rồi mép trái / mép trên theo công thức CanvasScaler. Lưu theo tỉ lệ màn hình
(tap_place.learn). Không tìm chắc thì không đổi gì."""
from __future__ import annotations

import math

from . import tap_icon as TI
from . import tap_place as PL

ANCHORS = ("dacky", "tui", "trangthai")     # cột 0, 1, 2 của hàng dưới cùng (tap_icon.SLOTS)
FIRST, STEP, UP = 115, 70, 44               # đơn vị giao diện: mép phải -> tâm icon đầu, giữa 2 icon, mép dưới -> tâm icon
AWAY = 0.3                                  # mép game cách mép màn hình nhiều nhất chừng này
SCALES = [0.95 ** i for i in range(-8, 14)]     # cỡ giao diện so với lúc game phủ kín: 1.5 -> 0.5 lần
SURE = 0.6                                  # điểm giống thấp nhất của 1 icon để tin
AREA = 1024.0 * 768.0
FULL = (0.0, 0.0, 1.0, 1.0, 1.0)


class Shot:
    """Góc phải dưới của màn hình, đọc theo ô vuông ``b`` px, cộng dồn để lấy màu trung bình vùng bất kỳ thật nhanh."""

    def __init__(self, look, wide, high, u):
        """``wide``, ``high``: mép phải, mép dưới của vùng cần xem (px màn hình)."""
        self.b = b = max(2, round(2 * u))
        self.x0 = max(0, int(wide * (1 - AWAY) - (FIRST + 2 * STEP + 36) * u * SCALES[0]))
        self.y0 = max(0, int(high * (1 - AWAY) - (UP + 36) * u * SCALES[0]))
        self.nx, self.ny = (wide - self.x0) // b, (high - self.y0) // b
        self.x0, self.y0 = wide - self.nx * b, high - self.ny * b       # ô cuối sát mép màn hình
        v = look([n for j in range(self.ny) for i in range(self.nx)
                  for n in (self.x0 + i * b + b // 2, self.y0 + j * b + b // 2, b, b)])
        self.ok = bool(v) and len(v) == 3 * self.nx * self.ny
        self.sums = []
        for ch in range(3 if self.ok else 0):
            rows, above = [[0] * (self.nx + 1)], [0] * (self.nx + 1)
            for j in range(self.ny):
                run, row, at = 0, [0], j * self.nx * 3 + ch
                for i in range(self.nx):
                    run += v[at + 3 * i]
                    row.append(run + above[i + 1])
                rows.append(row)
                above = row
            self.sums.append(rows)

    def cuts(self, start, size, n, most, origin):
        """Mép các ô: (chỉ số, phần lẻ) trong bảng cộng dồn."""
        out = []
        for i in range(n + 1):
            p = min(max((start + i * size - origin) / self.b, 0.0), float(most))
            k = min(int(p), most - 1)
            out.append((k, p - k))
        return out

    def cells(self, x, y, size, cols, rows):
        """Màu trung bình (3 kênh) của lưới ``cols`` x ``rows`` ô cạnh ``size`` px, góc trái trên (x, y)."""
        xs, ys = self.cuts(x, size, cols, self.nx, self.x0), self.cuts(y, size, rows, self.ny, self.y0)
        out = []
        for t in self.sums:
            lines = []
            for j, f in ys:
                a, b = t[j], t[j + 1]
                line = []
                for i, g in xs:
                    p, q = a[i] + (a[i + 1] - a[i]) * g, b[i] + (b[i + 1] - b[i]) * g
                    line.append(p + (q - p) * f)
                lines.append(line)
            out.append([[lines[j + 1][i + 1] - lines[j + 1][i] - lines[j][i + 1] + lines[j][i] for i in range(cols)]
                        for j in range(rows)])
        return out


def _shape(name, step=1):
    """[(cột, hàng)], [r…], [g…], [b…] của các ô có hình, đã trừ trung bình từng kênh; và độ lớn."""
    use = [(i % TI.WIDE, i // TI.WIDE, c) for i, c in enumerate(TI.icons()[name]) if c][::step]
    chans = []
    for ch in range(3):
        a = [c[ch] for _x, _y, c in use]
        m = sum(a) / len(a)
        chans.append([p - m for p in a])
    return [(x, y) for x, y, _c in use], chans, sum(p * p for a in chans for p in a)


def _like(shape, grid, gx=0, gy=0):
    at, chans, a2 = shape
    top = b2 = 0.0
    n = len(at)
    for a, g in zip(chans, grid):
        b = [g[gy + y][gx + x] for x, y in at]
        m = sum(b)
        top += sum(p * q for p, q in zip(a, b))
        b2 += sum(q * q for q in b) - m * m / n
    return top / math.sqrt(a2 * b2) if b2 > 1e-6 else 0.0


def _score(shot, shapes, u, right, low):
    """[điểm giống của từng icon] khi giao diện cỡ ``u`` px / đơn vị, mép phải và mép dưới của game ở ``right``, ``low``."""
    size = TI.CELL * u
    return [_like(s, shot.cells(right - (FIRST + STEP * j + 32) * u, low - (UP + 32) * u, size, TI.WIDE, TI.TALL))
            for j, s in enumerate(shapes)]


def _good(got):
    return sum(got) / len(got) >= SURE and sorted(got)[1] >= SURE


def _climb(shot, shapes, u, right, low, wide, high):
    """Dò tinh quanh 1 chỗ: đổi cỡ, mép phải, mép dưới tới khi không giống hơn được nữa."""
    best = sum(_score(shot, shapes, u, right, low))
    size, move = 0.025, 2.0 * u
    while size > 0.0015:
        moved = False
        for du, dx, dy in ((size, 0, 0), (-size, 0, 0), (0, move, 0), (0, -move, 0), (0, 0, move), (0, 0, -move),
                           (size, 185 * u * size, 44 * u * size), (-size, -185 * u * size, -44 * u * size)):     # đổi cỡ quanh icon giữa
            v, r, lo = u * (1 + du), right + dx, low + dy
            if r > wide + 4 or lo > high + 4:
                continue
            got = sum(_score(shot, shapes, v, r, lo))
            if got > best + 1e-4:
                best, u, right, low, moved = got, v, r, lo, True
        if not moved:
            size, move = size / 2, move / 2
    return best, u, right, low


def _search(shot, shapes, u0, wide, high):
    """Dò thô icon đầu trên mọi cỡ, mọi chỗ -> vài chỗ giống nhất (điểm, u, mép phải, mép dưới)."""
    rough, out = _shape(ANCHORS[0], 3), []
    for k in SCALES:
        u = u0 * k
        size = TI.CELL * u
        cols, rows = int(shot.nx * shot.b / size), int(shot.ny * shot.b / size)
        x0, y0 = wide - cols * size, high - rows * size
        grid = shot.cells(x0, y0, size, cols, rows)
        for gy in range(rows - TI.TALL + 1):
            low = y0 + gy * size + (UP + 32) * u
            if not high * (1 - AWAY) <= low <= high + size:
                continue
            for gx in range(cols - TI.WIDE + 1):
                right = x0 + gx * size + (FIRST + 32) * u
                if wide * (1 - AWAY) <= right <= wide + size:
                    s = _like(rough, grid, gx, gy)
                    if s > 0.35:
                        out.append((s, u, right, low))
    out.sort(reverse=True)
    return out[:60]


def _edge(look, across, at, wide, high):
    """Có mép khung game (vạch đổi màu suốt cả cạnh) quanh ``at`` px không? ``across``: mép trên, không thì mép trái.
    -> (phần cạnh thấy đổi màu 0..1, vị trí px)."""
    n, side, most = 40, high if across else wide, wide if across else high
    d = max(1, side // 700)
    near = range(max(d, int(at - 0.03 * side)), int(at + 0.03 * side), d)
    boxes = []
    for p in near:
        for q in (p - d, p + d):
            for i in range(n):
                o = int((i + 0.5) * most / n)
                boxes += [o, q, 2 * d, 2 * d] if across else [q, o, 2 * d, 2 * d]
    v = look(boxes) if boxes else None
    if not v or len(v) != len(boxes) // 4 * 3:
        return 0.0, at
    best = 0.0, 0.0, at
    for k, p in enumerate(near):
        i = k * 2 * n * 3
        gaps = [sum(abs(v[i + 3 * j + c] - v[i + 3 * (n + j) + c]) for c in range(3)) for j in range(n)]
        best = max(best, (sum(g > 20 for g in gaps) / n, sum(gaps), p))
    return best[0], best[2]


def _frame(look, u, right, low, wide, high):
    """(trái, trên, rộng, cao theo tỉ lệ màn hình, hệ số cỡ) của khung game."""
    right = float(wide) if abs(right - wide) < 0.005 * wide else min(right, wide)
    low = float(high) if abs(low - high) < 0.007 * high else min(low, high)

    def fit(x, y):
        return u / math.sqrt((right - x) * (low - y) / AREA)

    # viền trái / trên: không có, bằng viền đối diện, hoặc tính từ cỡ giao diện (tai thỏ, thanh tiêu đề của giả lập)
    xs, ys = sorted({0.0, wide - right}), sorted({0.0, high - low})
    spots = [(x, y) for x in xs for y in ys]
    spots += [(right - u * u * AREA / (low - y), y) for y in ys] + [(x, low - u * u * AREA / (right - x)) for x in xs]
    edges, seen = {}, []

    def edge(across, at):
        if at < 1:
            return 1.0, 0.0
        if (across, at) not in edges:
            sure, p = _edge(look, across, at, wide, high)
            edges[across, at] = sure, p if sure >= 0.5 else at
        return edges[across, at]

    for x, y in spots:
        if -1 < x <= AWAY * wide and -1 < y <= AWAY * high:
            (a, x), (b, y) = edge(False, x), edge(True, y)
            if min(a, b) >= 0.5:                                # viền nào cũng phải thấy vạch mép thật
                off = abs(fit(x, y) - 1)
                if off < 0.03:                                  # khớp cỡ, vạch mép rõ, càng ít viền càng tốt
                    seen.append((100 * off + 8 * (1 - min(a, b)) + 0.5 * ((x > 0) + (y > 0)), x, y))
    x, y = min(seen)[1:] if seen else min(spots[:len(xs) * len(ys)], key=lambda p: abs(fit(*p) - 1))
    z = fit(x, y) if abs(fit(x, y) - 1) > 0.03 else 1.0
    return x / wide, y / high, (right - x) / wide, (low - y) / high, z


def measure(look, ratio, high):
    """Chụp và đo. -> (khung game như ``_frame`` hoặc None khi không tìm chắc, [điểm giống của 3 icon])."""
    wide = round(ratio * high)
    shapes = [_shape(n) for n in ANCHORS]
    x, y, w, h, z = now = PL.frame(ratio)                       # cách tính đang dùng (cửa sổ Android báo) đúng chưa
    if now != FULL:
        u, right, low = z * math.sqrt(w * wide * h * high / AREA), round((x + w) * wide), round((y + h) * high)
        shot = Shot(look, min(right, wide), min(low, high), u)
        got = _score(shot, shapes, u, right, low) if shot.ok else [0, 0, 0]
        if _good(got) or PL.window():                           # Android đã báo khung cửa sổ: icon bị bảng che thì khỏi dò (mất cả phút)
            return (now if _good(got) else None), got
    u0 = math.sqrt(wide * high / AREA)
    shot = Shot(look, wide, high, u0)
    if not shot.ok:
        return None, []
    got = _score(shot, shapes, u0, wide, high)
    if _good(got):                                              # game phủ kín, đúng chỗ tính sẵn
        return FULL, got
    best = None
    tried = sorted(((sum(_score(shot, shapes, *c[1:])), c) for c in _search(shot, shapes, u0, wide, high)), reverse=True)[:6]
    for _s, (_r, u, right, low) in tried:
        at = _climb(shot, shapes, u, right, low, wide, high)
        if best is None or at[0] > best[0]:
            best = at
    if best is None:
        return None, got
    got = _score(shot, shapes, *best[1:])
    return (_frame(look, *best[1:], wide, high) if _good(got) else None), got


def tell(fit):
    x, y, w, h, z = fit
    if max(abs(a - b) for a, b in zip(fit, FULL)) < 0.004:
        return "game vẽ kín màn hình"
    out = "game vẽ %.0f%% bề ngang, %.0f%% bề cao, lệch trái %.1f%%, trên %.1f%%" % (100 * w, 100 * h, 100 * x, 100 * y)
    return out + (", nút to %.2f lần" % z if abs(z - 1) > 0.004 else "")
