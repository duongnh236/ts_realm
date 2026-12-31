package com.fen.tsrealm;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.Typeface;
import android.net.VpnService;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.view.Gravity;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Màn chế độ "📡 Game thật (VPN)": chơi bằng app TS Legend chính thức, app mình đứng giữa đọc gói (bước 1: chỉ
 * đọc). Tách riêng khỏi bot (AccountPanel), dùng GameVpn + realm/vpn_tap.py.
 */
final class VpnPanel extends LinearLayout {
    static final int REQ_VPN = 7301;

    private final Activity act;
    private final TextView state, who, battle, pets, log, file;
    private final Button toggle;
    private Button float_;
    private final android.widget.CheckBox auto;
    private final android.widget.EditText autoDelay;
    private final TextView autoState;
    private final AccountPanel acc;                 // Lật ô · Hồn · Rule dùng kết nối của game (tab "VPN")
    private final ScrollView statusView;
    private final TextView tabStatus, tabTools;
    private final LinearLayout pageBar, statusPage;     // thanh 2 trang nằm trong trang đang mở để cuộn theo
    private String host = "45.77.41.161";
    private int port = 6613;
    private boolean polling, wantStart;

    VpnPanel(Activity a, AccountPanel tools) {
        super(a);
        act = a;
        acc = tools;
        setOrientation(VERTICAL);
        Context c = a;
        int p = Ui.dp(c, 12);
        // 2 trang: trạng thái + AUTO  |  Lật ô · Hồn · Rule (AccountPanel tab VPN)
        LinearLayout bar = Ui.row(c);
        bar.setPadding(p, Ui.dp(c, 8), p, Ui.dp(c, 4));
        tabStatus = pageChip(c, "📡 Trạng thái · AUTO");
        tabTools = pageChip(c, "🎰 Lật ô · Hồn · Rule");
        bar.addView(tabStatus);
        bar.addView(tabTools);
        pageBar = bar;
        android.widget.FrameLayout pages = new android.widget.FrameLayout(c);
        addView(pages, new LayoutParams(-1, 0, 1f));
        ScrollView sv = new ScrollView(c);
        statusView = sv;
        LinearLayout body = new LinearLayout(c);
        body.setOrientation(VERTICAL);
        body.setPadding(p, p, p, p + Ui.dp(c, 96));
        statusPage = new LinearLayout(c);
        statusPage.setOrientation(VERTICAL);
        statusPage.addView(bar, new LayoutParams(-1, -2));
        statusPage.addView(body, new LayoutParams(-1, -2));
        sv.addView(statusPage, new ScrollView.LayoutParams(-1, -2));
        pages.addView(sv, new android.widget.FrameLayout.LayoutParams(-1, -1));
        pages.addView(acc, new android.widget.FrameLayout.LayoutParams(-1, -1));
        tabStatus.setOnClickListener(v -> page(false));
        tabTools.setOnClickListener(v -> page(true));

        LinearLayout card = Ui.card(c, "📡 Game thật · VPN");
        card.addView(Ui.text(c, "Chơi bằng app TS Legend chính thức. App này bật một VPN chỉ bắt app game tới server "
                + "game và chuyển nguyên gói qua lại, đọc gói để hiện nhân vật, trận đánh, võ tướng và ghi file .pcap "
                + "(khỏi cần PCAPdroid). Lệnh của bot (AUTO, Lật ô, Hồn, ra trận) được chèn thêm vào kết nối của game. "
                + "Bật VPN TRƯỚC khi đăng nhập game để bot nhận đủ túi hồn / bảng Lò. Chỉ chạy được 1 VPN một lúc.",
                12, Ui.DIM));
        LinearLayout r = Ui.row(c);
        r.setPadding(0, Ui.dp(c, 8), 0, 0);
        toggle = Ui.button(c, "▶  Bật VPN", Ui.OK);
        toggle.setOnClickListener(v -> onToggle());
        Button game = Ui.button(c, "🎮  Mở game", Ui.ACCENT);
        game.setOnClickListener(v -> openGame());
        Button nf = Ui.button(c, "📄  File mới", Ui.OFF);
        nf.setOnClickListener(v -> Py.call(x -> toast(x.optBoolean("ok") ? "Ghi tiếp vào file mới" : x.optString("error")),
                "vpn_new_file"));
        r.addView(toggle);
        r.addView(game);
        r.addView(nf);
        card.addView(r);
        Button exp = Ui.button(c, "📤  Xuất log TS Legend (1 file .zip) ra Download/TSRealm", Ui.FIELD);
        exp.setOnClickListener(v -> exportLegend());
        LinearLayout.LayoutParams elp = new LinearLayout.LayoutParams(-1, -2);
        elp.topMargin = Ui.dp(c, 6);
        card.addView(exp, elp);
        LinearLayout r2 = Ui.row(c);
        r2.setPadding(0, Ui.dp(c, 6), 0, 0);
        float_ = Ui.button(c, "🫧  Bot nổi trên game", Ui.ACCENT);
        float_.setOnClickListener(v -> onFloat());
        r2.addView(float_);
        tapBtn = Ui.button(c, "👆  Trợ năng", Ui.OFF);
        tapBtn.setOnClickListener(v -> {
            if (TapService.ready()) toast("Đã bật Trợ năng: bot chạm OK hộp thoại game như ngón tay");
            else if (android.os.Build.VERSION.SDK_INT >= 33) {
                // Android 13+: app cài từ APK bị "cài đặt hạn chế" -> công tắc Trợ năng của TS Realm bị khoá (mờ),
                // phải cho phép ở Thông tin ứng dụng › ⋮ trước (máy 14/12: dịch vụ chưa bật, ACCESS_RESTRICTED_SETTINGS bị chặn)
                new android.app.AlertDialog.Builder(act)
                        .setTitle("Bật Trợ năng cho TS Realm")
                        .setMessage("1. Mở Thông tin ứng dụng › bấm ⋮ góc trên phải › \"Cho phép cài đặt bị hạn chế\" "
                                + "(không có dòng này thì bỏ qua).\n2. Mở Trợ năng › Ứng dụng đã tải xuống › TS Realm · bấm "
                                + "hộp thoại game › Bật.\n\nCông tắc ở bước 2 bị mờ / báo \"cài đặt bị hạn chế\" là chưa làm bước 1.")
                        .setPositiveButton("Trợ năng", (d, w) -> TapService.openSettings(act))
                        .setNeutralButton("Thông tin ứng dụng", (d, w) -> act.startActivity(
                                new android.content.Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                                        android.net.Uri.parse("package:" + act.getPackageName()))
                                        .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)))
                        .setNegativeButton("Huỷ", null)
                        .show();
            } else {
                toast("Mở Trợ năng › TS Realm · bấm hộp thoại game › Bật");
                TapService.openSettings(act);
            }
        });
        r2.addView(tapBtn);
        card.addView(r2);
        card.addView(Ui.text(c, "👆 Trợ năng (tuỳ chọn, fen tự bật 1 lần): hộp thoại nói chuyện của game vẫn hiện, bot chạm OK "
                + "như người thật (game tự gửi gói). Chưa bật thì bot giấu hộp thoại và tự đi tiếp.", 11, Ui.DIM));
        buildPkg(c, card);
        card.addView(Ui.text(c, "Đừng chuyển qua lại giữa app bot và game: game bị đưa xuống nền dễ rớt kết nối. "
                + "Bật 🫧 rồi ở yên trong game — cửa sổ nổi có trận, AUTO, Boss · Ải và log.", 11, Ui.DIM));
        state = Ui.text(c, "", 13, Ui.TEXT);
        state.setPadding(0, Ui.dp(c, 8), 0, 0);
        card.addView(state);
        file = Ui.text(c, "", 11, Ui.DIM);
        card.addView(file);
        body.addView(card);

        LinearLayout ca = Ui.card(c, "🧠 AUTO thông minh đánh hộ");
        ca.addView(Ui.text(c, "Bật: bot đánh mọi trận theo rule ở 🎰 › ⚔ Đội hình & Rule, lệnh đánh trong game không ăn. Tắt: bot không "
                + "ra lệnh đánh, auto của game hoặc fen tự đánh — Daily / phó bản / tháp thì bot chỉ dẫn đường, vào trận.",
                12, Ui.DIM));
        auto = Ui.check(c, "Bật AUTO thông minh (cùng 1 công tắc với ⚔ Đội hình & Rule và nút 🧠 ở cửa sổ nổi)", tools.smartOn());
        ca.addView(auto);
        LinearLayout dr = Ui.row(c);
        dr.addView(Ui.text(c, "Đợi người chơi (giây)", 13, Ui.TEXT), new LayoutParams(0, -2, 1f));
        autoDelay = Ui.number(c, "1.2", act.getSharedPreferences("vpn", Context.MODE_PRIVATE).getString("auto_delay", "1.2"));
        dr.addView(autoDelay, new LayoutParams(Ui.dp(c, 72), -2));
        ca.addView(dr);
        autoState = Ui.text(c, "", 12, Ui.DIM);
        ca.addView(autoState);
        auto.setOnCheckedChangeListener((b, on) -> {
            if (syncing) return;
            setAuto(on);
            toast(on ? "🧠 AUTO bật" : "AUTO tắt: dùng auto của game hoặc tự đánh");
        });
        acc.smartWatch = this::showAuto;
        autoDelay.setOnFocusChangeListener((v, f) -> { if (!f) pushDelay(); });
        body.addView(ca);

        LinearLayout c2 = Ui.card(c, "👤 Nhân vật");
        who = Ui.text(c, "—", 14, Ui.TEXT);
        c2.addView(who);
        body.addView(c2);

        LinearLayout c3 = Ui.card(c, "⚔ Trận đánh");
        battle = Ui.text(c, "Chưa vào trận", 13, Ui.TEXT);
        battle.setTypeface(Typeface.MONOSPACE);
        c3.addView(battle);
        body.addView(c3);

        LinearLayout c4 = Ui.card(c, "🐉 Võ tướng mang theo");
        pets = Ui.text(c, "—", 13, Ui.TEXT);
        c4.addView(pets);
        body.addView(c4);

        LinearLayout c5 = Ui.card(c, "📦 Gói gần nhất (⬆ game gửi · ⬇ server gửi)");
        log = Ui.text(c, "", 11, 0xFFC9CED6);
        log.setTypeface(Typeface.MONOSPACE);
        c5.addView(log);
        body.addView(c5);

        page(false);
        Py.call(x -> {}, "vpn_auto", String.valueOf(auto.isChecked()), autoDelay.getText().toString().trim());  // nhớ công tắc
        Py.call(x -> {
            host = x.optString("host", host);
            port = x.optInt("port", port);
        }, "vpn_target");
        refreshButton();
    }

    private TextView pageChip(Context c, String label) {
        TextView t = Ui.text(c, label, 14, Ui.TEXT);
        t.setGravity(Gravity.CENTER);
        t.setPadding(Ui.dp(c, 12), Ui.dp(c, 7), Ui.dp(c, 12), Ui.dp(c, 7));
        LayoutParams lp = new LayoutParams(0, -2, 1f);
        lp.rightMargin = Ui.dp(c, 6);
        t.setLayoutParams(lp);
        return t;
    }

    private boolean onTools, syncing;
    private long autoAt;                            // vừa bấm công tắc AUTO: kết quả đọc trước đó đã cũ

    private void showAuto() {
        autoAt = System.currentTimeMillis();
        if (auto.isChecked() == acc.smartOn()) return;
        syncing = true;
        auto.setChecked(acc.smartOn());
        syncing = false;
    }

    void page(boolean tools) {
        onTools = tools;
        statusView.setVisibility(tools ? GONE : VISIBLE);
        acc.setVisibility(tools ? VISIBLE : GONE);
        if (tools) acc.hostTop(pageBar);
        else {
            if (pageBar.getParent() != statusPage) {
                ((android.view.ViewGroup) pageBar.getParent()).removeView(pageBar);
                statusPage.addView(pageBar, 0, new LayoutParams(-1, -2));
            }
            statusView.scrollTo(0, 0);
        }
        for (TextView t : new TextView[]{tabStatus, tabTools}) {
            boolean on = (t == tabTools) == tools;
            t.setBackground(Ui.round(getContext(), on ? Ui.ACCENT : Ui.FIELD, 16));
            t.setTextColor(on ? 0xFFFFFFFF : Ui.DIM);
        }
    }

    /** Nhật ký TS Legend (Phó bản / Boss / 2K / 📡) + 3 file legend_vpn_*.pcap mới nhất -> Download/TSRealm để gửi. */
    private void exportLegend() {
        java.io.File dir = act.getExternalFilesDir("captures");
        if (dir == null) dir = new java.io.File(act.getFilesDir(), "captures");
        Py.call(x -> {
            if (!x.optBoolean("ok")) { toast("Không xuất được: " + x.optString("error")); return; }
            new Thread(() -> {
                String m = acc.saveToDownloads(x.optString("path"), x.optString("name"))
                        + " (nhật ký + " + x.optInt("pcaps") + " pcap)";
                post(() -> Toast.makeText(getContext(), m, Toast.LENGTH_LONG).show());
            }, "legend-export").start();
        }, "legend_export", "all", dir.getAbsolutePath());
    }

    /** Nút 🧠 ở cửa sổ nổi + ô ở trang này: đổi công tắc chung. */
    void setAuto(boolean on) {
        autoAt = System.currentTimeMillis();
        acc.setSmart(on, true);
    }

    private void pushDelay() {
        String d = autoDelay.getText().toString().trim();
        act.getSharedPreferences("vpn", Context.MODE_PRIVATE).edit().putString("auto_delay", d).apply();
        Py.call(x -> {}, "vpn_auto", String.valueOf(acc.smartOn()), d);
    }

    private void toast(String s) {
        Toast.makeText(getContext(), s, Toast.LENGTH_SHORT).show();
    }

    private void refreshButton() {
        boolean on = GameVpn.running;
        toggle.setText(on ? "■  Tắt VPN" : "▶  Bật VPN");
        toggle.setBackground(Ui.round(getContext(), on ? Ui.BAD : Ui.OK, 10));
    }

    private void onToggle() {
        if (GameVpn.running) {
            GameVpn.stop(act);
            postDelayed(this::refreshButton, 500);
            return;
        }
        Intent consent = VpnService.prepare(act);      // lần đầu: Android hỏi cho phép VPN (fen tự bấm OK)
        if (consent != null) {
            wantStart = true;
            act.startActivityForResult(consent, REQ_VPN);
        } else {
            begin();
        }
    }

    /** MainActivity gọi khi người dùng trả lời hộp thoại cho phép VPN. */
    void onConsent(boolean ok) {
        if (ok && wantStart) begin();
        else if (!ok) toast("Chưa cho phép VPN");
        wantStart = false;
    }

    private void begin() {
        GameVpn.start(act, host, port);
        state.setText("Đang bật VPN…");
        postDelayed(this::refreshButton, 800);
    }

    private void onFloat() {
        if (GameOverlay.shown()) { GameOverlay.hide(); refreshFloat(); return; }
        if (!GameOverlay.allowed(act)) {
            toast("Bật \"Hiển thị trên ứng dụng khác\" cho TS Realm rồi quay lại bấm 🫧");
            GameOverlay.askPermission(act);
            return;
        }
        GameOverlay.show(act);
        refreshFloat();
    }

    private Button tapBtn;

    private void refreshFloat() {
        if (float_ != null) float_.setText(GameOverlay.shown() ? "🫧  Tắt bot nổi" : "🫧  Bot nổi trên game");
        if (tapBtn != null) tapBtn.setText(TapService.ready() ? "👆  Trợ năng: bật" : "👆  Bật Trợ năng");
    }

    // ---------------------------------------------------------------- chọn app game (bản chính thức / bản clone)
    private EditText pkgField;
    private Flow pkgChips;

    private void buildPkg(Context c, LinearLayout card) {
        LinearLayout r = Ui.row(c);
        r.setGravity(android.view.Gravity.CENTER_VERTICAL);
        r.setPadding(0, Ui.dp(c, 10), 0, 0);
        r.addView(Ui.text(c, "🎮 Bundle ID game", 13, Ui.TEXT), new LayoutParams(0, -2, 1f));
        TextView def = Ui.text(c, "↺ Bản gốc", 12, Ui.ACCENT);
        def.setPadding(Ui.dp(c, 8), Ui.dp(c, 4), Ui.dp(c, 8), Ui.dp(c, 4));
        def.setOnClickListener(v -> setPkg(GameVpn.GAME_PKG));
        r.addView(def);
        card.addView(r);
        pkgField = Ui.field(c, GameVpn.GAME_PKG, false);
        pkgField.setText(GameVpn.pkg(act));
        pkgField.setSingleLine(true);
        pkgField.setOnFocusChangeListener((v, f) -> { if (!f) setPkg(pkgField.getText().toString()); });
        pkgField.setOnEditorActionListener((v, a, e) -> { setPkg(pkgField.getText().toString()); return false; });
        card.addView(pkgField);
        pkgChips = new Flow(c, Ui.dp(c, 6));
        pkgChips.setPadding(0, Ui.dp(c, 6), 0, 0);
        card.addView(pkgChips);
        card.addView(Ui.text(c, "Game clone (bundle ID khác) thì điền vào đây hoặc bấm chip app tìm thấy trên máy. "
                + "Đổi xong tắt VPN bật lại cho ăn.", 11, Ui.DIM));
        findGames(c);
    }

    private void setPkg(String p) {
        p = p == null ? "" : p.trim();
        if (p.isEmpty()) p = GameVpn.GAME_PKG;
        String old = GameVpn.pkg(act);
        act.getSharedPreferences("vpn", Context.MODE_PRIVATE).edit().putString("game_pkg", p).apply();
        if (!p.equals(pkgField.getText().toString())) pkgField.setText(p);
        if (!p.equals(old)) {
            boolean has = act.getPackageManager().getLaunchIntentForPackage(p) != null;
            toast((has ? "Game: " : "⚠ Chưa thấy app ") + p + (GameVpn.running ? " — tắt VPN bật lại cho ăn" : ""));
        }
        findGames(act);
    }

    /** Liệt kê app trên máy có vẻ là TS Legend (bản gốc + clone) để bấm chọn nhanh. */
    private void findGames(Context c) {
        if (pkgChips == null) return;
        pkgChips.removeAllViews();
        android.content.pm.PackageManager pm = act.getPackageManager();
        Intent q = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER);
        String cur = GameVpn.pkg(act);
        java.util.LinkedHashMap<String, String> found = new java.util.LinkedHashMap<>();
        try {
            for (android.content.pm.ResolveInfo ri : pm.queryIntentActivities(q, 0)) {
                String p = ri.activityInfo.packageName;
                String lb = String.valueOf(ri.loadLabel(pm));
                String l = (p + " " + lb).toLowerCase(java.util.Locale.ROOT);
                if (p.equals(act.getPackageName())) continue;
                if (l.contains("chinesegamer") || l.contains("tsm") || l.contains("legend") || l.contains("ts ")
                        || l.contains("thiên sứ") || l.contains("clone") || l.contains("dual") || p.equals(cur))
                    found.put(p, lb);
            }
        } catch (Exception ignored) {}
        for (java.util.Map.Entry<String, String> e : found.entrySet()) {
            boolean sel = e.getKey().equals(cur);
            TextView t = Ui.text(c, (sel ? "✓ " : "") + e.getValue() + " · " + e.getKey(), 11, sel ? 0xFFFFFFFF : Ui.ACCENT);
            int pd = Ui.dp(c, 6);
            t.setPadding(pd * 2, pd / 2 + 2, pd * 2, pd / 2 + 2);
            t.setBackground(Ui.round(c, sel ? Ui.ACCENT : (Ui.ACCENT & 0x00FFFFFF) | 0x22000000, 99));
            t.setOnClickListener(v -> setPkg(e.getKey()));
            pkgChips.addView(t);
        }
    }

    private void openGame() {
        String pk = GameVpn.pkg(act);
        Intent i = act.getPackageManager().getLaunchIntentForPackage(pk);
        if (i == null) { toast("Không mở được app " + pk + " — kiểm tra lại Bundle ID"); return; }
        if (!GameVpn.running) toast("Nhớ bật VPN trước khi vào game để bot đọc được gói");
        if (GameOverlay.allowed(act)) GameOverlay.show(act);      // vào game là có bot nổi luôn
        act.startActivity(i);
    }

    // ---------------------------------------------------------------- cập nhật (MainActivity gọi mỗi giây)
    void poll() {
        refreshButton();
        refreshFloat();
        acc.poll();
        if (polling) return;
        polling = true;
        Py.call(this::apply, "vpn_status");
    }

    private void apply(JSONObject x) {
        polling = false;
        String err = GameVpn.lastError, note = GameVpn.appNote;
        if (!x.optBoolean("running")) {
            state.setText("⚪ VPN đang tắt" + (err.isEmpty() ? "" : "\n⚠ " + err)
                    + "\nCách dùng: ▶ Bật VPN → 🎮 Mở game → đăng nhập trong game như bình thường.");
            state.setTextColor(err.isEmpty() ? Ui.DIM : Ui.WARN);
            String lp = x.optString("last_pcap");
            file.setText(lp.isEmpty() ? "" : "File lần trước: " + lp);
            return;
        }
        boolean conn = x.optBoolean("connected");
        JSONObject by = x.optJSONObject("bytes"), fr = x.optJSONObject("frames");
        state.setText((conn ? "🟢 Game đang nối server " : "🟡 VPN bật, đợi game nối server ")
                + x.optString("host") + ":" + x.optInt("port")
                + "\n⬆ " + kb(by, "C") + "  ⬇ " + kb(by, "S") + "  ·  " + (fr == null ? 0 : fr.optInt("C") + fr.optInt("S")) + " gói"
                + (x.optInt("errors") > 0 ? "  ·  " + x.optInt("errors") + " lỗi đọc" : "")
                + (x.optBoolean("read_only") ? "\n🔒 Game bản mới khoá gói tin: AUTO đánh trận dùng 👆 Trợ năng qua phím tắt skill trong game, mục khác chỉ xem" : "")
                + (note.isEmpty() ? "" : "\n⚠ " + note) + (err.isEmpty() ? "" : "\n⚠ " + err));
        state.setTextColor(conn ? Ui.OK : Ui.WARN);
        file.setText("Ghi: " + x.optString("pcap") + "  (" + (x.optLong("pcap_size") / 1024) + " KB)");
        String name = x.optString("char");
        Object sc = x.opt("scene");
        JSONArray pos = x.optJSONArray("pos");
        who.setText((name.isEmpty() ? "(chưa thấy — đăng nhập trong game)" : name)
                + (sc == null || sc == JSONObject.NULL ? "" : "\nMap " + sc + (pos == null ? "" : " @(" + pos.optInt(0) + "," + pos.optInt(1) + ")"))
                + (x.isNull("gold") ? "" : "\nVàng " + x.optLong("gold")));
        JSONObject au = x.optJSONObject("auto");
        if (au != null) {
            if (au.optBoolean("on") != acc.smartOn() && System.currentTimeMillis() - autoAt > 3000)
                Py.call(y -> {}, "vpn_auto", String.valueOf(acc.smartOn()), "");      // Python lệch công tắc: đẩy lại
            autoState.setText((au.optBoolean("on") ? "● Đang bật" : "○ Tắt") + "  ·  bot đã đánh " + au.optInt("turns")
                    + " lượt, nhường " + au.optInt("skipped") + " lượt  ·  " + x.optInt("bot_frames") + " gói bot đã gửi");
        }
        showBattle(x.optJSONObject("battle"));
        showPets(x.optJSONArray("pets"));
        JSONArray ls = x.optJSONArray("lines");
        StringBuilder sb = new StringBuilder();
        if (ls != null) for (int i = ls.length() - 1; i >= Math.max(0, ls.length() - 40); i--) sb.append(ls.optString(i)).append('\n');
        log.setText(sb.toString().trim());
    }

    private static String kb(JSONObject o, String k) {
        long v = o == null ? 0 : o.optLong(k);
        return v < 1024 ? v + " B" : (v / 1024) + " KB";
    }

    private void showBattle(JSONObject b) {
        if (b == null) { battle.setText("Chưa vào trận"); return; }
        JSONArray us = b.optJSONArray("units");
        SpannableStringBuilder sb = new SpannableStringBuilder();
        sb.append(b.optBoolean("on") ? "● Đang đánh · lượt " + b.optInt("turns") : "Trận vừa xong")
                .append("  ·  đã đánh ").append(String.valueOf(b.optInt("battles"))).append(" trận\n");
        String side = "";
        if (us != null) for (int i = 0; i < us.length(); i++) {
            JSONObject u = us.optJSONObject(i);
            String s = u.optString("side");
            if (!s.equals(side)) {
                side = s;
                int a = sb.length();
                sb.append("mine".equals(s) ? "— Phe mình\n" : "ally".equals(s) ? "— Đồng đội\n" : "— Địch\n");
                sb.setSpan(new ForegroundColorSpan(Ui.DIM), a, sb.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            }
            int hp = u.optInt("hp"), mx = Math.max(1, u.optInt("maxhp"));
            int pct = hp * 100 / mx;
            int a = sb.length();
            sb.append(bar(pct)).append(' ');
            sb.setSpan(new ForegroundColorSpan(hp <= 0 ? Ui.OFF : pct < 35 ? Ui.BAD : pct < 70 ? Ui.WARN : Ui.OK), a,
                    sb.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            sb.append(u.optBoolean("main") ? "👤 " : "").append(u.optString("name"))
                    .append("  ").append(String.valueOf(hp)).append("/").append(String.valueOf(mx))
                    .append("  SP ").append(String.valueOf(u.optInt("sp")));
            JSONArray fl = u.optJSONArray("flags");
            if (fl != null && fl.length() > 0) {
                int f0 = sb.length();
                sb.append(" ");
                for (int k = 0; k < fl.length(); k++) sb.append(' ').append(flagName(fl.optString(k)));
                sb.setSpan(new ForegroundColorSpan(0xFFB98CFF), f0, sb.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            }
            sb.append('\n');
        }
        battle.setText(sb);
    }

    private static String flagName(String f) {
        switch (f) {
            case "seal": return "khống chế";
            case "faint": return "choáng";
            case "vary": return "biến hình";
            case "spec": return "hiệu ứng";
            default: return f;
        }
    }

    private static String bar(int pct) {
        int n = Math.max(0, Math.min(10, (pct + 5) / 10));
        StringBuilder s = new StringBuilder();
        for (int i = 0; i < 10; i++) s.append(i < n ? '█' : '░');
        return s.toString();
    }

    private void showPets(JSONArray ps) {
        if (ps == null || ps.length() == 0) { pets.setText("—"); return; }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < ps.length(); i++) {
            JSONObject p = ps.optJSONObject(i);
            sb.append(p.optInt("order", -1) == 0 ? "⭐ " : p.optBoolean("fight") ? "⚔ " : "💤 ")
                    .append(p.optString("name")).append("  cấp ").append(p.optInt("lv"))
                    .append(p.optBoolean("fight") ? "  · ra trận" : "  · nghỉ").append('\n');
        }
        pets.setText(sb.toString().trim());
    }
}
