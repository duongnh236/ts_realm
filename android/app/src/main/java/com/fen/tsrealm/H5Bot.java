package com.fen.tsrealm;

import android.content.Context;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;

/**
 * Bot chạy trong game H5: nạp agent Lua (assets/h5/tsr_agent.lua) vào game rồi gọi {@code __tsr.tick} mỗi giây.
 * Agent tự vào phó bản đơn / đội, mua thêm lượt, bật tự đi + tự đánh, qua thoại, nhận thưởng.
 */
final class H5Bot {
    static final int AGENT_V = 4;

    /** Phó bản đơn (kind 2) và đội (kind 1); mỗi tên gồm các bản theo cấp, agent tự chọn bản hợp cấp. */
    static final String[] SOLO_NAMES = {"Tìm Đậu Đậu", "Khiêu Chiến Đậu Đậu", "Săn Kho Báu", "Quá Ngũ Quan Trảm Lục Tướng"};
    static final int[][] SOLO_IDS = {{10, 11, 12, 13}, {2, 3, 4, 5}, {6, 7, 8, 9}, {63}};
    static final String[] TEAM_NAMES = {"Thảo Phạt Thiên Sư (20+)", "Kiếm Các Chiến (40+)", "Ngày Tàn Hoạn Quan (50+)",
            "Đại Chiến Lữ Bố (80+)", "Hỏa Thiêu Bộc Dương (110+)", "Tấn Công Giang Đông (140+)", "Kế Trảm Xa Trụ (170+)"};
    static final int[][] TEAM_IDS = {{1}, {61}, {14}, {15}, {16}, {17}, {38}};

    private static volatile boolean running;
    private static volatile String status = "";
    private static volatile JSONObject cfg;
    private static volatile boolean cfgDirty;
    private static volatile JSONObject done = new JSONObject();
    private static Thread thread;

    static boolean running() { return running; }
    static String status() { return status; }
    static JSONObject done() { return done; }

    static synchronized void start(Context c, JSONObject config) {
        cfg = config;
        cfgDirty = true;
        if (running) return;
        running = true;
        final H5Game g = H5Game.get(c);
        final Context app = c.getApplicationContext();
        g.log("🤖 Bot phó bản: bật");
        thread = new Thread(() -> loop(app, g), "h5bot");
        thread.start();
    }

    static synchronized void stop() {
        if (!running) return;
        running = false;
        H5Game g = H5Game.peek();
        if (g != null) {
            g.lua("return __tsr and __tsr.tick('{\"on\":false}') or ''", null);
            g.log("🤖 Bot phó bản: tắt");
        }
        status = "đã tắt";
    }

    private static String lstr(String s) { return "[==[" + s + "]==]"; }

    private static void loop(Context app, H5Game g) {
        boolean loaded = false, resetDone = false;
        while (running) {
            try {
                if (!g.running()) { status = "game chưa mở"; Thread.sleep(1500); loaded = false; continue; }
                if (!loaded) {
                    String v = g.luaNow("return (__tsr and TSR_AI and TSR_SKILLDB) and __tsr.v or 0", 5000);
                    if (!String.valueOf(AGENT_V).equals(v)) {
                        if (v.startsWith("ERR")) { status = "chờ game nạp xong"; Thread.sleep(1500); continue; }
                        String err = null;
                        for (String f : new String[]{"h5bot/tsr_skilldb.lua", "h5bot/tsr_smartai.lua", "h5/tsr_agent.lua"}) {
                            String r = g.luaNow(asset(app, f), 15000);
                            if (r.startsWith("ERR")) { err = f + ": " + r; break; }
                        }
                        if (err != null) { status = "lỗi nạp agent"; g.log("⚠ " + err); Thread.sleep(3000); continue; }
                        g.log("🤖 Đã nạp bot + AUTO thông minh (bảng skill)");
                    }
                    loaded = true;
                    cfgDirty = true;
                }
                if (!resetDone) { g.luaNow("return __tsr.reset()", 3000); resetDone = true; }
                String arg = "";
                if (cfgDirty) { cfgDirty = false; arg = cfg.toString(); }
                String r = g.luaNow("return __tsr.tick(" + lstr(arg) + ")", 5000);
                if (r.startsWith("ERR")) {
                    status = r.substring(4);
                    if (r.contains("nil value")) loaded = false;      // game nạp lại (đăng nhập lại) → nạp lại agent
                } else if (r.startsWith("{")) {
                    JSONObject o = new JSONObject(r);
                    status = o.optString("status");
                    JSONArray logs = o.optJSONArray("logs");
                    if (logs != null) for (int i = 0; i < logs.length(); i++) g.log("🤖 " + logs.optString(i));
                    JSONObject d = o.optJSONObject("done");
                    if (d != null) done = d;
                    if (o.optBoolean("finished")) {
                        g.log("🤖 Đã chạy xong các phó bản đã chọn");
                        running = false;
                        g.lua("return __tsr.tick('{\"on\":false}')", null);
                        status = "xong hết";
                        break;
                    }
                }
                Thread.sleep(1000);
            } catch (InterruptedException e) {
                break;
            } catch (Exception e) {
                status = "lỗi: " + e.getMessage();
                try { Thread.sleep(2000); } catch (InterruptedException ie) { break; }
            }
        }
    }

    static String asset(Context c, String name) throws Exception {
        try (InputStream in = c.getAssets().open(name)) {
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            byte[] b = new byte[8192];
            int n;
            while ((n = in.read(b)) > 0) o.write(b, 0, n);
            return o.toString("UTF-8");
        }
    }

    /** Nhân vật + pet kèm skill dùng được (JSON từ __tsr.units()); tự nạp agent nếu chưa có. */
    static void units(Context c, H5Game g, H5Game.Res done) {
        new Thread(() -> {
            try {
                String v = g.luaNow("return (__tsr and TSR_AI and TSR_SKILLDB) and __tsr.v or 0", 5000);
                if (!String.valueOf(AGENT_V).equals(v) && !v.startsWith("ERR"))
                    for (String f : new String[]{"h5bot/tsr_skilldb.lua", "h5bot/tsr_smartai.lua", "h5/tsr_agent.lua"})
                        g.luaNow(asset(c, f), 15000);
                done.on(g.luaNow("return __tsr.units()", 8000));
            } catch (Exception e) {
                done.on("ERR:" + e.getMessage());
            }
        }).start();
    }

    /** Lua trạng thái nhân vật (để xem nhanh). */
    static void info(H5Game g, H5Game.Res done) {
        g.lua("return __tsr and __tsr.info() or ''", done);
    }
}
