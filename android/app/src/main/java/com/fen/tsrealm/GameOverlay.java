package com.fen.tsrealm;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Cửa sổ nổi trên game (chế độ 📡 Game thật). Là overlay của hệ thống (TYPE_APPLICATION_OVERLAY, không lấy focus),
 * nên app game vẫn ở trạng thái đang chạy phía dưới — khác với việc chuyển qua lại giữa 2 app (game bị đưa xuống nền,
 * dễ rớt kết nối). Hiện: trận đánh (máu / SP phe mình), bật / tắt AUTO, chạy / dừng Boss · Ải, vài dòng log.
 * Bấm 🤖 để thu gọn / mở, kéo 🤖 để di chuyển, 📱 mở lại app bot, ✕ tắt cửa sổ nổi.
 */
final class GameOverlay {
    private static final Handler UI = new Handler(Looper.getMainLooper());
    private static GameOverlay inst;

    // ---- 📋 Bảng đầy đủ nổi trên game: mượn nguyên màn VPN (VpnPanel) của app, đặt vào 1 cửa sổ overlay, để khỏi
    // mở app bot (mở app = game bị đưa xuống nền, Unity dừng -> game đứng). Cửa sổ này nhận phím (gõ số được), game
    // vẫn chạy phía dưới; chạm ra ngoài bảng là chạm vào game.
    private static View panel;                       // MainActivity đăng ký (VpnPanel)
    private static android.view.ViewGroup home;
    private static android.view.ViewGroup.LayoutParams homeLp;
    private static int homeIdx;
    private static LinearLayout big;

    static void setPanel(View v) {
        panel = v;
    }

    static boolean panelOut() {
        return big != null;
    }

    /** Trả bảng về app (MainActivity.onResume gọi). */
    static void returnPanel() {
        if (big == null) return;
        LinearLayout b = big;
        big = null;
        try { ((WindowManager) b.getContext().getSystemService(Context.WINDOW_SERVICE)).removeView(b); } catch (Exception ignored) {}
        b.removeAllViews();
        if (panel != null && panel.getParent() instanceof android.view.ViewGroup)
            ((android.view.ViewGroup) panel.getParent()).removeView(panel);
        if (panel != null && home != null) {
            try { home.addView(panel, Math.min(homeIdx, home.getChildCount()), homeLp); } catch (Exception ignored) {}
        }
    }

    private void showPanel() {
        if (big != null) { returnPanel(); return; }
        if (panel == null || !(panel.getParent() instanceof android.view.ViewGroup)) {
            info.setText("Mở app bot 1 lần (chế độ 📡) rồi mới mở được bảng đầy đủ");
            return;
        }
        home = (android.view.ViewGroup) panel.getParent();
        homeIdx = home.indexOfChild(panel);
        homeLp = panel.getLayoutParams();
        home.removeView(panel);
        Context c = ctx;
        LinearLayout b = new LinearLayout(c);
        b.setOrientation(LinearLayout.VERTICAL);
        b.setBackground(Ui.round(c, 0xF2151719, 14));
        LinearLayout bar = Ui.row(c);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(Ui.dp(c, 10), Ui.dp(c, 6), Ui.dp(c, 6), Ui.dp(c, 6));
        TextView t = Ui.text(c, "📋 Bot · Game thật (game vẫn chạy phía dưới)", 13, Ui.DIM);
        bar.addView(t, new LinearLayout.LayoutParams(0, -2, 1f));
        TextView x = small(c, "✕ Thu bảng");
        x.setOnClickListener(v -> returnPanel());
        bar.addView(x);
        b.addView(bar);
        b.addView(panel, new LinearLayout.LayoutParams(-1, 0, 1f));
        android.util.DisplayMetrics m = c.getResources().getDisplayMetrics();
        boolean land = m.widthPixels > m.heightPixels;
        int type = Build.VERSION.SDK_INT >= 26 ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                : WindowManager.LayoutParams.TYPE_PHONE;
        WindowManager.LayoutParams l = new WindowManager.LayoutParams(
                land ? (int) (m.widthPixels * 0.55f) : (int) (m.widthPixels * 0.96f),
                land ? (int) (m.heightPixels * 0.92f) : (int) (m.heightPixels * 0.70f), type,
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL, PixelFormat.TRANSLUCENT);
        l.gravity = Gravity.TOP | (land ? Gravity.END : Gravity.CENTER_HORIZONTAL);
        l.y = Ui.dp(c, 8);
        l.softInputMode = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE;
        try {
            wm.addView(b, l);
            big = b;
        } catch (Exception e) {
            b.removeAllViews();
            home.addView(panel, homeIdx, homeLp);
            info.setText("Không mở được bảng nổi: " + e.getMessage());
        }
    }

