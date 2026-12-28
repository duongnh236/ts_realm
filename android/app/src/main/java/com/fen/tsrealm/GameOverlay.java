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
 * Bấm 🤖 để thu gọn / mở, kéo 🤖 để di chuyển, kéo góc ◢ để phóng to / thu nhỏ, 📱 mở lại app bot, ✕ tắt cửa sổ nổi.
 * Bảng 📋: kéo thanh tiêu đề để di chuyển, kéo góc ◢ để đổi cỡ, ⛶ phóng hết màn hình. Cỡ / chỗ được nhớ lại.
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
    private static WindowManager.LayoutParams bigLp;
    private static String bigKey;                    // "big_l_" (màn ngang) / "big_p_" (màn dọc): nhớ cỡ riêng mỗi chiều

    static void setPanel(View v) {
        panel = v;
    }

    static boolean panelOut() {
        return big != null;
    }

    /** Trả bảng về app (MainActivity.onResume gọi). */
    static boolean panelOpen() {
        return big != null;
    }

    static void returnPanel() {
        if (big == null) return;
        LinearLayout b = big;
        big = null;
        bigLp = null;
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
        // bảng này giữ tiêu điểm nên Android hiện lại phím điều hướng, đè lên nút Đến của game (cloud 28/12): giữ cho ẩn
        b.setSystemUiVisibility(View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        LinearLayout bar = Ui.row(c);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(Ui.dp(c, 10), Ui.dp(c, 6), Ui.dp(c, 6), Ui.dp(c, 6));
        TextView t = Ui.text(c, "✥ 📋 Bot · kéo đây để di chuyển", 13, Ui.DIM);
        t.setPadding(0, Ui.dp(c, 6), 0, Ui.dp(c, 6));
        t.setOnTouchListener(new BigDrag(false));
        bar.addView(t, new LinearLayout.LayoutParams(0, -2, 1f));
        TextView fs = small(c, "⛶");                 // bấm: phóng to hết màn hình / trả về cỡ đã kéo
        fs.setOnClickListener(v -> maxBig());
        bar.addView(fs);
        TextView x = small(c, "✕ Thu bảng");
        x.setOnClickListener(v -> returnPanel());
        bar.addView(x);
        b.addView(bar);
        b.addView(panel, new LinearLayout.LayoutParams(-1, 0, 1f));
        LinearLayout foot = Ui.row(c);               // góc ◢ dưới phải: kéo để to / nhỏ bảng
        foot.setGravity(Gravity.END);
        TextView grip = grip(c);
        grip.setOnTouchListener(new BigDrag(true));
        foot.addView(grip);
        b.addView(foot, new LinearLayout.LayoutParams(-1, -2));
        android.util.DisplayMetrics m = c.getResources().getDisplayMetrics();
        boolean land = m.widthPixels > m.heightPixels;
        bigKey = land ? "big_l_" : "big_p_";
        SharedPreferences sp = c.getSharedPreferences("vpn", Context.MODE_PRIVATE);
        int w = clamp(sp.getInt(bigKey + "w", land ? (int) (m.widthPixels * 0.55f) : (int) (m.widthPixels * 0.96f)),
                Ui.dp(c, 220), m.widthPixels);
        int h = clamp(sp.getInt(bigKey + "h", land ? (int) (m.heightPixels * 0.92f) : (int) (m.heightPixels * 0.70f)),
                Ui.dp(c, 160), m.heightPixels);
        int type = Build.VERSION.SDK_INT >= 26 ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                : WindowManager.LayoutParams.TYPE_PHONE;
        WindowManager.LayoutParams l = new WindowManager.LayoutParams(w, h, type,
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL, PixelFormat.TRANSLUCENT);
        l.gravity = Gravity.TOP | Gravity.START;
        l.x = clamp(sp.getInt(bigKey + "x", land ? m.widthPixels - w - Ui.dp(c, 8) : (m.widthPixels - w) / 2),
                0, Math.max(0, m.widthPixels - w));
        l.y = clamp(sp.getInt(bigKey + "y", Ui.dp(c, 8)), 0, Math.max(0, m.heightPixels - h));
        l.softInputMode = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE;
        try {
            wm.addView(b, l);
            big = b;
            bigLp = l;
        } catch (Exception e) {
            b.removeAllViews();
            home.addView(panel, homeIdx, homeLp);
            info.setText("Không mở được bảng nổi: " + e.getMessage());
        }
    }

    private static int clamp(int v, int lo, int hi) {
        return Math.max(lo, Math.min(hi, v));
    }

    /** Nút góc ◢ để kéo to / nhỏ (to, dễ chạm trên điện thoại màn nhỏ). */
    private static TextView grip(Context c) {
        TextView g = Ui.text(c, "◢", 20, Ui.DIM);
        g.setGravity(Gravity.CENTER);
        g.setTag("grip");
        g.setLayoutParams(new LinearLayout.LayoutParams(Ui.dp(c, 40), Ui.dp(c, 32)));
        return g;
    }

    /** ⛶: phóng bảng hết màn hình; bấm lần nữa trả về cỡ / chỗ đã kéo lần trước. */
    private void maxBig() {
        if (big == null || bigLp == null) return;
        android.util.DisplayMetrics m = ctx.getResources().getDisplayMetrics();
        SharedPreferences sp = ctx.getSharedPreferences("vpn", Context.MODE_PRIVATE);
        if (bigLp.width >= m.widthPixels && bigLp.height >= m.heightPixels) {
            bigLp.width = clamp(sp.getInt(bigKey + "w", (int) (m.widthPixels * 0.7f)), Ui.dp(ctx, 220), m.widthPixels);
            bigLp.height = clamp(sp.getInt(bigKey + "h", (int) (m.heightPixels * 0.7f)), Ui.dp(ctx, 160), m.heightPixels);
            bigLp.x = clamp(sp.getInt(bigKey + "x", 0), 0, Math.max(0, m.widthPixels - bigLp.width));
            bigLp.y = clamp(sp.getInt(bigKey + "y", 0), 0, Math.max(0, m.heightPixels - bigLp.height));
        } else {
            bigLp.x = 0;
            bigLp.y = 0;
            bigLp.width = m.widthPixels;
            bigLp.height = m.heightPixels;
        }
        try { wm.updateViewLayout(big, bigLp); } catch (Exception ignored) {}
    }

    /** Bảng 📋: kéo thanh tiêu đề để di chuyển (resize=false), kéo góc ◢ để đổi cỡ (resize=true). Nhớ lại lần sau. */
    private final class BigDrag implements View.OnTouchListener {
        private final boolean resize;
        float sx, sy;
        int ox, oy, ow, oh;

        BigDrag(boolean resize) {
            this.resize = resize;
        }

        @Override public boolean onTouch(View v, MotionEvent e) {
            if (big == null || bigLp == null) return false;
            android.util.DisplayMetrics m = ctx.getResources().getDisplayMetrics();
            switch (e.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    sx = e.getRawX(); sy = e.getRawY();
                    ox = bigLp.x; oy = bigLp.y; ow = bigLp.width; oh = bigLp.height;
                    return true;
                case MotionEvent.ACTION_MOVE:
                    int dx = (int) (e.getRawX() - sx), dy = (int) (e.getRawY() - sy);
                    if (resize) {
                        bigLp.width = clamp(ow + dx, Ui.dp(ctx, 220), m.widthPixels - ox);
                        bigLp.height = clamp(oh + dy, Ui.dp(ctx, 160), m.heightPixels - oy);
                    } else {
                        bigLp.x = clamp(ox + dx, 0, Math.max(0, m.widthPixels - bigLp.width));
                        bigLp.y = clamp(oy + dy, 0, Math.max(0, m.heightPixels - bigLp.height));
                    }
                    try { wm.updateViewLayout(big, bigLp); } catch (Exception ignored) {}
                    return true;
                case MotionEvent.ACTION_UP:
                case MotionEvent.ACTION_CANCEL:
                    if (bigLp.width >= m.widthPixels && bigLp.height >= m.heightPixels) return true;   // đang ⛶ thì không nhớ
                    ctx.getSharedPreferences("vpn", Context.MODE_PRIVATE).edit()
                            .putInt(bigKey + "x", bigLp.x).putInt(bigKey + "y", bigLp.y)
                            .putInt(bigKey + "w", bigLp.width).putInt(bigKey + "h", bigLp.height).apply();
                    return true;
            }
            return false;
        }
    }

    private final Context ctx;
    private final WindowManager wm;
    private final WindowManager.LayoutParams lp;
    private final LinearLayout root, body;
    private final TextView bubble, title, info, log, autoBtn, bossBtn, legendBtn, towerBtn, worldBtn, giftBtn, keyBtn, dayBtn, posBtn;
    private boolean expanded = true, autoOn, bossRunning, polling;
    private float scale = 1f;                        // độ to của bot nổi (kéo góc ◢), nhớ ở "ov_scale"
    private final java.util.HashMap<TextView, Float> baseSize = new java.util.HashMap<>();
    private final Runnable tick = new Runnable() {
        @Override public void run() {
            fitGame();
            poll();
            UI.postDelayed(this, 1000);
        }
    };

    private boolean away;                            // đang ẩn vì app ở phía trước không phải game đúng Bundle ID
    private int offGame;                             // số giây liền thấy app khác ở phía trước

    /** Bảng nổi chỉ hiện trên đúng game (Bundle ID ở 📡 › 🎮): mở app / game khác thì ẩn, bot vẫn chạy phía sau; về game thì hiện
     *  lại. Ẩn sau 2 giây liền để lúc chuyển cảnh, kéo thanh thông báo thì bảng không nháy. Cũng là chỗ để biết vì sao bảng ẩn. */
    private void fitGame() {
        boolean on = TapService.overlayWanted();
        offGame = on ? 0 : offGame + 1;
        boolean hide = offGame >= 2;
        if (hide == away) return;
        away = hide;
        if (hide) returnPanel();                     // bảng 📋 giữ bàn phím và chặn chạm: cất về app chứ không chỉ ẩn
        root.setVisibility(hide ? View.GONE : View.VISIBLE);
        solid(true);                                 // lúc ẩn thì cho chạm xuyên qua (xem solid)
    }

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

    /** Bot sắp chạm (x, y): bảng nổi đang che chỗ đó thì cho chạm xuyên qua 1,5 giây. true = vừa phải đổi, đợi chút hãy chạm.
     *  Android 12+: cửa sổ phủ đậm hơn 0.8 chặn cú chạm xuyên nên phải làm mờ. */
    static boolean clearFor(float x, float y) {
        GameOverlay o = inst;
        if (o == null) return false;
        boolean hit = over(o.root, x, y), hitBig = big != null && over(big, x, y);
        if (!hit && !hitBig) return false;
        UI.post(() -> {
            if (inst != o) return;
            if (hitBig) returnPanel();
            if (hit) o.solid(false);
            UI.removeCallbacks(o.back);
            UI.postDelayed(o.back, 1500);
        });
        return true;
    }

    private final Runnable back = () -> solid(true);

    /** Bot sắp chụp màn hình để xem màu các vùng ``boxes`` (tâm x, tâm y, rộng, cao): chỉ ẩn bảng nổi khi nó che một vùng
     *  trong đó, không thì để yên (trước 1.4.80 lần nào cũng ẩn nên bảng nháy liên tục). true = vừa ẩn, đợi chút hãy chụp. */
    static boolean hideFor(int[] boxes) {
        GameOverlay o = inst;
        View b = big;
        boolean hit = o != null && covers(o.root, boxes), hitBig = b != null && covers(b, boxes);
        if (!hit && !hitBig) return false;
        UI.removeCallbacks(REVEAL);
        UI.post(() -> {
            UI.removeCallbacks(REVEAL);
            if (hit) o.root.setAlpha(0f);
            if (hitBig) b.setAlpha(0f);
        });
        return true;
    }

    /** Chụp xong: hiện lại sau nửa giây, để lúc bot nhìn liên tiếp nhiều lần thì bảng ẩn một lần chứ không nháy. */
    static void reveal() {
        UI.removeCallbacks(REVEAL);
        UI.postDelayed(REVEAL, 500);
    }

    private static final Runnable REVEAL = () -> {
        GameOverlay o = inst;
        if (o != null) o.root.setAlpha(1f);
        if (big != null) big.setAlpha(1f);
    };

    private static boolean covers(View v, int[] boxes) {
        if (v.getVisibility() != View.VISIBLE) return false;
        int[] a = new int[2];
        v.getLocationOnScreen(a);
        int pad = 4;
        for (int k = 0; k + 3 < boxes.length; k += 4) {
            int w = boxes[k + 2] / 2 + pad, h = boxes[k + 3] / 2 + pad;
            if (boxes[k] + w > a[0] && boxes[k] - w < a[0] + v.getWidth()
                    && boxes[k + 1] + h > a[1] && boxes[k + 1] - h < a[1] + v.getHeight()) return true;
        }
        return false;
    }

    private void solid(boolean on) {
        lp.flags = on && !away ? lp.flags & ~WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                : lp.flags | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;
        lp.alpha = on ? 1f : 0.75f;                 // mờ vừa đủ dưới mức 0.8, nhìn đỡ nháy
        try { wm.updateViewLayout(root, lp); } catch (Exception ignored) {}
    }

    private static boolean over(View v, float x, float y) {
        if (v.getVisibility() != View.VISIBLE) return false;
        int[] a = new int[2];
        v.getLocationOnScreen(a);
        return x >= a[0] && y >= a[1] && x < a[0] + v.getWidth() && y < a[1] + v.getHeight();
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
        autoBtn.setOnClickListener(v -> toggleAuto());
        bossBtn = small(c, "👹 Boss");
        bossBtn.setOnClickListener(v -> boss("boss"));
        legendBtn = small(c, "🏯 Ải");
        legendBtn.setOnClickListener(v -> boss("legend"));
        towerBtn = small(c, "🗼 Tháp");
        towerBtn.setOnClickListener(v -> boss("tower"));
        worldBtn = small(c, "🌍 Boss TG");
        worldBtn.setOnClickListener(v -> boss("world"));
        btns.addView(autoBtn);
        LinearLayout btns2 = Ui.row(c), btns3 = Ui.row(c);      // 1 hàng thì tràn mép phải, mất nút (máy thật 25/12)
        btns2.setPadding(0, p / 2, 0, 0);
        btns3.setPadding(0, p / 2, 0, 0);
        btns2.addView(bossBtn);
        btns2.addView(legendBtn);
        btns2.addView(towerBtn);
        btns3.addView(worldBtn);
        giftBtn = small(c, "🎁");                     // nhận + tặng hết quà bạn bè, lấy đồ trong thư (legend_gifts)
        giftBtn.setOnClickListener(v -> Py.call(x -> {
            info.setText(x.optBoolean("ok") ? "🎁 Đang nhận + tặng quà bạn bè…" : "🎁 " + x.optString("error"));
        }, "gift_now", "VPN"));
        btns3.addView(giftBtn);
        keyBtn = small(c, "⚙ Tự cài phím");           // gán skill theo rule vào phím tắt còn trống (tap_setup)
        keyBtn.setVisibility(View.GONE);
        keyBtn.setOnClickListener(v -> {
            returnPanel();
            Py.call(x -> { info.setText("⚙ " + x.optString("msg")); }, "vpn_setup_keys");
        });
        dayBtn = small(c, "📋 Daily");                // game 2.7: quét PB, vận tiêu bằng Trợ năng (tap_daily)
        dayBtn.setVisibility(View.GONE);
        dayBtn.setOnClickListener(v -> {
            returnPanel();
            SharedPreferences sp = ctx.getSharedPreferences("tab_VPN", Context.MODE_PRIVATE);
            JSONObject o = new JSONObject();
            try {                                      // mục nào chạy theo ô tick ở tab 📋 Daily, mua lượt theo mục 🏰 Phó bản
                JSONArray st = new JSONArray();
                for (String[] d : AccountPanel.DAILY_STEPS) if (sp.getBoolean("daily_" + d[0], true)) st.put(d[0]);
                o.put("steps", st).put("pb_buy", sp.getBoolean("pb_buy", true)).put("max_gold", sp.getString("pb_gold", "0"))
                        .put("max_buys", sp.getString("pb_max_buys", "0")).put("khan_runs", sp.getString("khan_runs", "1")).put("max_losses", sp.getString("boss_max_loss", "3"))
                        .put("pet", sp.getInt("wb_pet", 0)).put("wb_goal", sp.getString("lg_wb_goal", "100000"))
                        .put("wb_rules", new JSONObject(sp.getString("wb_rules", "{}")));
            } catch (Exception ignored) {}
            Py.call(x -> { info.setText("📋 " + x.optString("msg")); }, "vpn_tap_daily", o.toString());
        });
        posBtn = small(c, "📍 Setup nút");             // kéo vòng tròn cho khớp nút đánh của game trên máy này (KeySetup)
        posBtn.setVisibility(View.GONE);
        posBtn.setOnClickListener(v -> {
            returnPanel();
            KeySetup.show(ctx);
        });
        LinearLayout btns4 = Ui.row(c);
        btns4.setPadding(0, p / 2, 0, 0);
        btns4.addView(dayBtn);
        btns4.addView(keyBtn);
        btns4.addView(posBtn);
        for (LinearLayout r : new LinearLayout[]{btns, btns2, btns3, btns4}) body.addView(r, new LinearLayout.LayoutParams(-2, -2));
        log = Ui.text(c, "", 10, Ui.DIM);
        log.setPadding(0, p / 2, 0, 0);
        body.addView(log, new LinearLayout.LayoutParams(Ui.dp(c, 240), -2));
        LinearLayout foot = Ui.row(c);               // góc ◢ dưới phải: kéo xuống / sang phải = to hơn
        foot.setGravity(Gravity.END);
        TextView grip = grip(c);
        grip.setOnTouchListener(new Scale());
        foot.addView(grip);
        body.addView(foot, new LinearLayout.LayoutParams(-1, -2));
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
        collectText(root);
        scale = Math.max(MIN_SCALE, Math.min(MAX_SCALE, sp.getFloat("ov_scale", 1f)));
        applyScale(false);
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
                        foldY = -1;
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

    private static final float MIN_SCALE = 0.8f, MAX_SCALE = 2.6f;

    private void collectText(View v) {
        if ("grip".equals(v.getTag())) return;       // góc ◢ giữ nguyên cỡ
        if (v instanceof TextView) baseSize.put((TextView) v, ((TextView) v).getTextSize());
        else if (v instanceof android.view.ViewGroup) {
            android.view.ViewGroup g = (android.view.ViewGroup) v;
            for (int i = 0; i < g.getChildCount(); i++) collectText(g.getChildAt(i));
        }
    }

    /** Phóng to / thu nhỏ cả bot nổi: chữ, nút 🤖, độ rộng tiêu đề và log. */
    private void applyScale(boolean relayout) {
        for (java.util.Map.Entry<TextView, Float> e : baseSize.entrySet())
            e.getKey().setTextSize(android.util.TypedValue.COMPLEX_UNIT_PX, e.getValue() * scale);
        android.view.ViewGroup.LayoutParams b = bubble.getLayoutParams();
        b.width = b.height = Ui.dp(ctx, 40 * scale);
        bubble.setLayoutParams(b);
        android.view.ViewGroup.LayoutParams t = title.getLayoutParams();
        t.width = Ui.dp(ctx, 150 * scale);
        title.setLayoutParams(t);
        android.view.ViewGroup.LayoutParams l = log.getLayoutParams();
        l.width = Ui.dp(ctx, 240 * scale);
        log.setLayoutParams(l);
        if (relayout) try { wm.updateViewLayout(root, lp); } catch (Exception ignored) {}
    }

    /** Kéo góc ◢ của bot nổi: kéo xuống / sang phải = to hơn, kéo lên / sang trái = nhỏ lại. */
    private final class Scale implements View.OnTouchListener {
        float sx, sy, s0;
        int w0, h0;

        @Override public boolean onTouch(View v, MotionEvent e) {
            switch (e.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    sx = e.getRawX(); sy = e.getRawY(); s0 = scale;
                    w0 = Math.max(1, root.getWidth()); h0 = Math.max(1, root.getHeight());
                    return true;
                case MotionEvent.ACTION_MOVE:
                    float d = (e.getRawX() - sx) + (e.getRawY() - sy);
                    float s = Math.max(MIN_SCALE, Math.min(MAX_SCALE, s0 * (1f + d / (w0 + h0))));
                    if (Math.abs(s - scale) >= 0.03f) {
                        scale = s;
                        applyScale(true);
                    }
                    return true;
                case MotionEvent.ACTION_UP:
                case MotionEvent.ACTION_CANCEL:
                    ctx.getSharedPreferences("vpn", Context.MODE_PRIVATE).edit().putFloat("ov_scale", scale).apply();
                    return true;
            }
            return false;
        }
    }

    /** 🧠 = đúng công tắc ở ⚔ Đội hình & Rule và trang 📡 (AccountPanel.setSmart). */
    private void toggleAuto() {
        boolean on = !autoOn;
        showAuto(on);
        if (panel instanceof VpnPanel) ((VpnPanel) panel).setAuto(on);
        else {                                           // chưa mở trang 📡 lần nào: lưu thẳng, trang mở sau tự đọc
            ctx.getSharedPreferences("tab_VPN", Context.MODE_PRIVATE).edit().putBoolean("lg_smart", on)
                    .putBoolean("pb_smart", on).putBoolean("ltk_smart", on).putBoolean("boss_smart", on).apply();
            Py.call(x -> {}, "vpn_auto", String.valueOf(on), "");
        }
        poll();
    }

    private void showAuto(boolean on) {
        autoOn = on;
        autoBtn.setText(on ? "🧠 AUTO: BẬT" : "🧠 AUTO: tắt");
        autoBtn.setBackground(Ui.round(ctx, on ? Ui.OK : Ui.FIELD, 12));
    }

    private void toggle() {
        expanded = !expanded;
        body.setVisibility(expanded ? View.VISIBLE : View.GONE);
        title.setVisibility(expanded ? View.VISIBLE : View.GONE);
        if (!expanded && foldY >= 0) lp.y = foldY;       // thu lại thì 🤖 về chỗ cũ
        foldY = -1;
        try { wm.updateViewLayout(root, lp); } catch (Exception ignored) {}
        if (expanded) root.post(() -> {                  // 🤖 nằm sát đáy: bảng mở ra bị khuất nút, kéo nó lên cho thấy hết
            int y = Math.max(0, TapService.screen(ctx).y - root.getHeight());
            if (!expanded || lp.y <= y) return;
            foldY = lp.y;
            lp.y = y;
            try { wm.updateViewLayout(root, lp); } catch (Exception ignored) {}
        });
    }

    private int foldY = -1;                              // chỗ của 🤖 trước khi bảng mở ra phải nhích lên, -1 = không nhích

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
            if (x.optBoolean("read_only")) sb.append(x.optBoolean("tap_ready") ? "👆 Đánh trận bằng Trợ năng\n"
                    : "🔒 Bật Trợ năng để bot đánh được\n");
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
        if (conn && !x.optString("count").isEmpty() && x.optJSONObject("battle") == null)
            sb.append("\n📋 ").append(x.optString("count"));             // Daily hôm nay đã đi mấy / mấy
        JSONObject au = x.optJSONObject("auto");
        showAuto(au != null && au.optBoolean("on"));
        boolean locked = x.optBoolean("read_only"), daily = x.optBoolean("daily");
        dayBtn.setVisibility(conn && locked && x.optBoolean("tap_ready") ? View.VISIBLE : View.GONE);
        dayBtn.setText(daily ? "■ Dừng Daily" : "📋 Daily");
        dayBtn.setBackground(Ui.round(ctx, daily ? Ui.BAD : Ui.FIELD, 12));
        keyBtn.setVisibility(conn && x.optBoolean("read_only") && x.optBoolean("tap_ready") ? View.VISIBLE : View.GONE);
        posBtn.setVisibility(keyBtn.getVisibility());
        posBtn.setBackground(Ui.round(ctx, x.optBoolean("layout_saved") ? Ui.FIELD : Ui.ACCENT, 12));      // chưa setup máy này: tô nổi
        KeySetup.offer(ctx, x);
        keyBtn.setText(x.optBoolean("setup") ? "■ Dừng cài phím" : "⚙ Tự cài phím");
        JSONObject bs = x.optJSONObject("boss");
        bossRunning = bs != null && bs.optBoolean("running");
        bossBtn.setText(bossRunning ? "■ Dừng" : "👹 Boss");
        bossBtn.setBackground(Ui.round(ctx, bossRunning ? Ui.BAD : Ui.FIELD, 12));
        bossBtn.setVisibility(View.VISIBLE);
        legendBtn.setVisibility(bossRunning ? View.GONE : View.VISIBLE);
        towerBtn.setVisibility(bossRunning ? View.GONE : View.VISIBLE);
        worldBtn.setVisibility(bossRunning ? View.GONE : View.VISIBLE);
        giftBtn.setVisibility(bossRunning || locked ? View.GONE : View.VISIBLE);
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
