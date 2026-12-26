"""Dò nút của menu lớn theo hình icon, không theo chỗ ghi cứng: bản 2.7 xếp lại menu, và thứ tự còn đổi theo cấp nhân vật.

Chụp màn hình 1 lần, đọc màu từng ô nhỏ (4 đơn vị giao diện) ở mọi chỗ có thể có nút, rồi so với hình gốc của icon
(tap_icons.json, sinh bằng scripts/gen_tap_icons.py). Điểm giống = tương quan màu, không phụ thuộc sáng tối của màn hình.
Không đủ giống, hoặc 2 chỗ giống ngang nhau, thì coi như không thấy: bot không bấm đoán.

Lưới nút (UI_MainFunction của client): 6 cột từ mép phải, tối đa 6 hàng từ đáy, mỗi ô 70 đơn vị; icon 64 đơn vị, cao hơn tâm ô 3."""
from __future__ import annotations

import json
import math
import os

from . import tap_place as PL

UNIT = 1.8155                               # px của 1 đơn vị giao diện trên máy đo 2400x1080
COLS, ROWS = 6, 6
WIDE, TALL, CELL = 16, 10, 4                # icon chia 16 x 10 ô (bỏ phần dưới, có tên nút đè lên)
PAD = 1                                     # xê dịch thử mỗi phía, tính bằng ô
SURE, APART = 0.6, 0.15                     # điểm thấp nhất để tin, và phải hơn chỗ giống nhì chừng này
SLOTS = [(2400 - (115 + 70 * i) * UNIT, 1080 - (41 + 70 * j) * UNIT) for j in range(ROWS) for i in range(COLS)]
_ICONS = {}


def icons():
    if not _ICONS:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tap_icons.json")) as f:
            _ICONS.update(json.load(f))
    return _ICONS


def boxes(ratio, high):
    """-> (các chỗ còn nằm trọn trong màn hình, danh sách vùng cho TapService.colors)."""
    k, slots, out = high / PL.H * PL.grow(ratio), [], []
    size = max(1, round(CELL * UNIT * k))
    for x, y in SLOTS:
        fx, fy = PL.place(x, y - 3 * UNIT, ratio, PL.CORNER)
        cx, cy = fx * ratio * high, fy * high
        if cy - 36 * UNIT * k < 0 or cx - 36 * UNIT * k < 0:
            continue
        slots.append((x, y))
        for r in range(-PAD, TALL + PAD):
            for c in range(-PAD, WIDE + PAD):
                out += [round(cx + (c * CELL + CELL / 2 - 32) * UNIT * k), round(cy + (r * CELL + CELL / 2 - 32) * UNIT * k), size, size]
    return slots, out


def like(want, seen):
    """Tương quan màu của 2 dãy [r, g, b, …] (-1..1), trừ trung bình từng kênh."""
    top = a2 = b2 = 0.0
    for ch in range(3):
        a, b = want[ch::3], seen[ch::3]
        ma, mb = sum(a) / len(a), sum(b) / len(b)
        top += sum((p - ma) * (q - mb) for p, q in zip(a, b))
        a2 += sum((p - ma) ** 2 for p in a)
        b2 += sum((q - mb) ** 2 for q in b)
    return top / math.sqrt(a2 * b2) if a2 and b2 else 0.0


def find(name, slots, v):
    """``v``: màu trả về cho ``boxes``. -> (chỗ nút hoặc None, điểm cao nhất, điểm nhì)."""
    use = [(i % WIDE, i // WIDE, c) for i, c in enumerate(icons()[name]) if c]
    want = [q for _x, _y, c in use for q in c]
    wide = WIDE + 2 * PAD
    per = wide * (TALL + 2 * PAD) * 3
    got = []
    for n, xy in enumerate(slots):
        best = -1.0
        for dy in range(2 * PAD + 1):
            for dx in range(2 * PAD + 1):
                seen = []
                for x, y, _c in use:
                    at = n * per + ((y + dy) * wide + x + dx) * 3
                    seen += v[at:at + 3]
                best = max(best, like(want, seen))
        got.append((best, xy))
    got.sort(reverse=True)
    top, second = got[0], got[1][0] if len(got) > 1 else -1.0
    return (top[1] if top[0] >= SURE and top[0] - second >= APART else None), top[0], second