    private final Context ctx;
    private final WindowManager wm;
    private final WindowManager.LayoutParams lp;
    private final LinearLayout root, body;
    private final TextView bubble, title, info, log, autoBtn, bossBtn, legendBtn, towerBtn, worldBtn, giftBtn;
    private boolean expanded = true, autoOn, bossRunning, polling;
    private final Runnable tick = new Runnable() {
        @Override public void run() {
            poll();
            UI.postDelayed(this, 1000);
        }
    };

    static boolean allowed(Context c) {
        return Build.VERSION.SDK_INT < 23 || Settings.canDrawOverlays(c);
    }

    /** Mở trang cài đặt "Hiển thị trên ứng dụng khác" của app (người dùng tự bật). */
    static void askPermission(Activity a) {
        try {
            a.startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                    Uri.parse("package:" + a.getPackageName())));
        } catch (Exception e) {
            a.startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION));
        }
    }

    static boolean shown() {
        return inst != null;
    }

    static boolean show(Context c) {
        if (inst != null) return true;
        if (!allowed(c)) return false;
        try {
            inst = new GameOverlay(c.getApplicationContext());
            return true;
        } catch (Exception e) {
            inst = null;
            return false;
        }
    }

    static void hide() {
        returnPanel();
        GameOverlay o = inst;
        inst = null;
        if (o == null) return;
        UI.removeCallbacks(o.tick);
        try { o.wm.removeView(o.root); } catch (Exception ignored) {}
    }

    private GameOverlay(Context c) {
        ctx = c;
        wm = (WindowManager) c.getSystemService(Context.WINDOW_SERVICE);
        int p = Ui.dp(c, 8);
        root = new LinearLayout(c);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(p, p, p, p);
        root.setBackground(Ui.round(c, 0xE6161A22, 14));

        LinearLayout head = Ui.row(c);
        head.setGravity(Gravity.CENTER_VERTICAL);
        bubble = Ui.text(c, "🤖", 22, Ui.TEXT);
        bubble.setGravity(Gravity.CENTER);
        bubble.setBackground(Ui.round(c, Ui.FIELD, 20));
        head.addView(bubble, new LinearLayout.LayoutParams(Ui.dp(c, 40), Ui.dp(c, 40)));
        title = Ui.text(c, "Bot · Game thật", 13, Ui.TEXT);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setPadding(p, 0, p, 0);
        head.addView(title, new LinearLayout.LayoutParams(Ui.dp(c, 150), -2));
        TextView full = small(c, "📋");
        full.setOnClickListener(v -> showPanel());
        head.addView(full);
        TextView app = small(c, "📱");
        app.setOnClickListener(v -> openApp());
        head.addView(app);
        TextView close = small(c, "✕");
        close.setOnClickListener(v -> hide());
        head.addView(close);
        root.addView(head);

        body = new LinearLayout(c);
        body.setOrientation(LinearLayout.VERTICAL);
        info = Ui.text(c, "Đang đọc…", 11, Ui.TEXT);
        info.setTypeface(Typeface.MONOSPACE);
        info.setPadding(0, p / 2, 0, p / 2);
        body.addView(info);
        LinearLayout btns = Ui.row(c);
        autoBtn = small(c, "🧠 AUTO");
        autoBtn.setOnClickListener(v -> Py.call(x -> poll(), "vpn_auto", String.valueOf(!autoOn), ""));
        bossBtn = small(c, "👹 Boss");
        bossBtn.setOnClickListener(v -> boss("boss"));
        legendBtn = small(c, "🏯 Ải");
        legendBtn.setOnClickListener(v -> boss("legend"));
        towerBtn = small(c, "🗼 Tháp");
        towerBtn.setOnClickListener(v -> boss("tower"));
        worldBtn = small(c, "🌍 Boss TG");
        worldBtn.setOnClickListener(v -> boss("world"));
        btns.addView(autoBtn);
        btns.addView(bossBtn);
        btns.addView(legendBtn);
        btns.addView(towerBtn);
        btns.addView(worldBtn);
        giftBtn = small(c, "🎁");                     // nhận + tặng hết quà bạn bè, lấy đồ trong thư (legend_gifts)
        giftBtn.setOnClickListener(v -> Py.call(x -> {
            info.setText(x.optBoolean("ok") ? "🎁 Đang nhận + tặng quà bạn bè…" : "🎁 " + x.optString("error"));
        }, "gift_now", "VPN"));
        btns.addView(giftBtn);
        body.addView(btns);
        log = Ui.text(c, "", 10, Ui.DIM);
        log.setPadding(0, p / 2, 0, 0);
        body.addView(log, new LinearLayout.LayoutParams(Ui.dp(c, 240), -2));
        root.addView(body);

        int type = Build.VERSION.SDK_INT >= 26 ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                : WindowManager.LayoutParams.TYPE_PHONE;
        lp = new WindowManager.LayoutParams(-2, -2, type,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
                PixelFormat.TRANSLUCENT);
        lp.gravity = Gravity.TOP | Gravity.START;
        SharedPreferences sp = c.getSharedPreferences("vpn", Context.MODE_PRIVATE);
        lp.x = sp.getInt("ov_x", Ui.dp(c, 8));
        lp.y = sp.getInt("ov_y", Ui.dp(c, 120));
        bubble.setOnTouchListener(new Drag());
        title.setOnTouchListener(new Drag());
        wm.addView(root, lp);
        UI.post(tick);
    }

    private TextView small(Context c, String s) {
        TextView t = Ui.text(c, s, 13, Ui.TEXT);
        t.setGravity(Gravity.CENTER);
        t.setPadding(Ui.dp(c, 9), Ui.dp(c, 5), Ui.dp(c, 9), Ui.dp(c, 5));
        t.setBackground(Ui.round(c, Ui.FIELD, 12));
        LinearLayout.LayoutParams l = new LinearLayout.LayoutParams(-2, -2);
        l.leftMargin = Ui.dp(c, 4);
        t.setLayoutParams(l);
        return t;
    }

    /** Kéo 🤖 / tiêu đề để di chuyển; chạm không kéo = bấm (🤖 thu gọn / mở). */
    private final class Drag implements View.OnTouchListener {
        float sx, sy;
        int ox, oy;
        boolean moved;

        @Override public boolean onTouch(View v, MotionEvent e) {
            switch (e.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    sx = e.getRawX(); sy = e.getRawY(); ox = lp.x; oy = lp.y; moved = false;
                    return true;
                case MotionEvent.ACTION_MOVE:
                    int dx = (int) (e.getRawX() - sx), dy = (int) (e.getRawY() - sy);
                    if (Math.abs(dx) + Math.abs(dy) > Ui.dp(ctx, 6)) moved = true;
                    if (moved) {
                        lp.x = ox + dx;
                        lp.y = oy + dy;
                        try { wm.updateViewLayout(root, lp); } catch (Exception ignored) {}
                    }
                    return true;
                case MotionEvent.ACTION_UP:
                    if (moved) ctx.getSharedPreferences("vpn", Context.MODE_PRIVATE).edit()
                            .putInt("ov_x", lp.x).putInt("ov_y", lp.y).apply();
                    else toggle();
                    return true;
            }
            return false;
        }
    }

    private void toggle() {
        expanded = !expanded;
        body.setVisibility(expanded ? View.VISIBLE : View.GONE);
        title.setVisibility(expanded ? View.VISIBLE : View.GONE);
        try { wm.updateViewLayout(root, lp); } catch (Exception ignored) {}
    }

    private void openApp() {
        Intent i = new Intent(ctx, MainActivity.class);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
        ctx.startActivity(i);
    }

    /** Chạy / dừng Boss hoặc Ải trên kết nối game (tab "VPN"), tuỳ chọn lấy theo mục 👹 Boss · Ải của trang 🎰. */
    private void boss(String mode) {
        if (bossRunning) { Py.call(x -> poll(), "boss_stop", "VPN"); return; }
        SharedPreferences sp = ctx.getSharedPreferences("tab_VPN", Context.MODE_PRIVATE);
        JSONObject o = new JSONObject();
        try {
            o.put("mode", mode).put("smart", sp.getBoolean("boss_smart", true))
                    .put("max_losses", sp.getString("boss_max_loss", "3"))
                    .put("element", sp.getInt("tower_el", 0)).put("to_floor", sp.getString("tower_to", "100"))
                    .put("pet", sp.getInt("wb_pet", 0)).put("wb_goal", sp.getString("lg_wb_goal", "100000"));
            try { o.put("wb_rules", new JSONObject(sp.getString("wb_rules", "{}"))); } catch (Exception ignored) {}
        } catch (Exception ignored) {}
        Py.call(x -> {
            if (!x.optBoolean("ok")) info.setText("❌ " + x.optString("error"));
            poll();
        }, "boss_start", "VPN", "", "", o.toString());
    }

    private void poll() {
        if (polling || inst != this) return;
        polling = true;
        Py.call(this::render, "vpn_overlay");
    }

    private void render(JSONObject x) {
        polling = false;
        if (inst != this) return;
        boolean conn = x.optBoolean("connected");
        bubble.setBackground(Ui.round(ctx, !x.optBoolean("running") ? Ui.FIELD : conn ? 0xFF2E7D32 : 0xFF8D6E2B, 20));
        StringBuilder sb = new StringBuilder();
        if (!x.optBoolean("running")) sb.append("VPN đang tắt — mở app bot bật VPN");
        else if (!conn) sb.append("Chưa thấy game nối server (bật VPN trước khi đăng nhập game)");
        else {
            title.setText("🤖 " + x.optString("char", "Game thật"));
            JSONObject b = x.optJSONObject("battle");
            if (b == null) sb.append("Ngoài trận");
            else {
                sb.append("⚔ Lượt ").append(b.optInt("turns")).append(" · địch còn ").append(b.optInt("foes"));
                JSONArray m = b.optJSONArray("mine");
                if (m != null) for (int i = 0; i < m.length(); i++) {
                    JSONArray u = m.optJSONArray(i);
                    if (u == null) continue;
                    String n = u.optString(0);
                    if (n.length() > 9) n = n.substring(0, 9);
                    int hp = u.optInt(1), mh = Math.max(1, u.optInt(2));
                    sb.append('\n').append(String.format("%-9s %3d%% %5d SP", n, hp * 100 / mh, u.optInt(3)));
                }
            }
        }
        JSONObject au = x.optJSONObject("auto");
        autoOn = au != null && au.optBoolean("on");
        autoBtn.setText(autoOn ? "🧠 AUTO: BẬT" : "🧠 AUTO: tắt");
        autoBtn.setBackground(Ui.round(ctx, autoOn ? Ui.OK : Ui.FIELD, 12));
        JSONObject bs = x.optJSONObject("boss");
        bossRunning = bs != null && bs.optBoolean("running");
        bossBtn.setText(bossRunning ? "■ Dừng" : "👹 Boss");
        bossBtn.setBackground(Ui.round(ctx, bossRunning ? Ui.BAD : Ui.FIELD, 12));
        legendBtn.setVisibility(bossRunning ? View.GONE : View.VISIBLE);
        towerBtn.setVisibility(bossRunning ? View.GONE : View.VISIBLE);
        worldBtn.setVisibility(bossRunning ? View.GONE : View.VISIBLE);
        giftBtn.setVisibility(bossRunning ? View.GONE : View.VISIBLE);
        if (bs != null && (bossRunning || bs.optInt("fights") > 0)) {
            sb.append("\n").append(bs.optString("title")).append(": ").append(bs.optString("state"))
                    .append("\n").append(bs.optInt("fights")).append(" trận · thắng ").append(bs.optInt("wins"))
                    .append(" · thua ").append(bs.optInt("losses"));
            int ml = bs.optInt("max_losses");
            if (ml > 0) sb.append("/").append(ml);
        }
        info.setText(sb.toString());
        JSONArray ls = x.optJSONArray("lines");
        StringBuilder lb = new StringBuilder();
        if (ls != null) for (int i = ls.length() - 1; i >= 0; i--) {
            String s = ls.optString(i);
            if (s.length() > 9 && s.charAt(2) == ':') s = s.substring(9);   // bỏ giờ
            lb.append(s).append('\n');
        }
        log.setText(lb.toString().trim());
    }
}
