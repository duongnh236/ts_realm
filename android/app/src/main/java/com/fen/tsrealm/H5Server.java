package com.fen.tsrealm;

import android.util.Log;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

import javax.crypto.Cipher;
import javax.crypto.spec.IvParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/**
 * Server nội bộ 127.0.0.1 cho client H5 TS Legend (offline_core.pak của TS Control Center).
 *
 * <ul>
 *   <li>{@code /} = client/index.html, chèn {@code __TSNEWBIE_APP='android'} và {@code __TSNEWBIE_SERVER}</li>
 *   <li>{@code /assets/*} = client/assets/*</li>
 *   <li>{@code /web-assets/dev/*} = data/* trong pak; thiếu thì tải từ máy chủ H5 (bản TSE1 = AES-256-CTR,
 *       khoá trong client/asset-sw.js) rồi giải mã, lưu đệm</li>
 *   <li>{@code /ws} = WebSocket: client gửi thân gói (mã, phụ, 00, dữ liệu); app thêm đầu c0 91 + độ dài,
 *       XOR 0xAD, đưa lên TCP server TS Legend. Chiều về: cắt khung, bỏ 6 byte đầu, gửi thân gói.
 *       Gói đăng nhập 001-000 được thêm đuôi phiên bản giống client Unity.</li>
 * </ul>
 */
final class H5Server {
    interface Log2 { void log(String s); }

    static final String GAME_HOST = "45.77.41.161";
    static final int GAME_PORT = 6613;
    private static final String CDN = "https://game.tsonline.x10.mx/web-assets/dev/";
    private static final int[] KA = {81,194,236,171,91,63,254,155,139,140,232,98,28,240,38,18,56,6,86,8,168,75,43,136,204,243,9,76,24,56,196,103};
    private static final int[] KB = {148,228,216,15,124,69,126,166,200,77,208,34,13,122,124,68,35,203,229,99,182,165,93,79,101,215,235,220,86};
    private static final byte[] LOGIN_TAIL = hex("4356" + "07322e342e383037" + "474c014c5001");
    private static final Map<String, String> TYPES = new HashMap<>();
    static {
        String[] t = {"html", "text/html; charset=utf-8", "js", "text/javascript", "mjs", "text/javascript", "json", "application/json",
                "png", "image/png", "webp", "image/webp", "jpg", "image/jpeg", "jpeg", "image/jpeg", "wasm", "application/wasm",
                "css", "text/css", "ogg", "audio/ogg", "mp3", "audio/mpeg", "wav", "audio/wav", "woff2", "font/woff2", "woff", "font/woff",
                "txt", "text/plain", "lua", "text/plain", "svg", "image/svg+xml", "gif", "image/gif"};
        for (int i = 0; i < t.length; i += 2) TYPES.put(t[i], t[i + 1]);
    }

    private final ZipFile pak;
    private final File cache;
    private final Log2 log;
    private ServerSocket server;
    private volatile boolean running;
    private volatile Socket tcp;            // kết nối game hiện tại (1 phiên)
    volatile long up, down;                 // byte đã chuyển

    H5Server(File pakFile, File cacheDir, Log2 log) throws IOException {
        this.pak = new ZipFile(pakFile);
        this.cache = cacheDir;
        this.log = log;
    }

    int start() throws IOException {
        server = new ServerSocket();
        server.bind(new InetSocketAddress(InetAddress.getByName("127.0.0.1"), 0));
        running = true;
        Thread t = new Thread(() -> {
            while (running) {
                try {
                    Socket s = server.accept();
                    Thread w = new Thread(() -> handle(s), "h5-http");
                    w.setDaemon(true);
                    w.start();
                } catch (IOException e) {
                    if (running) Log.w("H5", "accept", e);
                }
            }
        }, "h5-server");
        t.setDaemon(true);
        t.start();
        return server.getLocalPort();
    }

    void stop() {
        running = false;
        try { if (server != null) server.close(); } catch (IOException ignored) {}
        try { if (tcp != null) tcp.close(); } catch (IOException ignored) {}
        try { pak.close(); } catch (IOException ignored) {}
    }

    boolean gameConnected() { Socket t = tcp; return t != null && t.isConnected() && !t.isClosed(); }

