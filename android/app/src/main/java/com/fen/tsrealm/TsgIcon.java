package com.fen.tsrealm;

import android.graphics.Bitmap;

import java.io.InputStream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/**
 * Hình vật phẩm TS Legend: data/tex/pmg/&lt;icon&gt;.tsg trong offline_core.pak (TSG1: định dạng, rộng, cao, cờ lz4, cỡ;
 * DXT1 / DXT5). Giải ngay bằng Java (bản Python trên máy chậm, rương 200 món chỉ ra vài chục hình).
 */
final class TsgIcon {
    private static ZipFile zip;
    private static String zipPath;

    private TsgIcon() {}

    static synchronized Bitmap load(String pak, int icon) {
        try {
            if (zip == null || !pak.equals(zipPath)) {
                if (zip != null) try { zip.close(); } catch (Exception ignored) {}
                zip = new ZipFile(pak);
                zipPath = pak;
            }
            ZipEntry e = zip.getEntry("data/tex/pmg/" + icon + ".tsg");
            if (e == null) return null;
            byte[] b;
            try (InputStream in = zip.getInputStream(e)) {
                java.io.ByteArrayOutputStream o = new java.io.ByteArrayOutputStream();
                byte[] buf = new byte[16384];
                int n;
                while ((n = in.read(buf)) > 0) o.write(buf, 0, n);
                b = o.toByteArray();
            }
            return decode(b);
        } catch (Throwable t) {
            return null;
        }
    }

    private static int u16(byte[] b, int o) { return (b[o] & 0xFF) | (b[o + 1] & 0xFF) << 8; }

    private static int u32(byte[] b, int o) { return u16(b, o) | u16(b, o + 2) << 16; }

    static byte[] lz4(byte[] src, int off, int size) {
        byte[] out = new byte[size];
        int r = off, w = 0;
        while (r < src.length && w < size) {
            int t = src[r++] & 0xFF, a = t >> 4;
            if (a == 15) { int x; do { x = src[r++] & 0xFF; a += x; } while (x == 255); }
            System.arraycopy(src, r, out, w, Math.min(a, size - w));
            r += a; w += a;
            if (r >= src.length || w >= size) break;
            int back = u16(src, r); r += 2;
            int s = t & 15;
            if (s == 15) { int x; do { x = src[r++] & 0xFF; s += x; } while (x == 255); }
            s += 4;
            int c = w - back;
            for (int i = 0; i < s && w < size; i++) out[w++] = out[c++];
        }
        return out;
    }

    static Bitmap decode(byte[] b) {
        if (b.length < 16 || b[0] != 'T' || b[1] != 'S' || b[2] != 'G' || b[3] != '1') return null;
        int fmt = u16(b, 4), w = u16(b, 6), h = u16(b, 8), fl = b[10] & 0xFF, sz = u32(b, 12);
        byte[] d;
        int base;
        if ((fl & 1) != 0) { d = lz4(b, 16, sz); base = 0; } else { d = b; base = 16; }
        boolean alpha = fmt == 12;
        int bs = alpha ? 16 : 8;
        int[] px = new int[w * h];
        int f = base;
        int[] A = new int[8], al = new int[16], C = new int[4];
        for (int by = 0; by < (h + 3) / 4; by++) {
            for (int bx = 0; bx < (w + 3) / 4; bx++) {
                if (f + bs > d.length) break;
                if (alpha) {
                    int a0 = d[f] & 0xFF, a1 = d[f + 1] & 0xFF;
                    A[0] = a0; A[1] = a1;
                    if (a0 > a1) for (int i = 1; i <= 6; i++) A[i + 1] = ((7 - i) * a0 + i * a1) / 7;
                    else { for (int i = 1; i <= 4; i++) A[i + 1] = ((5 - i) * a0 + i * a1) / 5; A[6] = 0; A[7] = 255; }
                    long bits = 0;
                    for (int i = 0; i < 6; i++) bits |= (long) (d[f + 2 + i] & 0xFF) << (8 * i);
                    for (int i = 0; i < 16; i++) al[i] = A[(int) ((bits >> (3 * i)) & 7)];
                }
                int m = alpha ? f + 8 : f;
                int c0 = u16(d, m), c1 = u16(d, m + 2);
                int r0 = s5(c0 >> 11), g0 = s6(c0 >> 5 & 63), b0 = s5(c0 & 31);
                int r1 = s5(c1 >> 11), g1 = s6(c1 >> 5 & 63), b1 = s5(c1 & 31);
                C[0] = rgb(r0, g0, b0);
                C[1] = rgb(r1, g1, b1);
                if (c0 > c1) {
                    C[2] = rgb((2 * r0 + r1) / 3, (2 * g0 + g1) / 3, (2 * b0 + b1) / 3);
                    C[3] = rgb((r0 + 2 * r1) / 3, (g0 + 2 * g1) / 3, (b0 + 2 * b1) / 3);
                } else {
                    C[2] = rgb((r0 + r1) / 2, (g0 + g1) / 2, (b0 + b1) / 2);
                    C[3] = 0;
                }
                long idx = u32(d, m + 4) & 0xFFFFFFFFL;
                for (int e = 0; e < 4; e++) {
                    int y = by * 4 + e;
                    if (y >= h) break;
                    int u = h - 1 - y;
                    for (int n = 0; n < 4; n++) {
                        int x = bx * 4 + n;
                        if (x >= w) continue;
                        int k = e * 4 + n;
                        int p = (int) ((idx >> (2 * k)) & 3);
                        int a = alpha ? al[k] : ((c0 <= c1 && p == 3) ? 0 : 255);
                        px[u * w + x] = (a << 24) | (C[p] & 0xFFFFFF);
                    }
                }
                f += bs;
            }
        }
        return Bitmap.createBitmap(px, w, h, Bitmap.Config.ARGB_8888);
    }

    private static int s5(int e) { return e << 3 | e >> 2; }

    private static int s6(int e) { return e << 2 | e >> 4; }

    private static int rgb(int r, int g, int b) { return r << 16 | g << 8 | b; }
}
