package com.fen.tsrealm;

import android.content.Context;
import android.content.Intent;
import android.net.VpnService;
import android.os.ParcelFileDescriptor;
import android.util.Log;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;

import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.util.ArrayDeque;
import java.util.Map;
import java.util.Random;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Chế độ "📡 Game thật (VPN)".
 *
 * VPN chỉ bắt app game TS Legend chính thức (addAllowedApplication) và chỉ địa chỉ server game (addRoute host/32);
 * mọi mạng khác đi thẳng. Gói IP từ game vào tun: dựng một TCP tối giản (bắt tay, ACK, cửa sổ, gửi lại khi mất)
 * rồi chuyển NGUYÊN byte qua một socket thật (protect) tới server. Bản sao byte hai chiều đưa cho Python
 * (realm/vpn_tap.py) để giải khung + hiện trạng thái + ghi .pcap. Byte của game không bị sửa; bot chỉ CHÈN thêm
 * nguyên gói của mình (inject) vào chiều game -> server, đúng lúc luồng của game đang ở ranh giới gói (không cắt
 * đôi gói của game). Trả lời của server cho gói bot vẫn tới game như thường.
 */
public class GameVpn extends VpnService {
    static final String ACTION_START = "com.fen.tsrealm.VPN_START";
    static final String ACTION_STOP = "com.fen.tsrealm.VPN_STOP";
    static final String GAME_PKG = "mycard.chinesegamer.tsm";

    /** Bundle ID game đang chọn (app chính thức hoặc bản clone fen điền ở 📡). */
    static String pkg(Context c) {
        String p = c.getSharedPreferences("vpn", Context.MODE_PRIVATE).getString("game_pkg", GAME_PKG).trim();
        return p.isEmpty() ? GAME_PKG : p;
    }
    private static final String TAG = "GameVpn";
    private static final String TUN_IP = "10.111.0.1";
    private static final int MSS = 1360;
    private static final int TUN_MTU = 1500;

    static volatile boolean running;
    static volatile String lastError = "";
    static volatile String appNote = "";

