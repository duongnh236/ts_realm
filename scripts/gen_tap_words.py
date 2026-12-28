"""Sinh realm/tap_words.npz: hình mẫu chữ trên nút (vẽ bằng đúng font của game) và nút X, cho realm/tap_eye.py dò trên màn hình.

    python3 scripts/gen_tap_words.py <thư mục data giải nén từ offline_core.pak của TSControlCenter>

Cần fonttools, brotli, pillow, numpy. Thêm nút mới: thêm chữ vào tap_eye.WORDS rồi chạy lại. Font GenJyuuGothic Bold (SIL OFL)."""
import io
import os
import sys

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from realm import tap_eye as E  # noqa: E402

BIG = 4                         # vẽ to gấp 4 rồi thu lại cho mịn
EDGE = 0.09                     # viền chữ của game, so với cỡ chữ
LIGHT, DARK = 245, 95           # chữ trắng, viền sẫm
PAPER, INK = 235, 95            # hộp hỏi: nền sáng, chữ sẫm


def word(face, text):
    f = ImageFont.truetype(face, E.EM * BIG)
    if text[0] == E.DARK:
        b, e = f.getbbox(text[1:]), E.EM * BIG // 12
        im = Image.new("L", (b[2] - b[0] + 2 * e, b[3] - b[1] + 2 * e), PAPER)
        ImageDraw.Draw(im).text((e - b[0], e - b[1]), text[1:], font=f, fill=INK)
        out = np.asarray(im.resize((round(im.width / BIG), round(im.height / BIG)), Image.BOX))
        return out, np.full_like(out, 255)
    s = round(E.EM * BIG * EDGE)
    b = f.getbbox(text, stroke_width=s)
    size, at = (b[2] - b[0], b[3] - b[1]), (-b[0], -b[1])
    small = (round(size[0] / BIG), round(size[1] / BIG))
    out = []
    for fill, edge in ((LIGHT, DARK), (255, 255)):
        im = Image.new("L", size, 0)
        ImageDraw.Draw(im).text(at, text, font=f, fill=fill, stroke_width=s, stroke_fill=edge)
        out.append(np.asarray(im.resize(small, Image.BOX)))
    return out[0], out[1]


if __name__ == "__main__":
    data = sys.argv[1]
    font = TTFont(os.path.join(data, "fonts", "genjyuu-game.woff2"))
    font.flavor = None
    face = io.BytesIO()
    font.save(face)
    out = {}
    for text in E.WORDS:
        face.seek(0)
        out["g:" + text], out["m:" + text] = word(face, text)
    x = Image.open(os.path.join(data, "atlas", "sprites", "common0_but002D.png")).convert("RGBA")
    out["g:" + E.X], out["m:" + E.X] = np.asarray(x.convert("RGB").convert("L")), np.asarray(x)[:, :, 3]
    to = os.path.join(ROOT, "realm", "tap_words.npz")
    np.savez_compressed(to, **out)
    print(len(out) // 2, "mẫu,", os.path.getsize(to) // 1024, "KB")
