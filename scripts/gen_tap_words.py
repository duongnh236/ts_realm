"""Sinh realm/tap_words.npz: từng chữ cái vẽ bằng đúng font của game và hình nút X, cho realm/tap_eye.py ghép thành chữ rồi dò trên màn hình.

    python3 scripts/gen_tap_words.py <thư mục data giải nén từ offline_core.pak của TSControlCenter>

Cần fonttools, brotli, pillow, numpy. Chỉ chạy lại khi game đổi font hoặc cần thêm chữ cái. Font GenJyuuGothic Bold (SIL OFL)."""
import io
import os
import sys
import unicodedata

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from realm import tap_eye as E  # noqa: E402

BIG = 4                         # vẽ to gấp 4 rồi thu lại cho mịn
EDGE = 0.09                     # viền chữ của game, so với cỡ chữ
PAD = 5                         # chừa quanh chữ cho viền, px
UP, DOWN = 62, 16               # từ chân chữ lên / xuống mép ô, px (đủ cho dấu chồng như Ấ)


def letters():
    out = [chr(c) for c in range(33, 127)] + list("·⋯×▶")
    marks = ["", "\u0300", "\u0301", "\u0303", "\u0309", "\u0323"]
    for base in "aăâeêioôơuưy":
        out += [unicodedata.normalize("NFC", b + m) for b in (base, base.upper()) for m in marks]
    return sorted(set(out + ["đ", "Đ"]))


if __name__ == "__main__":
    data = sys.argv[1]
    font = TTFont(os.path.join(data, "fonts", "genjyuu-game.woff2"))
    font.flavor = None
    have = font.getBestCmap()
    face = io.BytesIO()
    font.save(face)
    face.seek(0)
    f = ImageFont.truetype(face, E.EM * BIG)
    chars, steps, fills, edges, wide = "", [], [], [], []
    for c in letters():
        if ord(c) not in have:
            print("font không có", c)
            continue
        step = f.getlength(c) / BIG
        w = int(np.ceil(step)) + 2 * PAD
        pair = []
        for s in (0, round(E.EM * BIG * EDGE)):
            im = Image.new("L", (w * BIG, (UP + DOWN) * BIG), 0)
            ImageDraw.Draw(im).text((PAD * BIG, UP * BIG), c, font=f, fill=255, stroke_width=s, stroke_fill=255, anchor="ls")
            pair.append(np.asarray(im.resize((w, UP + DOWN), Image.BOX)))
        chars += c
        steps.append(step)
        wide.append(w)
        fills.append(pair[0])
        edges.append(pair[1])
    x = Image.open(os.path.join(data, "atlas", "sprites", "common0_but002D.png")).convert("RGBA")
    to = os.path.join(ROOT, "realm", "tap_words.npz")
    np.savez_compressed(to, chars=np.array([ord(c) for c in chars], np.int32), step=np.array([f.getlength(" ") / BIG] + steps, np.float32),
                        wide=np.array(wide, np.int32), pad=np.array(PAD), fill=np.hstack(fills), edge=np.hstack(edges),
                        x=np.asarray(x.convert("RGB").convert("L")), xm=np.asarray(x)[:, :, 3])
    print(len(chars), "chữ cái,", os.path.getsize(to) // 1024, "KB")