    // ------------------------------------------------------------------ HTTP
    private void handle(Socket s) {
        try {
            s.setTcpNoDelay(true);
            InputStream in = s.getInputStream();
            OutputStream out = s.getOutputStream();
            while (true) {
                String head = readHead(in);
                if (head == null) break;
                String[] lines = head.split("\r\n");
                String[] rq = lines[0].split(" ");
                if (rq.length < 2) break;
                Map<String, String> h = new HashMap<>();
                for (int i = 1; i < lines.length; i++) {
                    int k = lines[i].indexOf(':');
                    if (k > 0) h.put(lines[i].substring(0, k).trim().toLowerCase(Locale.ROOT), lines[i].substring(k + 1).trim());
                }
                String path = rq[1];
                int q = path.indexOf('?');
                if (q >= 0) path = path.substring(0, q);
                if ("/ws".equals(path) && h.containsKey("sec-websocket-key")) {
                    websocket(s, in, out, h.get("sec-websocket-key"));
                    return;
                }
                byte[] body;
                String name;
                try {
                    if (path.equals("/") || path.equals("/index.html")) {
                        name = "index.html";
                        body = index();
                    } else if (path.startsWith("/web-assets/dev/")) {
                        name = path.substring("/web-assets/dev/".length());
                        body = data(java.net.URLDecoder.decode(name, "UTF-8"));
                    } else {
                        name = path.substring(1);
                        body = entry("client/" + name);
                    }
                } catch (Exception e) {
                    body = null;
                    name = path;
                }
                if (body == null) {
                    out.write(("HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: keep-alive\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
                } else {
                    String ext = name.substring(name.lastIndexOf('.') + 1).toLowerCase(Locale.ROOT);
                    String ct = TYPES.containsKey(ext) ? TYPES.get(ext) : "application/octet-stream";
                    out.write(("HTTP/1.1 200 OK\r\nContent-Type: " + ct + "\r\nContent-Length: " + body.length
                            + "\r\nCache-Control: no-cache\r\nAccess-Control-Allow-Origin: *\r\nConnection: keep-alive\r\n\r\n")
                            .getBytes(StandardCharsets.US_ASCII));
                    out.write(body);
                }
                out.flush();
            }
        } catch (IOException ignored) {
        } finally {
            try { s.close(); } catch (IOException ignored) {}
        }
    }

    private static String readHead(InputStream in) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        int st = 0, c;
        while ((c = in.read()) >= 0) {
            b.write(c);
            st = (c == '\r' && (st == 0 || st == 2)) ? st + 1 : (c == '\n' && (st == 1 || st == 3)) ? st + 1 : 0;
            if (st == 4) return b.toString("ISO-8859-1");
            if (b.size() > 65536) return null;
        }
        return null;
    }

    private byte[] index() throws IOException {
        String html = new String(entry("client/index.html"), StandardCharsets.UTF_8);
        String inj = "<script>window.__TSNEWBIE_APP='android';window.__TSNEWBIE_SERVER=location.origin;</script>";
        return html.replaceFirst("<head>", "<head>" + inj).getBytes(StandardCharsets.UTF_8);
    }

    private byte[] entry(String name) throws IOException {
        ZipEntry e;
        synchronized (pak) { e = pak.getEntry(name); }
        if (e == null) return null;
        synchronized (pak) {
            try (InputStream in = pak.getInputStream(e)) { return readAll(in); }
        }
    }

    private byte[] data(String rel) throws IOException {
        if (rel.contains("..")) return null;
        byte[] b = entry("data/" + rel);
        if (b != null) return b;
        File f = new File(cache, rel);
        if (f.isFile()) {
            try (InputStream in = new java.io.FileInputStream(f)) { return readAll(in); }
        }
        HttpURLConnection c = (HttpURLConnection) new URL(CDN + rel).openConnection();
        c.setConnectTimeout(15000);
        c.setReadTimeout(30000);
        try {
            if (c.getResponseCode() != 200) return null;
            byte[] raw;
            try (InputStream in = c.getInputStream()) { raw = readAll(in); }
            byte[] plain = tse1(raw);
            File dir = f.getParentFile();
            if (dir != null && (dir.isDirectory() || dir.mkdirs())) {
                File tmp = new File(f.getPath() + ".part");
                try (FileOutputStream o = new FileOutputStream(tmp)) { o.write(plain); }
                if (!tmp.renameTo(f)) tmp.delete();
            }
            return plain;
        } finally {
            c.disconnect();
        }
    }

    static byte[] tse1(byte[] buf) {
        if (buf.length < 20 || buf[0] != 'T' || buf[1] != 'S' || buf[2] != 'E' || buf[3] != '1') return buf;
        try {
            byte[] key = new byte[KA.length];
            for (int i = 0; i < KA.length; i++) key[i] = (byte) (KA[i] ^ KB[(i * 7) % KB.length]);
            byte[] iv = new byte[16];
            System.arraycopy(buf, 4, iv, 0, 16);
            Cipher c = Cipher.getInstance("AES/CTR/NoPadding");
            c.init(Cipher.DECRYPT_MODE, new SecretKeySpec(key, "AES"), new IvParameterSpec(iv));
            return c.doFinal(buf, 20, buf.length - 20);
        } catch (Exception e) {
            return buf;
        }
    }

    private static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        byte[] t = new byte[65536];
        int n;
        while ((n = in.read(t)) > 0) b.write(t, 0, n);
        return b.toByteArray();
    }

