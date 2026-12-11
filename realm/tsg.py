"""Đọc Item_C.dat + ảnh .tsg (DXT1/DXT5, lz4) của offline_core.pak — chép từ tools/build_soul_assets.py."""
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


