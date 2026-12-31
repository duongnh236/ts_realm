package com.fen.tsrealm;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.DisplayMetrics;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Màn hình chính: thanh tab ở trên (mỗi tab một tài khoản), nội dung tab ở dưới. */
public class MainActivity extends Activity implements AccountPanel.Listener {
    private final Map<String, AccountPanel> panels = new LinkedHashMap<>();
    private final Map<String, TextView> chips = new LinkedHashMap<>();
    private final List<String> servers = new ArrayList<>();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private SharedPreferences prefs;
    private LinearLayout tabStrip;
    private FrameLayout content;
    private TextView loading;
    private String current;
    private boolean ready;
    private Updater updater;
    /** Chế độ đã chọn ở màn mở app: null = chưa chọn, false = TS Realm, true = TS Legend (Lật ô). */
    private Boolean legend;
    private LinearLayout tabBar;
    private TextView titleText;
    private View chooser;
    /** Chế độ 📡 Game thật (VPN): màn riêng, không có tab bot (VpnPanel + GameVpn). */
    private VpnPanel vpnPanel;
    /** Khung giữ vpnPanel: đổi chế độ thì ẩn khung chứ không gỡ, để cửa sổ nổi vẫn mượn được bảng 📋. */
    private FrameLayout vpnHost;
    private boolean vpnMode;

