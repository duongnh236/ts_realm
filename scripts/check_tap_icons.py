"""Thử realm/tap_icon.py trên ảnh chụp thật lúc menu lớn đang mở, và học thêm icon chưa có hình gốc.

    python3 scripts/check_tap_icons.py menu.png                          in mỗi chỗ nút giống icon nào nhất, rồi dò từng icon
    python3 scripts/check_tap_icons.py menu.png --learn hon=2063,873     ghi hình ở chỗ đó vào realm/tap_icons.json

Hình học từ ảnh chỉ lấy phần giữa icon (nền quanh icon là cảnh game, đổi theo chỗ đứng)."""
import json
import math
import os
import sys

from PIL import Image

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from realm import tap_icon as I  # noqa: E402


def colors(im, boxes):
    out = []
    for k in range(0, len(boxes), 4):
        x, y, w, h = boxes[k:k + 4]
        x0, y0 = max(0, x - w // 2), max(0, y - h // 2)
        px = im.crop((x0, y0, min(im.width, x0 + w), min(im.height, y0 + h))).tobytes()
        out += [sum(px[c::3]) // (len(px) // 3) for c in range(3)]
    return out


def main():
    im = Image.open(sys.argv[1]).convert("RGB")
    slots, boxes = I.boxes(im.width / im.height, im.height)
    v = colors(im, boxes)
    per = len(v) // len(slots)
    if "--learn" in sys.argv:
        for a in sys.argv[sys.argv.index("--learn") + 1:]:
            name, at = a.split("=")
            x, y = map(int, at.split(","))
            n = min(range(len(slots)), key=lambda i: math.dist(slots[i], (x, y)))
            wide = I.WIDE + 2 * I.PAD
            I.icons()[name] = [v[(p := n * per + ((r + I.PAD) * wide + c + I.PAD) * 3):p + 3] if 3 <= c < 13 and r >= 2 else None
                               for r in range(I.TALL) for c in range(I.WIDE)]
            print("học", name, "ở", slots[n])
        with open(os.path.join(ROOT, "realm", "tap_icons.json"), "w") as f:
            json.dump(I.icons(), f, separators=(",", ":"))
    for n, (x, y) in enumerate(slots):
        got = sorted(((I.find(name, [(x, y)], v[n * per:(n + 1) * per])[1], name) for name in I.icons()), reverse=True)[:2]
        print("%5d %5d  " % (x, y), "  ".join("%s %.2f" % (nm, s) for s, nm in got))
    for name in I.icons():
        at, top, second = I.find(name, slots, v)
        print("%-10s %-22s %.2f / %.2f" % (name, "%d,%d" % at if at else "không chắc", top, second))


if __name__ == "__main__":
    main()
