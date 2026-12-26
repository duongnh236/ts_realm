"""Sinh realm/tap_icons.json: hình thu nhỏ các icon của menu lớn, cho realm/tap_icon.py dò nút theo hình.

    python3 scripts/gen_tap_icons.py <thư mục data/atlas/sprites giải nén từ offline_core.pak của TSControlCenter>

Mỗi icon vẽ 64 đơn vị giao diện, chia ô 4 đơn vị; chỉ lấy 10 hàng trên vì tên nút đè lên phần dưới. Ô trong suốt = null."""
import json
import os
import sys

from PIL import Image

NAMES = {"dacky": "but117", "tui": "but102", "trangthai": "but104", "doi": "but124", "nhiemvu": "but138", "phoban": "but122",
         "banbe": "but120", "doan": "but121", "vantieu": "but140", "ghep": "but119", "lo": "but150", "thucuoi": "but094",
         "xephang": "but099", "thanhtuu": "but123", "suutap": "but127", "sukien": "but126", "thu": "but125", "nvngay": "but154",
         "vongquay": "but141", "caidat": "but128"}
SIZE, CELL, ROWS = 64, 4, 10


def cells(path):
    im = Image.open(path).convert("RGBA").resize((SIZE, SIZE), Image.LANCZOS)
    out = []
    for r in range(ROWS):
        for c in range(SIZE // CELL):
            px = list(im.crop((c * CELL, r * CELL, (c + 1) * CELL, (r + 1) * CELL)).getdata())
            out.append([sum(p[k] for p in px) // len(px) for k in range(3)] if min(p[3] for p in px) > 230 else None)
    return out


if __name__ == "__main__":
    out = {n: cells(os.path.join(sys.argv[1], "common0_%s.png" % f)) for n, f in NAMES.items()}
    with open(os.path.join(os.path.dirname(__file__), "..", "realm", "tap_icons.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