    private final Runnable ticker = new Runnable() {
        @Override public void run() {
            for (AccountPanel p : panels.values()) p.poll();
            if (vpnPanel != null && (vpnMode || GameVpn.running || GameOverlay.panelOut())) vpnPanel.poll();
            ui.postDelayed(this, 1000);
        }
    };

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = getSharedPreferences("main", MODE_PRIVATE);
        updater = new Updater(this);
        buildShell();
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
        }
        Py.call(r -> {
            JSONArray sv = r.optJSONArray("servers");
            if (sv != null) for (int i = 0; i < sv.length(); i++) servers.add(sv.optString(i));
            if (!r.optBoolean("ok")) {
                loading.setText("Không khởi động được bot:\n" + r.optString("error"));
                return;
            }
            ready = true;
            maybeStart();
        }, "init", getFilesDir().getAbsolutePath());
        showChooser();
    }

    /** Mỗi chế độ giữ danh sách tab riêng (tab TS Legend có id L1, L2… để không đụng tab TS Realm). */
    private String key(String k) {
        return Boolean.TRUE.equals(legend) ? k + "_legend" : k;
    }

    // ---------- màn chọn chế độ ----------
    private void showChooser() {
        tabBar.setVisibility(View.GONE);
        if (chooser != null) content.removeView(chooser);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        int p = Ui.dp(this, 20);
        box.setPadding(p, p, p, p);
        box.setBackgroundColor(Ui.BG);
        TextView h = Ui.text(this, "Chọn chế độ", 20, Ui.TEXT);
        h.setTypeface(Typeface.DEFAULT_BOLD);
        h.setGravity(Gravity.CENTER);
        box.addView(h, new LinearLayout.LayoutParams(-1, -2));
        box.addView(Ui.text(this, "Các chế độ chạy song song: đổi qua lại không phải đăng xuất hay tắt VPN.", 13, Ui.DIM));
        String last = prefs.getString("mode", "realm");
        int n = busyRealm();
        box.addView(modeCard("1.  ⚔  TS Realm", "Bot TS Realm như cũ: Boss TG, 2K, 40 NPC, hợp đồ…"
                        + (n > 0 ? "\n● " + n + " tài khoản đang vào game" : ""), "realm".equals(last),
                v -> chooseMode(false)));
        box.addView(modeCard("2.  🎰  TS Legend", "Lật ô Lò Hoàng Kim · Ghép hồn (server TS Legend)", "legend".equals(last),
                v -> chooseMode(true)));
        box.addView(modeCard("3.  📡  TS Legend · Game thật (VPN)",
                "Chơi bằng app game chính thức, app này đứng giữa đọc gói: nhân vật, trận, võ tướng, ghi .pcap (chỉ đọc)"
                        + (GameVpn.running ? "\n● VPN đang bật" : ""),
                "vpn".equals(last), v -> chooseVpn()));
        // màn hình nhỏ / cửa sổ thấp: 3 thẻ dài hơn khung thì cuộn được; còn vừa thì vẫn nằm giữa (fillViewport)
        ScrollView sv = new ScrollView(this);
        sv.setFillViewport(true);
        sv.setBackgroundColor(Ui.BG);
        sv.addView(box, new FrameLayout.LayoutParams(-1, -2));
        chooser = sv;
        content.addView(sv, new FrameLayout.LayoutParams(-1, -1));
    }

    private View modeCard(String title, String sub, boolean last, View.OnClickListener click) {
        LinearLayout c = new LinearLayout(this);
        c.setOrientation(LinearLayout.VERTICAL);
        int p = Ui.dp(this, 16);
        c.setPadding(p, p, p, p);
        android.graphics.drawable.GradientDrawable bg = Ui.round(this, Ui.CARD, 14);
        if (last) bg.setStroke(Ui.dp(this, 2), Ui.ACCENT);
        c.setBackground(bg);
        TextView t = Ui.text(this, title, 18, Ui.TEXT);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        c.addView(t);
        c.addView(Ui.text(this, sub + (last ? "\nLần trước chọn chế độ này" : ""), 13, Ui.DIM));
        c.setOnClickListener(click);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = Ui.dp(this, 14);
        c.setLayoutParams(lp);
        return c;
    }

    private void chooseVpn() {
        vpnMode = true;
        legend = true;
        prefs.edit().putString("mode", "vpn").apply();
        if (chooser != null) { content.removeView(chooser); chooser = null; }
        titleText.setText("TS Legend · Game thật " + Updater.currentVersion(this) + "  •  Kéo để di chuyển");
        tabBar.setVisibility(View.GONE);
        maybeStart();
    }

    private void chooseMode(boolean isLegend) {
        vpnMode = false;
        legend = isLegend;
        prefs.edit().putString("mode", isLegend ? "legend" : "realm").apply();
        if (chooser != null) { content.removeView(chooser); chooser = null; }
        titleText.setText((isLegend ? "TS Legend " : "TS Realm ") + Updater.currentVersion(this) + "  •  Kéo để di chuyển");
        tabBar.setVisibility(View.VISIBLE);
        maybeStart();
    }

    /** Bắt đầu khi bot Python đã khởi động xong và người dùng đã chọn chế độ. */
    private void maybeStart() {
        if (!ready || legend == null) return;
        content.removeView(loading);
        if (vpnMode) {
            if (vpnPanel == null) {
                AccountPanel tools = new AccountPanel(this, "VPN", servers, this, true);   // tab "VPN" = kết nối của game
                tools.asVpn();
                vpnPanel = new VpnPanel(this, tools);
                vpnHost = new FrameLayout(this);
                vpnHost.addView(vpnPanel, new FrameLayout.LayoutParams(-1, -1));
                content.addView(vpnHost, new FrameLayout.LayoutParams(-1, -1));
                GameOverlay.setPanel(vpnPanel);
            }
            GameOverlay.returnPanel();
            vpnHost.setVisibility(View.VISIBLE);
            ui.removeCallbacks(ticker);
            ui.post(ticker);
            return;
        }
        restoreTabs();
        ui.removeCallbacks(ticker);
        ui.post(ticker);
    }

    /** Nút ⇄: về màn chọn chế độ. Tab của các chế độ chỉ bị ẩn, tài khoản đang chạy và VPN vẫn chạy tiếp. */
    private void switchMode() {
        if (legend == null) return;
        GameOverlay.returnPanel();
        if (vpnHost != null) vpnHost.setVisibility(View.GONE);
        vpnMode = false;
        for (AccountPanel p : panels.values()) p.setVisibility(View.GONE);
        current = null;
        legend = null;
        titleText.setText("TS Realm " + Updater.currentVersion(this) + "  •  Kéo để di chuyển");
        showChooser();
    }

    private void buildShell() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Ui.BG);
        root.setBackground(Ui.round(this, Ui.BG, 14));
        root.setClipToOutline(true);

        // thanh tiêu đề cửa sổ: kéo để di chuyển, − thu xuống nền, □ phóng to / thu lại
        LinearLayout titleBar = Ui.row(this);
        titleBar.setBackgroundColor(0xFF0F1115);
        TextView drag = Ui.text(this, "TS Realm " + Updater.currentVersion(this) + "  •  Kéo để di chuyển", 13, Ui.DIM);
        titleText = drag;
        drag.setPadding(Ui.dp(this, 12), Ui.dp(this, 10), 0, Ui.dp(this, 10));
        drag.setOnTouchListener(new View.OnTouchListener() {
            float x, y;
            int px, py;
            @Override public boolean onTouch(View v, MotionEvent e) {
                WindowManager.LayoutParams lp = getWindow().getAttributes();
                switch (e.getAction()) {
                    case MotionEvent.ACTION_DOWN:
                        x = e.getRawX(); y = e.getRawY(); px = lp.x; py = lp.y;
                        return true;
                    case MotionEvent.ACTION_MOVE:
                        lp.x = px + (int) (e.getRawX() - x);
                        lp.y = py + (int) (e.getRawY() - y);
                        getWindow().setAttributes(lp);
                        return true;
                    case MotionEvent.ACTION_UP:
                        prefs.edit().putInt("win_x", lp.x).putInt("win_y", lp.y).apply();
                        return true;
                }
                return false;
            }
        });
        titleBar.addView(drag, new LinearLayout.LayoutParams(0, -2, 1f));
        titleBar.addView(winButton("⇄", v -> switchMode()));   // đổi TS Realm / TS Legend
        titleBar.addView(winButton("⟳", v -> updater.check(anyBusy())));   // cập nhật từ GitHub Release
        titleBar.addView(winButton("−", v -> moveTaskToBack(true)));
        titleBar.addView(winButton("□", v -> {
            prefs.edit().putBoolean("win_full", !prefs.getBoolean("win_full", false)).apply();
            applyAppWindow();
        }));
        root.addView(titleBar);

        LinearLayout bar = Ui.row(this);
        bar.setBackgroundColor(Ui.CARD);
        int p = Ui.dp(this, 6);
        bar.setPadding(p, p, p, p);
        HorizontalScrollView hs = new HorizontalScrollView(this);
        hs.setHorizontalScrollBarEnabled(false);
        tabStrip = new LinearLayout(this);
        tabStrip.setOrientation(LinearLayout.HORIZONTAL);
        hs.addView(tabStrip);
        bar.addView(hs, new LinearLayout.LayoutParams(0, -2, 1f));

        TextView add = Ui.text(this, "+", 22, 0xFFFFFFFF);
        add.setGravity(Gravity.CENTER);
        add.setBackground(Ui.round(this, Ui.ACCENT, 18));
        add.setOnClickListener(v -> { if (ready) selectTab(newTab()); });
        LinearLayout.LayoutParams alp = new LinearLayout.LayoutParams(Ui.dp(this, 36), Ui.dp(this, 36));
        alp.leftMargin = Ui.dp(this, 6);
        bar.addView(add, alp);

        TextView del = Ui.text(this, "✕", 18, 0xFFFFFFFF);
        del.setGravity(Gravity.CENTER);
        del.setBackground(Ui.round(this, Ui.LINE, 18));
        del.setOnClickListener(v -> { if (ready && current != null) askClose(current); });
        LinearLayout.LayoutParams dlp = new LinearLayout.LayoutParams(Ui.dp(this, 36), Ui.dp(this, 36));
        dlp.leftMargin = Ui.dp(this, 6);
        bar.addView(del, dlp);
        tabBar = bar;
        root.addView(bar);

        content = new FrameLayout(this);
        loading = Ui.text(this, "Đang khởi động bot…", 15, Ui.DIM);
        loading.setGravity(Gravity.CENTER);
        content.addView(loading, new FrameLayout.LayoutParams(-1, -1));
        root.addView(content, new LinearLayout.LayoutParams(-1, 0, 1f));
        setContentView(root);
    }

    private static boolean busy(AccountPanel p) {
        return "running".equals(p.state) || "online".equals(p.state) || "logging_in".equals(p.state);
    }

    private boolean anyBusy() {
        for (AccountPanel p : panels.values()) if (busy(p)) return true;
        return false;
    }

    /** Số tab TS Realm đang vào game. */
    private int busyRealm() {
        int n = 0;
        for (AccountPanel p : panels.values()) if (!p.legend && busy(p)) n++;
        return n;
    }

    /** Tab đầu tiên của chế độ đang mở (``panels`` giữ chung tab TS Realm và TS Legend), null = chưa có. */
    private String firstTab() {
        for (Map.Entry<String, AccountPanel> e : panels.entrySet()) if (inMode(e.getValue())) return e.getKey();
        return null;
    }

    private boolean inMode(AccountPanel p) {
        return p.legend == Boolean.TRUE.equals(legend);
    }

    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        if (i != null && Updater.ACTION_STATUS.equals(i.getAction())) updater.onStatus(i);
    }

    private TextView winButton(String label, View.OnClickListener click) {
        TextView b = Ui.text(this, label, 18, Ui.TEXT);
        b.setGravity(Gravity.CENTER);
        b.setOnClickListener(click);
        b.setLayoutParams(new LinearLayout.LayoutParams(Ui.dp(this, 48), Ui.dp(this, 42)));
        return b;
    }

    /** Cửa sổ nổi 94% x 78% màn hình như ts_bot; □ để phóng to hết màn hình. */
    private void applyAppWindow() {
        DisplayMetrics m = getResources().getDisplayMetrics();
        boolean full = prefs.getBoolean("win_full", false);
        Window w = getWindow();
        w.setGravity(Gravity.CENTER);
        w.setLayout(full ? m.widthPixels : (int) (m.widthPixels * .94f),
                full ? m.heightPixels : (int) (m.heightPixels * .78f));
        WindowManager.LayoutParams lp = w.getAttributes();
        lp.x = full ? 0 : prefs.getInt("win_x", 0);
        lp.y = full ? 0 : prefs.getInt("win_y", 0);
        w.setAttributes(lp);
        w.clearFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
        w.addFlags(WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL);   // chạm ngoài cửa sổ thì tới app phía sau
        w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        setFinishOnTouchOutside(false);
    }

    @Override
    protected void onResume() {
        super.onResume();
        applyAppWindow();
        GameOverlay.returnPanel();                     // mở lại app: bảng VPN đang nổi trên game thì về lại app
    }

    // ---------- tab ----------
    private void restoreTabs() {
        if (firstTab() == null)                          // lần đầu mở chế độ này; lần sau tab vẫn còn, chỉ hiện lại
            for (String id : prefs.getString(key("tabs"), "").split(",")) if (!id.isEmpty()) addTab(id);
        if (firstTab() == null) newTab();
        for (Map.Entry<String, TextView> e : chips.entrySet())
            e.getValue().setVisibility(inMode(panels.get(e.getKey())) ? View.VISIBLE : View.GONE);
        String last = prefs.getString(key("current"), null);
        selectTab(last != null && panels.containsKey(last) ? last : firstTab());
    }

    private String newTab() {
        int n = prefs.getInt(key("next_id"), 1);
        String id = (Boolean.TRUE.equals(legend) ? "L" : "") + n;
        prefs.edit().putInt(key("next_id"), n + 1).apply();
        addTab(id);
        saveTabs();
        return id;
    }

    private void addTab(String id) {
        AccountPanel panel = new AccountPanel(this, id, servers, this, Boolean.TRUE.equals(legend));
        panel.setVisibility(View.GONE);
        content.addView(panel, new FrameLayout.LayoutParams(-1, -1));
        panels.put(id, panel);

        TextView chip = Ui.text(this, "", 14, Ui.TEXT);
        chip.setGravity(Gravity.CENTER);
        chip.setSingleLine(true);
        int h = Ui.dp(this, 12), v = Ui.dp(this, 7);
        chip.setPadding(h, v, h, v);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
        lp.rightMargin = Ui.dp(this, 6);
        chip.setOnClickListener(x -> selectTab(id));
        chip.setOnLongClickListener(x -> { askClose(id); return true; });
        tabStrip.addView(chip, lp);
        chips.put(id, chip);
        paintChip(id);
    }

    private void selectTab(String id) {
        current = id;
        for (Map.Entry<String, AccountPanel> e : panels.entrySet())
            e.getValue().setVisibility(e.getKey().equals(id) ? View.VISIBLE : View.GONE);
        AccountPanel cur = panels.get(id);
        if (cur != null) cur.hostTop(tabBar);            // thanh tài khoản cuộn theo trang của tab đang mở
        for (String k : chips.keySet()) paintChip(k);
        prefs.edit().putString(key("current"), id).apply();
    }

    private void paintChip(String id) {
        AccountPanel p = panels.get(id);
        TextView chip = chips.get(id);
        if (p == null || chip == null) return;
        String t = p.title();
        if (t == null) t = "Tab " + id;
        chip.setText("● " + t);
        boolean sel = id.equals(current);
        chip.setBackground(Ui.round(this, sel ? Ui.LINE : Ui.BG, 16));
        chip.setTextColor(sel ? Ui.TEXT : Ui.DIM);
        android.text.SpannableString s = new android.text.SpannableString(chip.getText());
        s.setSpan(new android.text.style.ForegroundColorSpan(Ui.stateColor(p.state)), 0, 1, 0);
        chip.setText(s);
    }

    private void askClose(String id) {
        AccountPanel p = panels.get(id);
        if (p == null) return;
        String name = p.title() == null ? "Tab " + id : p.title();
        new AlertDialog.Builder(this)
                .setTitle("Đóng " + name + "?")
                .setMessage(p.legend ? "Tài khoản TS Legend trong tab sẽ đăng xuất, dừng lật ô và ghép hồn."
                        : "Tài khoản trong tab sẽ đăng xuất và dừng mọi hoạt động.")
                .setPositiveButton("Đóng tab", (d, w) -> closeTab(id))
                .setNegativeButton("Thôi", null)
                .show();
    }

    private void closeTab(String id) {
        AccountPanel p = panels.remove(id);
        TextView chip = chips.remove(id);
        if (p != null) { content.removeView(p); p.forget(); }
        if (chip != null) tabStrip.removeView(chip);
        if (p != null && p.legend) {
            Py.call(null, "soul_logout", id);
            Py.call(r -> updateService(), "lohk_logout", id);
        }
        else Py.call(r -> updateService(), "close_tab", id);
        if (firstTab() == null) newTab();
        saveTabs();
        if (id.equals(current)) selectTab(firstTab());
    }

    private void saveTabs() {
        List<String> ids = new ArrayList<>();
        for (Map.Entry<String, AccountPanel> e : panels.entrySet()) if (inMode(e.getValue())) ids.add(e.getKey());
        prefs.edit().putString(key("tabs"), android.text.TextUtils.join(",", ids)).apply();
    }

    @Override
    public org.json.JSONObject optsOf(String tab) {
        AccountPanel p = panels.get(tab);
        return p == null ? null : p.buildOpts();
    }

    @Override
    public void onStateChanged(AccountPanel p) {
        paintChip(p.tab);
        updateService();
    }

    private void updateService() {
        int online = 0, running = 0;
        for (AccountPanel p : panels.values()) {
            if ("online".equals(p.state) || "running".equals(p.state) || "logging_in".equals(p.state)) online++;
            if ("running".equals(p.state)) running++;
        }
        try { BotService.update(this, online, running); } catch (Exception ignored) {}
    }

    @Override
    public void onBackPressed() {
        moveTaskToBack(true);     // không thoát app, để các acc tiếp tục chạy
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req == VpnPanel.REQ_VPN && vpnPanel != null) {
            vpnPanel.onConsent(res == RESULT_OK);
            return;
        }
        if (req == AccountPanel.REQ_SOUL_IMPORT && res == RESULT_OK && data != null && data.getData() != null) {
            AccountPanel p = current == null ? null : panels.get(current);
            if (p != null) p.onSoulImportPicked(data.getData());
        }
    }

    @Override
    protected void onDestroy() {
        ui.removeCallbacks(ticker);
        super.onDestroy();
    }
}