    // ------------------------------------------------------------- WebSocket
    private void websocket(Socket s, InputStream in, OutputStream out, String key) throws IOException {
        String acc;
        try {
            MessageDigest sha = MessageDigest.getInstance("SHA-1");
            acc = android.util.Base64.encodeToString(sha.digest((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
                    .getBytes(StandardCharsets.US_ASCII)), android.util.Base64.NO_WRAP);
        } catch (Exception e) { throw new IOException(e); }
        out.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: "
                + acc + "\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
        out.flush();
        Socket t = new Socket();
        try {
            t.connect(new InetSocketAddress(GAME_HOST, GAME_PORT), 10000);
            t.setTcpNoDelay(true);
        } catch (IOException e) {
            log.log("❌ Không nối được server TS Legend: " + e.getMessage());
            wsSend(out, 8, new byte[]{0x03, (byte) 0xF3});
            return;
        }
        Socket old = tcp;
        tcp = t;
        if (old != null) try { old.close(); } catch (IOException ignored) {}
        log.log("🔌 Đã nối server TS Legend");
        synchronized (out) { wsSend(out, 1, "{\"type\":\"connected\"}".getBytes(StandardCharsets.UTF_8)); }
        Thread dn = new Thread(() -> pumpDown(t, out), "h5-down");
        dn.setDaemon(true);
        dn.start();
        OutputStream to = t.getOutputStream();
        try {
            while (true) {
                int b0 = in.read(), b1 = in.read();
                if (b0 < 0 || b1 < 0) break;
                int op = b0 & 0x0F;
                long len = b1 & 0x7F;
                if (len == 126) len = ((in.read() & 0xFF) << 8) | (in.read() & 0xFF);
                else if (len == 127) { len = 0; for (int i = 0; i < 8; i++) len = (len << 8) | (in.read() & 0xFF); }
                byte[] mask = new byte[4];
                if ((b1 & 0x80) != 0) readFully(in, mask);
                byte[] d = new byte[(int) len];
                readFully(in, d);
                for (int i = 0; i < d.length; i++) d[i] ^= mask[i & 3];
                if (op == 8) break;
                if (op == 9) { synchronized (out) { wsSend(out, 10, d); } continue; }
                if (op != 1 && op != 2) continue;
                if (d.length >= 2 && d[0] == 1 && d[1] == 0 && indexOf(d, new byte[]{'C', 'V'}) < 0) {
                    byte[] n = new byte[d.length + LOGIN_TAIL.length];
                    System.arraycopy(d, 0, n, 0, d.length);
                    System.arraycopy(LOGIN_TAIL, 0, n, d.length, LOGIN_TAIL.length);
                    d = n;
                    try {
                        int al = d[12] & 0xFF, pl = d[13 + al] & 0xFF;
                        String who = new String(d, 13, al, "UTF-8");
                        log.log("🔑 Game gửi đăng nhập: tài khoản \"" + who + "\" (" + al + " ký tự), mật khẩu " + pl + " ký tự");
                    } catch (Exception ignored) {}
                }
                byte[] raw = new byte[6 + d.length];
                raw[0] = (byte) 0xC0; raw[1] = (byte) 0x91;
                raw[2] = (byte) (raw.length & 0xFF); raw[3] = (byte) ((raw.length >> 8) & 0xFF);
                System.arraycopy(d, 0, raw, 6, d.length);
                for (int i = 0; i < raw.length; i++) raw[i] ^= (byte) 0xAD;
                synchronized (to) { to.write(raw); to.flush(); }
                up += raw.length;
            }
        } catch (IOException ignored) {
        } finally {
            try { t.close(); } catch (IOException ignored) {}
            if (tcp == t) tcp = null;
            log.log("🔌 Ngắt kết nối server TS Legend");
        }
    }

    private void pumpDown(Socket t, OutputStream out) {
        byte[] buf = new byte[1 << 20];
        int n = 0;
        try {
            InputStream in = t.getInputStream();
            byte[] tmp = new byte[65536];
            int r;
            while ((r = in.read(tmp)) > 0) {
                down += r;
                if (n + r > buf.length) { byte[] nb = new byte[Math.max(buf.length * 2, n + r)]; System.arraycopy(buf, 0, nb, 0, n); buf = nb; }
                for (int i = 0; i < r; i++) buf[n + i] = (byte) (tmp[i] ^ 0xAD);
                n += r;
                int off = 0;
                while (n - off >= 6) {
                    if ((buf[off] & 0xFF) != 0xC0 || (buf[off + 1] & 0xFF) != 0x91) { off++; continue; }
                    int len = (buf[off + 2] & 0xFF) | ((buf[off + 3] & 0xFF) << 8);
                    if (len < 6) { off++; continue; }
                    if (n - off < len) break;
                    byte[] body = new byte[len - 6];
                    System.arraycopy(buf, off + 6, body, 0, body.length);
                    if (body.length >= 4 && body[0] == 0 && body[1] == 0) {
                        int cause = body[3] & 0xFF;
                        log.log("⛔ Server ngắt kết nối, mã " + cause + (cause == 17 ? " (game hiện \"Sai phiên bản\": thường là sai tài khoản / mật khẩu)"
                                : cause == 19 ? " (tài khoản đang đăng nhập nơi khác)" : cause == 3 ? " (sai đăng nhập 3 lần)" : ""));
                    }
                    synchronized (out) { wsSend(out, 2, body); }
                    off += len;
                }
                if (off > 0) { System.arraycopy(buf, off, buf, 0, n - off); n -= off; }
            }
        } catch (IOException ignored) {
        } finally {
            try { synchronized (out) { wsSend(out, 8, new byte[]{0x03, (byte) 0xE8}); } } catch (IOException ignored) {}
        }
    }

    private static void wsSend(OutputStream out, int op, byte[] d) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream(d.length + 10);
        b.write(0x80 | op);
        if (d.length < 126) b.write(d.length);
        else if (d.length < 65536) { b.write(126); b.write(d.length >> 8); b.write(d.length & 0xFF); }
        else { b.write(127); for (int i = 7; i >= 0; i--) b.write((int) (((long) d.length >> (8 * i)) & 0xFF)); }
        b.write(d);
        out.write(b.toByteArray());
        out.flush();
    }

    private static void readFully(InputStream in, byte[] b) throws IOException {
        int o = 0;
        while (o < b.length) {
            int r = in.read(b, o, b.length - o);
            if (r < 0) throw new IOException("eof");
            o += r;
        }
    }

    private static int indexOf(byte[] a, byte[] p) {
        outer:
        for (int i = 0; i + p.length <= a.length; i++) {
            for (int j = 0; j < p.length; j++) if (a[i + j] != p[j]) continue outer;
            return i;
        }
        return -1;
    }

    private static byte[] hex(String s) {
        byte[] b = new byte[s.length() / 2];
        for (int i = 0; i < b.length; i++) b[i] = (byte) Integer.parseInt(s.substring(2 * i, 2 * i + 2), 16);
        return b;
    }
}