    private ParcelFileDescriptor tun;
    private FileOutputStream tunOut;
    private Thread reader;
    private byte[] serverIp;
    private int serverPort;
    private final Map<Integer, Conn> conns = new ConcurrentHashMap<>();
    private final ExecutorService tapExec = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "vpn-tap");
        t.setDaemon(true);
        return t;
    });
    private PyObject tap;
    private int nextCid = 1;
    private static volatile GameVpn self;
    private volatile Conn last;                     // kết nối game gần nhất (để chèn gói bot)

    /** Python (vpn_tap.VpnClient.send) gọi: chèn 1 gói đủ khung (đã XOR) vào kết nối game đang mở. */
    /** Mã gói game (op << 8 | sub) không chuyển lên server — Python đặt khi bot đang đánh Ải / Boss trong game thật. */
    static volatile int[] blocked = new int[0];

    public static void block(int[] codes) {
        blocked = codes == null ? new int[0] : codes.clone();
    }

    /** Bot đang tự chạy sự kiện NPC (PB đội, Tháp, Boss TG…): giấu khung thoại / bảng tương tác của sự kiện khỏi game
     *  (S:014-001..006 kiểu 1 nói chuyện, 6 tương tác) — bot tự bấm tiếp; game khỏi kẹt hộp thoại sau khi vào map. */
    static volatile boolean hideTalk;

    /** Trả lời của server cho lệnh BOT tự gửi (vd C:054-001 hỏi giá mua lượt PB): game nhận được sẽ bật hộp xác nhận
     *  (Đồng ý / Huỷ) nằm treo trên màn hình dù bot đã mua xong -> nuốt 1 khung trả lời (op << 8 | sub) trong ``ms``. */
    private static final java.util.concurrent.ConcurrentHashMap<Integer, Long> swallow =
            new java.util.concurrent.ConcurrentHashMap<>();

    public static void swallowReply(int code, int ms) {
        swallow.put(code, System.currentTimeMillis() + ms);
    }

    private static boolean swallowed(byte[] all, int i, int len) {
        if (swallow.isEmpty() || len < 8) return false;
        int code = (((all[i + 6] ^ 0xAD) & 0xFF) << 8) | ((all[i + 7] ^ 0xAD) & 0xFF);
        Long dl = swallow.get(code);
        if (dl == null) return false;
        swallow.remove(code);
        return System.currentTimeMillis() <= dl;
    }

    public static void hideTalk(boolean on) {
        hideTalk = on;
    }

    /** Python gọi: chèn 1 khung server -> game (vd S:006-001 cho chính nhân vật đi bộ tới 1 điểm: game tự tìm đường,
     *  tự đi và tự gửi C:006-001 như người bấm). */
    public static boolean injectToGame(byte[] frame) {
        GameVpn v = self;
        Conn c = v == null ? null : v.last;
        if (c == null || c.closed) return false;
        return c.injectDown(frame);
    }

    public static boolean inject(byte[] frame) {   // public: Chaquopy chỉ gọi được thành phần public
        GameVpn v = self;
        Conn c = v == null ? null : v.last;
        if (c == null || c.closed || c.out == null) return false;
        return c.inject(frame);
    }
    private final Random rnd = new Random();

    static void start(Context c, String host, int port) {
        Intent i = new Intent(c, GameVpn.class).setAction(ACTION_START).putExtra("host", host).putExtra("port", port);
        c.startService(i);
    }

    static void stop(Context c) {
        c.startService(new Intent(c, GameVpn.class).setAction(ACTION_STOP));
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String a = intent == null ? null : intent.getAction();
        if (ACTION_STOP.equals(a)) {
            shutdown();
            stopSelf();
            return START_NOT_STICKY;
        }
        if (ACTION_START.equals(a) && !running) {
            String host = intent.getStringExtra("host");
            serverPort = intent.getIntExtra("port", 6613);
            new Thread(() -> begin(host), "vpn-start").start();
        }
        return START_NOT_STICKY;
    }

    private void begin(String host) {
        try {
            serverIp = InetAddress.getByName(host).getAddress();
            tap = Python.getInstance().getModule("realm.vpn_tap");
            java.io.File dir = getExternalFilesDir("captures");
            if (dir == null) dir = new java.io.File(getFilesDir(), "captures");
            Py.callNow("lg_rules_set", "VPN", getSharedPreferences("tab_VPN", MODE_PRIVATE).getString("lg_rules", "{}"));   // rule ⚔ phải có trước trận đầu
            tap.callAttr("start", dir.getAbsolutePath(), host, serverPort);
            Builder b = new Builder()
                    .setSession("TS Realm · Game thật")
                    .setMtu(TUN_MTU)
                    .addAddress(TUN_IP, 32)
                    .addRoute(host, 32);
            // chỉ app game (bản đang chọn + bản chính thức nếu có); app khác không đi qua VPN
            String want = pkg(this);
            int ok = 0;
            for (String p : new String[]{want, GAME_PKG}) {
                if (ok > 0 && p.equals(want)) continue;
                try { b.addAllowedApplication(p); ok++; } catch (Exception ignored) {}
            }
            appNote = ok > 0 ? "" : "Chưa cài app game " + want + ": VPN bắt mọi app tới " + host;
            try { getPackageManager().getPackageInfo(want, 0); }
            catch (Exception e) { if (ok > 0) appNote = "Không thấy app " + want + " — VPN chỉ bắt " + GAME_PKG; }
            tun = b.establish();
            if (tun == null) throw new IOException("Android chưa cho phép VPN");
            tunOut = new FileOutputStream(tun.getFileDescriptor());
            running = true;
            self = this;
            lastError = "";
            reader = new Thread(this::readLoop, "vpn-tun");
            reader.start();
        } catch (Throwable e) {
            lastError = String.valueOf(e.getMessage());
            Log.w(TAG, "start", e);
            shutdown();
            stopSelf();
        }
    }

    private void shutdown() {
        running = false;
        if (self == this) self = null;
        for (Conn c : conns.values()) c.close("VPN tắt");
        conns.clear();
        try { if (tun != null) tun.close(); } catch (IOException ignored) {}
        tun = null;
        if (reader != null) reader.interrupt();
        tapExec.execute(() -> { try { if (tap != null) tap.callAttr("stop"); } catch (Throwable ignored) {} });
    }

    @Override
    public void onRevoke() {               // người dùng tắt VPN trong Cài đặt / VPN khác chiếm chỗ
        shutdown();
        super.onRevoke();
    }

    @Override
    public void onDestroy() {
        shutdown();
        super.onDestroy();
    }

    // ---------------------------------------------------------------- tun
    private void readLoop() {
        byte[] buf = new byte[32767];
        try (FileInputStream in = new FileInputStream(tun.getFileDescriptor())) {
            while (running) {
                int n = in.read(buf);
                if (n <= 0) continue;
                try {
                    onIp(buf, n);
                } catch (Throwable e) {
                    Log.w(TAG, "ip", e);
                }
            }
        } catch (Throwable e) {
            if (running) lastError = "đọc tun: " + e.getMessage();
        }
    }

    private void onIp(byte[] p, int n) {
        if (n < 40 || (p[0] >> 4 & 15) != 4 || (p[9] & 0xFF) != 6) return;          // chỉ IPv4 TCP
        int ihl = (p[0] & 15) * 4;
        int tot = u16(p, 2);
        if (tot > n) return;
        int t = ihl;
        int sport = u16(p, t), dport = u16(p, t + 2);
        if (dport != serverPort || !sameIp(p, 16, serverIp)) return;
        long seq = u32(p, t + 4), ack = u32(p, t + 8);
        int doff = (p[t + 12] >> 4 & 15) * 4;
        int fl = p[t + 13] & 0xFF;
        int win = u16(p, t + 14);
        int dlen = tot - ihl - doff;
        byte[] src = {p[12], p[13], p[14], p[15]};
        Conn c = conns.get(sport);
        if ((fl & 0x04) != 0) {                                    // RST
            if (c != null) c.close("game ngắt (RST)");
            return;
        }
        if ((fl & 0x02) != 0 && (fl & 0x10) == 0) {               // SYN mới
            if (c != null) {
                if (c.clientIsn == seq) { c.resendSynAck(); return; }   // SYN gửi lại
                c.close("SYN mới");
            }
            int mss = MSS;
            for (int o = t + 20; o + 1 < t + doff; ) {              // đọc MSS của game
                int k = p[o] & 0xFF;
                if (k == 0) break;
                if (k == 1) { o++; continue; }
                int l = p[o + 1] & 0xFF;
                if (k == 2 && l == 4) mss = Math.min(MSS, u16(p, o + 2));
                if (l < 2) break;
                o += l;
            }
            c = new Conn(nextCid++, src, sport, seq, mss, win);
            conns.put(sport, c);
            c.open();
            return;
        }
        if (c == null) {                                          // gói của kết nối không biết: đá RST
            sendRst(src, sport, ack, seq + dlen + ((fl & 1) != 0 ? 1 : 0));
            return;
        }
        c.onSegment(p, ihl + doff, dlen, seq, ack, fl, win);
    }

    // ---------------------------------------------------------------- một kết nối game <-> server
    private final class Conn {
        final int cid;
        final byte[] cip;
        final int cport;
        final long clientIsn;
        final int mss;
        final long isn;
        volatile long sndNxt, sndUna, rcvNxt;
        volatile int peerWin;
        volatile boolean established, closed, finSent, finRcvd;
        Socket sock;
        OutputStream out;
        final ExecutorService wr;
        final ArrayDeque<long[]> unacked = new ArrayDeque<>();      // {seq, len, sentAt} — dữ liệu trong ``sent``
        final java.util.HashMap<Long, byte[]> sent = new java.util.HashMap<>();
        long lastProgress = System.currentTimeMillis();
        // ranh giới gói của luồng game -> server (chỉ dùng trong luồng wr): chèn gói bot đúng chỗ
        private int frameLeft, hdrHave;
        private final byte[] hdr = new byte[4];
        private boolean desync;
        /** Game từ 2.7 (25/12): mỗi gói có thêm 8 byte xác thực ở cuối. Bỏ / chèn gói là phiên bị ngắt (pcap 25/12
         *  09:01:32: vừa chặn 5 gói C:32-01 là rớt) -> kết nối kiểu này chỉ chuyển nguyên byte và đọc, không đụng gói. */
        volatile boolean signed;
        private final ArrayDeque<byte[]> pending = new ArrayDeque<>();

        Conn(int cid, byte[] cip, int cport, long clientIsn, int mss, int win) {
            this.cid = cid;
            this.cip = cip;
            this.cport = cport;
            this.clientIsn = clientIsn;
            this.mss = mss;
            this.isn = rnd.nextInt() & 0xFFFFFFFFL;
            this.sndNxt = (isn + 1) & 0xFFFFFFFFL;
            this.sndUna = sndNxt;
            this.rcvNxt = (clientIsn + 1) & 0xFFFFFFFFL;
            this.peerWin = win;
            wr = Executors.newSingleThreadExecutor(r -> {
                Thread t = new Thread(r, "vpn-w" + cid);
                t.setDaemon(true);
                return t;
            });
        }

        void open() {
            wr.execute(() -> {
                try {
                    Socket s = new Socket();
                    protect(s);                                     // socket này đi thẳng, không vòng lại VPN
                    s.setTcpNoDelay(true);
                    s.connect(new InetSocketAddress(InetAddress.getByAddress(serverIp), serverPort), 10000);
                    sock = s;
                    out = s.getOutputStream();
                    last = this;
                    tapEvent("open", "port " + cport);
                    resendSynAck();
                    Thread rd = new Thread(this::serverLoop, "vpn-r" + cid);
                    rd.setDaemon(true);
                    rd.start();
                    Thread rt = new Thread(this::retransmitLoop, "vpn-t" + cid);
                    rt.setDaemon(true);
                    rt.start();
                } catch (IOException e) {
                    tapEvent("close", "không nối được server: " + e.getMessage());
                    sendRst(cip, cport, 0, rcvNxt);
                    conns.remove(cport);
                }
            });
        }

        void resendSynAck() {
            writeTun(build(cip, cport, isn, rcvNxt, 0x12, null, 0, 0, true));
        }

        void onSegment(byte[] p, int off, int len, long seq, long ack, int fl, int win) {
            if (closed) return;
            peerWin = win;
            if ((fl & 0x10) != 0) onAck(ack);
            if (!established && (fl & 0x10) != 0 && ack == sndNxt) established = true;
            if (len > 0) {
                if (seq == rcvNxt) {
                    final byte[] d = new byte[len];
                    System.arraycopy(p, off, d, 0, len);
                    rcvNxt = (rcvNxt + len) & 0xFFFFFFFFL;
                    wr.execute(() -> {
                        try {
                            pass(d);
                            flushPending();
                            out.flush();
                        } catch (IOException e) {
                            close("ghi server lỗi: " + e.getMessage());
                        }
                    });
                    tapFeed("C", d);
                }
                sendAck();                                          // cả gói trùng / lệch: báo lại chỗ đang đợi
            }
            if ((fl & 0x01) != 0 && !finRcvd && seq + len == rcvNxt) {   // game đóng chiều gửi
                finRcvd = true;
                rcvNxt = (rcvNxt + 1) & 0xFFFFFFFFL;
                sendAck();
                wr.execute(() -> { try { sock.shutdownOutput(); } catch (Exception ignored) {} });
                if (finSent) close("đóng");
            }
        }

        /**
         * Chuyển byte game -> server theo từng khung c0 91 + độ dài (u16, cả đầu; đã XOR 0xAD). Gom đủ 1 khung mới gửi,
         * để bỏ được khung game bị chặn (blocked: vd C:0d-04 rời phó bản khi bot đang đánh Ải — nút "nhận quà" trên
         * bảng kết quả cũ của game) và chèn gói bot đúng ranh giới. Lệch khung thì chuyển thẳng như cũ.
         */
        private final java.io.ByteArrayOutputStream cur = new java.io.ByteArrayOutputStream();

        private void pass(byte[] d) throws IOException {
            int i = 0;
            while (i < d.length) {
                if (desync) { out.write(d, i, d.length - i); return; }
                if (frameLeft > 0) {
                    int k = Math.min(frameLeft, d.length - i);
                    cur.write(d, i, k);
                    frameLeft -= k;
                    i += k;
                    if (frameLeft == 0) endFrame();
                    continue;
                }
                hdr[hdrHave++] = (byte) (d[i] ^ 0xAD);
                cur.write(d[i]);
                i++;
                if (hdrHave == 4) {
                    hdrHave = 0;
                    if ((hdr[0] & 0xFF) != 0xC0 || (hdr[1] & 0xFF) != 0x91) {
                        desync = true;
                        out.write(cur.toByteArray());
                        cur.reset();
                        continue;
                    }
                    frameLeft = Math.max(0, ((hdr[2] & 0xFF) | (hdr[3] & 0xFF) << 8) - 4);
                    if (frameLeft == 0) endFrame();
                }
            }
        }

        /** Nhận ra game có xác thực gói: bắt tay có 8d-03, hoặc nhịp C:0a-00 dài hơn 9 byte. */
        private void checkSigned(int op, int sub, int len, boolean fromGame) {
            if (!signed && (op == 0x8D && sub == 0x03 || fromGame && op == 0x0A && sub == 0x00 && len > 9)) {
                signed = true;
            }
        }

        private void endFrame() throws IOException {
            byte[] f = cur.toByteArray();
            cur.reset();
            if (f.length >= 8) {
                int code = ((f[6] ^ 0xAD) & 0xFF) << 8 | ((f[7] ^ 0xAD) & 0xFF);
                checkSigned(code >> 8, code & 0xFF, f.length, true);
                if (!signed) for (int b : blocked) if (b == code) { tapEvent("drop", String.format("%04x", code)); return; }
            }
            out.write(f);
        }

        private boolean atBoundary() {
            return frameLeft == 0 && hdrHave == 0 && !desync;
        }

        private void flushPending() throws IOException {
            while (!pending.isEmpty() && atBoundary()) {
                byte[] f = pending.pollFirst();
                if (signed) continue;
                out.write(f);
                tapFeed("I", f);
            }
        }

        boolean inject(byte[] frame) {
            if (signed) return false;
            final byte[] f = frame.clone();
            try {
                wr.execute(() -> {
                    try {
                        pending.addLast(f);
                        flushPending();                     // game đang giữa gói: đợi game gửi hết gói rồi mới chèn
                        out.flush();
                    } catch (IOException e) {
                        close("ghi server lỗi: " + e.getMessage());
                    }
                });
            } catch (Exception e) { return false; }
            return true;
        }

        // ---- chiều server -> game: chia theo khung để chèn khung của bot đúng ranh giới / giấu khung thoại
        private final Object dsLock = new Object();
        private byte[] dsPart = new byte[0];
        private boolean dsDesync;
        private final ArrayDeque<byte[]> dsPending = new ArrayDeque<>();

        private boolean hiddenTalk(byte[] all, int i, int len) {
            if (!hideTalk || len < 14) return false;
            int op = (all[i + 6] ^ 0xAD) & 0xFF, sub = (all[i + 7] ^ 0xAD) & 0xFF;
            if (op != 0x14 || sub < 1 || sub > 6) return false;
            int kind = (all[i + 9 + 4] ^ 0xAD) & 0xFF;                // kiểu kết quả sự kiện
            // khung thoại (1): có Trợ năng thì để game hiện, bot chạm OK thật (TapService); chưa bật thì giấu, bot tự đi tiếp
            return kind == 6 || (kind == 1 && !TapService.ready());
        }

        private void fromServer(byte[] d) throws InterruptedException {
            byte[] outb;
            synchronized (dsLock) {
                if (dsDesync) outb = d;
                else {
                    byte[] all = new byte[dsPart.length + d.length];
                    System.arraycopy(dsPart, 0, all, 0, dsPart.length);
                    System.arraycopy(d, 0, all, dsPart.length, d.length);
                    java.io.ByteArrayOutputStream o = new java.io.ByteArrayOutputStream(all.length + 64);
                    int i = 0;
                    while (all.length - i >= 4) {
                        int h0 = (all[i] ^ 0xAD) & 0xFF, h1 = (all[i + 1] ^ 0xAD) & 0xFF;
                        int len = ((all[i + 2] ^ 0xAD) & 0xFF) | (((all[i + 3] ^ 0xAD) & 0xFF) << 8);
                        if (h0 != 0xC0 || h1 != 0x91 || len < 4) { dsDesync = true; break; }
                        if (all.length - i < len) break;
                        if (len >= 8) checkSigned((all[i + 6] ^ 0xAD) & 0xFF, (all[i + 7] ^ 0xAD) & 0xFF, len, false);
                        if (signed) o.write(all, i, len);
                        else if (hiddenTalk(all, i, len)) tapEvent("hide", "thoại sự kiện");
                        else if (swallowed(all, i, len)) tapEvent("hide", "hộp xác nhận (bot tự làm)");
                        else o.write(all, i, len);
                        i += len;
                    }
                    if (dsDesync) {
                        o.write(all, i, all.length - i);
                        dsPart = new byte[0];
                    } else {
                        dsPart = java.util.Arrays.copyOfRange(all, i, all.length);
                        if (dsPart.length == 0) while (!dsPending.isEmpty()) {
                            byte[] f = dsPending.pollFirst();
                            if (signed) continue;
                            o.write(f, 0, f.length);
                        }
                    }
                    outb = o.toByteArray();
                }
            }
            if (outb.length > 0) toGame(outb);
        }

        boolean injectDown(byte[] frame) {
            if (signed) return false;
            byte[] f = frame.clone();
            boolean now;
            synchronized (dsLock) {
                now = !dsDesync && dsPart.length == 0;
                if (!now && !dsDesync) dsPending.addLast(f);
            }
            if (now) {
                new Thread(() -> { try { toGame(f); } catch (InterruptedException ignored) {} }, "vpn-down").start();
            }
            return true;
        }

        /** Gửi byte cho game (tôn trọng cửa sổ, cắt theo MSS). */
        private void toGame(byte[] d) throws InterruptedException {
            synchronized (unacked) {
                for (int off = 0; off < d.length; ) {
                    int n = Math.min(mss, d.length - off);
                    long wait0 = System.currentTimeMillis();
                    while (!closed && ((sndNxt - sndUna) & 0xFFFFFFFFL) + n > Math.max(peerWin, mss)
                            && System.currentTimeMillis() - wait0 < 15000) {
                        unacked.wait(200);
                    }
                    byte[] seg = java.util.Arrays.copyOfRange(d, off, off + n);
                    long seq = sndNxt;
                    sent.put(seq, seg);
                    unacked.addLast(new long[]{seq, n, System.currentTimeMillis()});
                    sndNxt = (sndNxt + n) & 0xFFFFFFFFL;
                    writeTun(build(cip, cport, seq, rcvNxt, 0x18, seg, 0, n, false));
                    off += n;
                }
            }
        }

        private void onAck(long ack) {
            synchronized (unacked) {
                long d = (ack - sndUna) & 0xFFFFFFFFL;
                long fly = (sndNxt - sndUna) & 0xFFFFFFFFL;
                if (d == 0 || d > fly + 1) return;
                sndUna = ack;
                lastProgress = System.currentTimeMillis();
                while (!unacked.isEmpty()) {
                    long[] s = unacked.peekFirst();
                    long end = (s[0] + s[1]) & 0xFFFFFFFFL;
                    if (((ack - end) & 0xFFFFFFFFL) < 0x80000000L) {
                        unacked.pollFirst();
                        sent.remove(s[0]);
                    } else break;
                }
                unacked.notifyAll();
            }
        }

        private void serverLoop() {
            byte[] b = new byte[mss];
            try {
                InputStream in = sock.getInputStream();
                while (!closed) {
                    int n = in.read(b);
                    if (n < 0) break;
                    if (n == 0) continue;
                    byte[] d = new byte[n];
                    System.arraycopy(b, 0, d, 0, n);
                    tapFeed("S", d);
                    fromServer(d);
                }
            } catch (Exception e) {
                if (!closed) tapEvent("close", "server: " + e.getMessage());
            }
            if (!closed) {                                          // server đóng: gửi FIN cho game
                synchronized (unacked) {
                    finSent = true;
                    writeTun(build(cip, cport, sndNxt, rcvNxt, 0x11, null, 0, 0, false));
                    sndNxt = (sndNxt + 1) & 0xFFFFFFFFL;
                }
                if (finRcvd) close("đóng");
                else {
                    try { Thread.sleep(3000); } catch (InterruptedException ignored) {}
                    close("server đóng");
                }
            }
        }

        private void retransmitLoop() {
            while (!closed && running) {
                try { Thread.sleep(300); } catch (InterruptedException e) { return; }
                synchronized (unacked) {
                    if (unacked.isEmpty() || System.currentTimeMillis() - lastProgress < 700) continue;
                    int k = 0;
                    for (long[] s : unacked) {                       // gửi lại phần chưa được ACK
                        byte[] d = sent.get(s[0]);
                        if (d == null) continue;
                        writeTun(build(cip, cport, s[0], rcvNxt, 0x18, d, 0, d.length, false));
                        if (++k >= 8) break;
                    }
                    lastProgress = System.currentTimeMillis();
                }
            }
        }

        void sendAck() {
            writeTun(build(cip, cport, sndNxt, rcvNxt, 0x10, null, 0, 0, false));
        }

        void close(String why) {
            if (closed) return;
            closed = true;
            conns.remove(cport, this);
            try { if (sock != null) sock.close(); } catch (IOException ignored) {}
            if (!finSent || !finRcvd) sendRst(cip, cport, sndNxt, rcvNxt);
            synchronized (unacked) { unacked.notifyAll(); }
            wr.shutdown();
            tapEvent("close", why);
        }

        private void tapFeed(String d, byte[] data) {
            final PyObject t = tap;
            if (t == null) return;
            tapExec.execute(() -> { try { t.callAttr("feed", cid, d, data); } catch (Throwable ignored) {} });
        }

        private void tapEvent(String kind, String info) {
            final PyObject t = tap;
            if (t == null) return;
            tapExec.execute(() -> { try { t.callAttr("event", cid, kind, info); } catch (Throwable ignored) {} });
        }
    }

    // ---------------------------------------------------------------- dựng gói server -> game
    private void sendRst(byte[] cip, int cport, long seq, long ack) {
        writeTun(build(cip, cport, seq, ack, 0x14, null, 0, 0, false));
    }

    private synchronized void writeTun(byte[] pkt) {
        try {
            if (tunOut != null) tunOut.write(pkt);
        } catch (IOException e) {
            if (running) lastError = "ghi tun: " + e.getMessage();
        }
    }

    private int ipId;

    /** Gói IPv4/TCP từ server (serverIp:serverPort) tới game (cip:cport). */
    private byte[] build(byte[] cip, int cport, long seq, long ack, int flags, byte[] data, int off, int len, boolean syn) {
        int opt = syn ? 4 : 0;
        int th = 20 + opt;
        int tot = 20 + th + len;
        byte[] p = new byte[tot];
        p[0] = 0x45;
        p16(p, 2, tot);
        p16(p, 4, ipId++ & 0xFFFF);
        p[6] = 0x40;                                   // DF
        p[8] = 64;
        p[9] = 6;
        System.arraycopy(serverIp, 0, p, 12, 4);
        System.arraycopy(cip, 0, p, 16, 4);
        p16(p, 10, csum(p, 0, 20, 0));
        int t = 20;
        p16(p, t, serverPort);
        p16(p, t + 2, cport);
        p32(p, t + 4, seq);
        p32(p, t + 8, ack);
        p[t + 12] = (byte) ((th / 4) << 4);
        p[t + 13] = (byte) flags;
        p16(p, t + 14, 65535);
        if (syn) {                                     // MSS, không window scale (cửa sổ = số thật)
            p[t + 20] = 2;
            p[t + 21] = 4;
            p16(p, t + 22, MSS);
        }
        if (len > 0) System.arraycopy(data, off, p, 20 + th, len);
        long pseudo = 0;
        pseudo += ((serverIp[0] & 0xFF) << 8 | (serverIp[1] & 0xFF)) + ((serverIp[2] & 0xFF) << 8 | (serverIp[3] & 0xFF));
        pseudo += ((cip[0] & 0xFF) << 8 | (cip[1] & 0xFF)) + ((cip[2] & 0xFF) << 8 | (cip[3] & 0xFF));
        pseudo += 6 + th + len;
        p16(p, t + 16, csum(p, t, th + len, pseudo));
        return p;
    }

    private static int csum(byte[] b, int off, int len, long init) {
        long s = init;
        int i = off, end = off + len;
        for (; i + 1 < end; i += 2) s += ((b[i] & 0xFF) << 8) | (b[i + 1] & 0xFF);
        if (i < end) s += (b[i] & 0xFF) << 8;
        while ((s >> 16) != 0) s = (s & 0xFFFF) + (s >> 16);
        return (int) (~s & 0xFFFF);
    }

    private static boolean sameIp(byte[] p, int o, byte[] ip) {
        return ip != null && p[o] == ip[0] && p[o + 1] == ip[1] && p[o + 2] == ip[2] && p[o + 3] == ip[3];
    }

    private static int u16(byte[] b, int o) { return ((b[o] & 0xFF) << 8) | (b[o + 1] & 0xFF); }

    private static long u32(byte[] b, int o) {
        return ((long) (b[o] & 0xFF) << 24) | ((b[o + 1] & 0xFF) << 16) | ((b[o + 2] & 0xFF) << 8) | (b[o + 3] & 0xFF);
    }

    private static void p16(byte[] b, int o, int v) { b[o] = (byte) (v >> 8); b[o + 1] = (byte) v; }

    private static void p32(byte[] b, int o, long v) {
        b[o] = (byte) (v >> 24); b[o + 1] = (byte) (v >> 16); b[o + 2] = (byte) (v >> 8); b[o + 3] = (byte) v;
    }
}
