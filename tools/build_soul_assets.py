"""Tạo realm/soul_data.json (tên 94 hồn + tên skill) và ảnh hồn từ offline_core.pak của TS Control Center.

    python3 tools/build_soul_assets.py PATH/offline_core.pak --json realm/soul_data.json \
        --icons android/app/src/main/assets/soul_icons --skill-icons android/app/src/main/assets/skill_icons

offline_core.pak là file zip trong TSControlCenter_Pass123123.rar (mật khẩu 123123).
Ảnh .tsg: "TSG1" + fmt u16 (10 DXT1, 12 DXT5) + w u16 + h u16 + cờ u8 (bit0 = lz4) + 1 byte + kích thước u32,
hàng ảnh lưu từ dưới lên (giống decodeWorker của client H5). Ảnh ra là <mã hồn>.png 64x64.
Hình skill: data/tex/pmg/icon_sk<mã skill>.tsg (+ vài file data/custom/tex/icon_sk<mã>.png) -> <mã skill>.png.
Skill không có hình thì app tự vẽ ô chữ cái.
"""
import argparse
import json
import os
import re
import struct
import zipfile


class R:
    def __init__(self, d):
        self.d, self.p = d, 0

    def r(self, f):
        v = struct.unpack_from("<" + f, self.d, self.p)[0]
        self.p += struct.calcsize(f)
        return v

    def s(self):
        n = self.r("H")
        t = self.d[self.p:self.p + n].decode("utf-16le", "replace")
        self.p += n
        return t.strip()


def items(d):
    r, out = R(d), {}
    for _ in range(r.r("i")):
        name = r.s(); kind = r.r("B"); iid = r.r("H"); icon = r.r("H"); r.r("H"); r.r("H")
        for _ in range(2):
            r.r("H"); r.r("B"); r.r("i")
        r.r("B"); r.r("B"); r.r("B"); r.r("H")
        for _ in range(8):
            r.r("i")
        r.r("B"); r.r("B"); r.r("i"); r.r("i"); r.r("B"); r.r("B"); r.r("i"); r.r("B"); r.r("i"); r.r("H")
        r.r("B"); r.r("H"); r.r("B"); r.r("H"); r.r("B"); r.r("H"); r.r("B"); r.r("B"); r.r("H"); r.r("i")
        r.r("B"); r.r("B"); r.r("B"); r.r("B"); r.r("B"); r.r("B"); r.r("I")
        q = r.r("B"); r.r("B"); r.r("B"); r.s()
        out[iid] = {"name": name, "kind": kind, "icon": icon, "quality": q}
    return out


def skills(d):
    r, out = R(d), {}
    for _ in range(r.r("i")):
        name = r.s(); r.r("B"); kid = r.r("H"); r.r("H"); r.r("B"); r.r("I"); r.r("B"); r.r("B"); r.r("B"); r.r("B")
        for _ in range(8):
            r.r("B")
        r.r("H"); r.r("H"); r.r("B"); r.r("H"); r.r("B"); r.r("H"); r.r("H"); r.s()
        out[kid] = name
    return out


def lz4(src, size):
    out, r = bytearray(), 0
    while r < len(src):
        t = src[r]; r += 1; a = t >> 4
        if a == 15:
            while True:
                b = src[r]; r += 1; a += b
                if b != 255:
                    break
        out += src[r:r + a]; r += a
        if r >= len(src):
            break
        off = src[r] | src[r + 1] << 8; r += 2; s = t & 15
        if s == 15:
            while True:
                b = src[r]; r += 1; s += b
                if b != 255:
                    break
        s += 4; c = len(out) - off
        for _ in range(s):
            out.append(out[c]); c += 1
    return bytes(out)


def tsg_rgba(b):
    if b[:4] != b"TSG1":
        raise ValueError("không phải TSG1")
    fmt, w, h = struct.unpack_from("<HHH", b, 4)
    fl, sz = b[10], struct.unpack_from("<I", b, 12)[0]
    d = lz4(b[16:], sz) if fl & 1 else b[16:16 + sz]
    alpha = fmt == 12
    bs = 16 if alpha else 8
    s5 = lambda e: (e << 3 | e >> 2)
    s6 = lambda e: (e << 2 | e >> 4)
    px = bytearray(w * h * 4)
    f = 0
    for by in range((h + 3) // 4):
        for bx in range((w + 3) // 4):
            al = None
            if alpha:
                a0, a1 = d[f], d[f + 1]
                A = [a0, a1]
                A += ([((7 - i) * a0 + i * a1) // 7 for i in range(1, 7)] if a0 > a1
                      else [((5 - i) * a0 + i * a1) // 5 for i in range(1, 5)] + [0, 255])
                bits = int.from_bytes(d[f + 2:f + 8], "little")
                al = [A[(bits >> (3 * i)) & 7] for i in range(16)]
            m = f + 8 if alpha else f
            c0, c1 = struct.unpack_from("<HH", d, m)
            C = [(s5(c0 >> 11), s6(c0 >> 5 & 63), s5(c0 & 31)), (s5(c1 >> 11), s6(c1 >> 5 & 63), s5(c1 & 31))]
            if c0 > c1:
                C += [tuple((2 * x + y) // 3 for x, y in zip(C[0], C[1])),
                      tuple((x + 2 * y) // 3 for x, y in zip(C[0], C[1]))]
            else:
                C += [tuple((x + y) // 2 for x, y in zip(C[0], C[1])), (0, 0, 0)]
            idx = struct.unpack_from("<I", d, m + 4)[0]
            for e in range(4):
                y = by * 4 + e
                if y >= h:
                    break
                u = h - 1 - y
                for n in range(4):
                    x = bx * 4 + n
                    if x >= w:
                        continue
                    k = e * 4 + n
                    p = (idx >> (2 * k)) & 3
                    o = (u * w + x) * 4
                    px[o:o + 3] = bytes(C[p])
                    px[o + 3] = al[k] if alpha else (0 if (c0 <= c1 and p == 3) else 255)
            f += bs
    return w, h, bytes(px)


def png(w, h, rgba):
    import zlib
    raw = b"".join(b"\x00" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def skill_icon_files(names):
    """{mã skill: tên file trong pak}; ảnh .png trong data/custom/tex được ưu tiên hơn .tsg."""
    out = {}
    for n in names:
        m = re.match(r"data/tex/pmg/icon_sk(\d+)\.tsg$", n)
        if m:
            out.setdefault(int(m.group(1)), n)
    for n in names:
        m = re.match(r"data/custom/tex/icon_sk(\d+)\.png$", n)
        if m:
            out[int(m.group(1))] = n
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pak")
    ap.add_argument("--json", default="realm/soul_data.json")
    ap.add_argument("--icons", default="")
    ap.add_argument("--skill-icons", default="")
    a = ap.parse_args()
    z = zipfile.ZipFile(a.pak)
    it = items(z.read("data/data-vi/Data/Item_C.dat"))
    sk = skills(z.read("data/data-vi/Data/Skill_C.dat"))
    souls = {k: {"name": v["name"], "quality": v["quality"], "icon": v["icon"]}
             for k, v in sorted(it.items()) if v["kind"] == 94}
    os.makedirs(os.path.dirname(os.path.abspath(a.json)), exist_ok=True)
    with open(a.json, "w", encoding="utf-8") as f:
        json.dump({"souls": souls, "skills": sk}, f, ensure_ascii=False, indent=0, sort_keys=True)
    print("soul_data: %d hồn, %d skill -> %s" % (len(souls), len(sk), a.json))
    if a.icons:
        os.makedirs(a.icons, exist_ok=True)
        for sid, v in souls.items():
            w, h, rgba = tsg_rgba(z.read("data/tex/pmg/%d.tsg" % v["icon"]))
            with open(os.path.join(a.icons, "%d.png" % sid), "wb") as f:
                f.write(png(w, h, rgba))
        print("ảnh: %d file -> %s" % (len(souls), a.icons))
    if a.skill_icons:
        os.makedirs(a.skill_icons, exist_ok=True)
        files = {k: v for k, v in skill_icon_files(z.namelist()).items() if k in sk}
        for kid, n in sorted(files.items()):
            data = z.read(n)
            if not n.endswith(".png"):
                data = png(*tsg_rgba(data))
            with open(os.path.join(a.skill_icons, "%d.png" % kid), "wb") as f:
                f.write(data)
        print("hình skill: %d/%d skill -> %s" % (len(files), len(sk), a.skill_icons))


if __name__ == "__main__":
    main()
