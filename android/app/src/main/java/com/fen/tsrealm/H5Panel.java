package com.fen.tsrealm;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Typeface;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

/** Mục "🎮 Game H5" (TS Legend): mở game H5 trong app + bot phó bản đơn / đội. */
final class H5Panel {
    static final int REQ_PAK = 4711;
    private static final String[] QUALITY = {"low", "mid", "high"};
    private static final String[] QUALITY_NAMES = {"Thấp (nhẹ máy)", "Vừa", "Cao"};

    private final Context c;
    private final SharedPreferences prefs;
    private TextView pakLine, gameLine, botLine, logView;
    private CheckBox cSolo, cTeam, cSweep, cAutoFight;
    private final CheckBox[] solo = new CheckBox[H5Bot.SOLO_NAMES.length];
    private final CheckBox[] team = new CheckBox[H5Bot.TEAM_NAMES.length];
    private Spinner quality, teamMode;
    private EditText buyMax, teamMin;
    private Button btnGo;
    private H5FightUi fight;

    interface Creds { String[] get(); }
    private final Creds creds;

    H5Panel(Context c, Creds creds) {
        this.c = c;
        this.creds = creds;
        prefs = c.getSharedPreferences("h5", Context.MODE_PRIVATE);
    }

    void build(LinearLayout sec) {
        // ----- game
        LinearLayout g = Ui.card(c, "🎮 Game TS Legend bản H5 (chạy trong app)");
        g.addView(Ui.text(c, "Game chạy ngay trong app, bot điều khiển trực tiếp trong game. Cần file offline_core.pak "
                + "(gói game H5, ~70 MB) — nhập 1 lần. Hình ảnh còn thiếu sẽ tự tải khi cần.", 12, Ui.DIM));
        pakLine = Ui.text(c, "", 13, Ui.TEXT);
        pakLine.setPadding(0, Ui.dp(c, 6), 0, 0);
        g.addView(pakLine);
        gameLine = Ui.text(c, "", 13, Ui.DIM);
        g.addView(gameLine);
        g.addView(label("Chất lượng hình"));
        quality = new Spinner(c);
        quality.setBackground(Ui.round(c, Ui.FIELD, 8));
        quality.setAdapter(new ArrayAdapter<>(c, android.R.layout.simple_spinner_dropdown_item, QUALITY_NAMES));
        quality.setSelection(Math.max(0, java.util.Arrays.asList(QUALITY).indexOf(prefs.getString("q", "low"))));
        g.addView(quality, new LinearLayout.LayoutParams(-1, Ui.dp(c, 44)));
        LinearLayout r = Ui.row(c);
        Button imp = Ui.button(c, "📂 Nhập file pak", Ui.FIELD);
        imp.setOnClickListener(v -> pickPak());
        Button open = Ui.button(c, "🎮 Mở game", Ui.ACCENT);
        open.setOnClickListener(v -> openGame());
        Button off = Ui.button(c, "⏹ Tắt game", Ui.BAD);
        off.setOnClickListener(v -> {
            H5Bot.stop();
            H5Game gm = H5Game.peek();
            if (gm != null) gm.stop();
            refresh();
        });
        r.addView(imp);
        r.addView(open);
        r.addView(off);
        g.addView(r);
        LinearLayout r3 = Ui.row(c);
        Button auto = Ui.button(c, "🔑 Đăng nhập game bằng tài khoản TS Legend đã lưu trong app", Ui.FIELD);
        auto.setTextSize(13);
        auto.setOnClickListener(v -> autoLogin());
        r3.addView(auto);
        g.addView(r3);
        sec.addView(g);

        // ----- phó bản
        LinearLayout d = Ui.card(c, "🏰 Phó bản (bot trong game H5)");
        d.addView(Ui.text(c, "Tick loại nào thì chạy loại đó; tick cả hai thì chạy hết. Bot tự chọn bản hợp cấp, "
                + "bật tự đi + tự đánh của game, tự qua thoại, nhận thưởng rồi ra. Để màn game mở (đừng tắt màn hình) "
                + "trong lúc bot chạy.", 12, Ui.DIM));
        cSolo = Ui.check(c, "Phó bản đơn", prefs.getBoolean("solo", true));
        d.addView(cSolo);
        LinearLayout soloBox = sub();
        for (int i = 0; i < solo.length; i++) {
            solo[i] = Ui.check(c, H5Bot.SOLO_NAMES[i], prefs.getBoolean("s" + i, true));
            soloBox.addView(solo[i]);
        }
        cSweep = Ui.check(c, "Quét nhanh khi được (đã qua 1 lần)", prefs.getBoolean("sweep", false));
        soloBox.addView(cSweep);
        d.addView(soloBox);
        bind(cSolo, soloBox);

        cTeam = Ui.check(c, "Phó bản đội", prefs.getBoolean("team", true));
        d.addView(cTeam);
        LinearLayout teamBox = sub();
        for (int i = 0; i < team.length; i++) {
            team[i] = Ui.check(c, H5Bot.TEAM_NAMES[i], prefs.getBoolean("t" + i, true));
            teamBox.addView(team[i]);
        }
        teamBox.addView(label("Cách vào phó bản đội"));
        teamMode = new Spinner(c);
        teamMode.setBackground(Ui.round(c, Ui.FIELD, 8));
        teamMode.setAdapter(new ArrayAdapter<>(c, android.R.layout.simple_spinner_dropdown_item,
                new String[]{"Tự tạo phòng (làm chủ phòng)", "Ghép đội nhanh"}));
        teamMode.setSelection("join".equals(prefs.getString("tmode", "create")) ? 1 : 0);
        teamBox.addView(teamMode, new LinearLayout.LayoutParams(-1, Ui.dp(c, 44)));
        teamBox.addView(label("Chủ phòng: bắt đầu khi đủ số người (1 = đi một mình)"));
        teamMin = Ui.number(c, "1", prefs.getString("tmin", "1"));
        teamBox.addView(teamMin);
        d.addView(teamBox);
        bind(cTeam, teamBox);

        d.addView(label("Tự mua thêm lượt khi hết (tối đa mỗi phó bản, 0 = không mua)"));
        buyMax = Ui.number(c, "0", prefs.getString("buy", "0"));
        d.addView(buyMax);
        cAutoFight = Ui.check(c, "Bật tự đánh của game trong phó bản", prefs.getBoolean("af", true));
        d.addView(cAutoFight);
        botLine = Ui.text(c, "", 13, Ui.TEXT);
        botLine.setTypeface(Typeface.DEFAULT_BOLD);
        botLine.setPadding(0, Ui.dp(c, 6), 0, 0);
        d.addView(botLine);
        LinearLayout r2 = Ui.row(c);
        btnGo = Ui.button(c, "▶ Chạy phó bản", Ui.OK);
        btnGo.setOnClickListener(v -> toggleBot());
        r2.addView(btnGo);
        d.addView(r2);
        sec.addView(d);

        fight = new H5FightUi(c, prefs);
        fight.build(sec);

        // ----- nhật ký
        LinearLayout lg = Ui.card(c, "📜 Nhật ký game H5");
        logView = Ui.text(c, "", 12, Ui.DIM);
        logView.setTextIsSelectable(true);
        lg.addView(logView);
        sec.addView(lg);
        refresh();
    }

    private TextView label(String s) {
        TextView t = Ui.text(c, s, 13, Ui.DIM);
        t.setPadding(0, Ui.dp(c, 6), 0, Ui.dp(c, 4));
        return t;
    }

    private LinearLayout sub() {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setPadding(Ui.dp(c, 24), 0, 0, Ui.dp(c, 4));
        return l;
    }

    private static void bind(CheckBox cb, LinearLayout box) {
        box.setVisibility(cb.isChecked() ? android.view.View.VISIBLE : android.view.View.GONE);
        cb.setOnCheckedChangeListener((b, on) -> box.setVisibility(on ? android.view.View.VISIBLE : android.view.View.GONE));
    }

    private void toast(String s) { Toast.makeText(c, s, Toast.LENGTH_LONG).show(); }

    // ------------------------------------------------------------ hành động
    private void pickPak() {
        if (!(c instanceof Activity)) return;
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        ((Activity) c).startActivityForResult(i, REQ_PAK);
    }

    /** MainActivity chuyển kết quả chọn file về đây. */
    static void onPicked(Activity a, android.net.Uri uri) {
        Toast.makeText(a, "Đang chép file pak…", Toast.LENGTH_SHORT).show();
        new Thread(() -> {
            String err = H5Game.get(a).importPak(uri);
            a.runOnUiThread(() -> Toast.makeText(a, err == null ? "✅ Đã nhập file game H5" : "❌ " + err,
                    Toast.LENGTH_LONG).show());
        }).start();
    }

    private void save() {
        SharedPreferences.Editor e = prefs.edit();
        e.putString("q", QUALITY[quality.getSelectedItemPosition()]);
        e.putBoolean("solo", cSolo.isChecked()).putBoolean("team", cTeam.isChecked())
                .putBoolean("sweep", cSweep.isChecked()).putBoolean("af", cAutoFight.isChecked());
        for (int i = 0; i < solo.length; i++) e.putBoolean("s" + i, solo[i].isChecked());
        for (int i = 0; i < team.length; i++) e.putBoolean("t" + i, team[i].isChecked());
        e.putString("tmode", teamMode.getSelectedItemPosition() == 1 ? "join" : "create");
        e.putString("tmin", teamMin.getText().toString().trim());
        e.putString("buy", buyMax.getText().toString().trim());
        fight.save(e);
        e.apply();
    }

    private void openGame() {
        save();
        H5Game g = H5Game.get(c);
        if (g.pakFile() == null) { toast("Chưa có file offline_core.pak — bấm 📂 Nhập file pak trước"); return; }
        if (!g.running()) g.quality = QUALITY[quality.getSelectedItemPosition()];
        Intent i = new Intent(c, H5GameActivity.class);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        c.startActivity(i);
    }

    /** Chuỗi Lua an toàn cho mọi ký tự (\ddd từng byte UTF-8). */
    private static String luaStr(String s) {
        StringBuilder b = new StringBuilder("\"");
        for (byte x : s.getBytes(java.nio.charset.StandardCharsets.UTF_8)) b.append('\\').append(x & 0xFF);
        return b.append('"').toString();
    }

    private void autoLogin() {
        H5Game g = H5Game.peek();
        if (g == null || !g.running()) { toast("Bấm 🎮 Mở game trước, chờ hiện màn đăng nhập"); return; }
        String[] u = creds == null ? null : creds.get();
        if (u == null || u[0].isEmpty() || u[1].isEmpty()) {
            toast("Chưa có tài khoản + mật khẩu TS Legend lưu trong app (nhập ở màn Đăng nhập TS Legend, tick Nhớ mật khẩu)");
            return;
        }
        String lua = "if Network.loginFinished then return 'đã vào game' end "
                + "if Network.connecting then return 'đang kết nối' end "
                + "local s = Network.servers[1] "
                + "Network.loginKind = ELogin.AccPwd Network.account = " + luaStr(u[0]) + " Network.password = " + luaStr(u[1])
                + " Network.serverId = s.id Network.host = s.host Network.port = s.port Network.connectCode = 0 "
                + "Network.Connect() return 'ok'";
        g.lua(lua, r -> {
            g.log("🔑 Đăng nhập game bằng tài khoản " + u[0] + ": " + r);
            toast("ok".equals(r) ? "Đang đăng nhập " + u[0] + "…" : r);
        });
    }

    private static int num(EditText e, int def) {
        try { return Integer.parseInt(e.getText().toString().trim()); } catch (Exception x) { return def; }
    }

    JSONObject config() throws Exception {
        JSONObject o = new JSONObject();
        o.put("on", true);
        JSONArray list = new JSONArray();
        String mode = teamMode.getSelectedItemPosition() == 1 ? "join" : "create";
        if (cSolo.isChecked())
            for (int i = 0; i < solo.length; i++)
                if (solo[i].isChecked()) for (int id : H5Bot.SOLO_IDS[i]) list.put(new JSONObject().put("id", id));
        if (cTeam.isChecked())
            for (int i = 0; i < team.length; i++)
                if (team[i].isChecked()) for (int id : H5Bot.TEAM_IDS[i]) list.put(new JSONObject().put("id", id).put("mode", mode));
        o.put("list", list);
        o.put("buyMax", Math.max(0, num(buyMax, 0)));
        o.put("sweep", cSweep.isChecked());
        o.put("autoFight", cAutoFight.isChecked());
        o.put("teamMode", mode);
        o.put("teamMin", Math.max(1, num(teamMin, 1)));
        o.put("ai", fight.config());
        return o;
    }

    private void toggleBot() {
        if (H5Bot.running()) { H5Bot.stop(); refresh(); return; }
        save();
        try {
            JSONObject cfg = config();
            if (cfg.getJSONArray("list").length() == 0) { toast("Chưa chọn phó bản nào"); return; }
            H5Bot.start(c, cfg);
        } catch (Exception e) {
            toast(e.getMessage());
            return;
        }
        openGame();
        refresh();
    }

    /** Gọi mỗi giây khi mục đang hiện. */
    void refresh() {
        if (pakLine == null) return;
        H5Game g = H5Game.get(c);
        java.io.File pak = g.pakFile();
        pakLine.setText(pak == null ? "📦 Chưa có file offline_core.pak" : "📦 Đã có file game H5 (" + pak.length() / (1024 * 1024) + " MB)");
        pakLine.setTextColor(pak == null ? Ui.WARN : Ui.OK);
        gameLine.setText(!g.running() ? "Game: chưa mở"
                : "Game: đang chạy · " + (g.gameConnected() ? "đã nối máy chủ " + g.netInfo() : "chưa nối máy chủ"));
        botLine.setText(H5Bot.running() ? "🤖 Đang chạy: " + H5Bot.status() : "🤖 Bot phó bản: tắt"
                + (H5Bot.status().isEmpty() ? "" : " (" + H5Bot.status() + ")"));
        botLine.setTextColor(H5Bot.running() ? Ui.OK : Ui.DIM);
        btnGo.setText(H5Bot.running() ? "⏹ Dừng bot" : "▶ Chạy phó bản");
        btnGo.setBackground(Ui.round(c, H5Bot.running() ? Ui.BAD : Ui.OK, 10));
        StringBuilder sb = new StringBuilder();
        String[] l = g.recentLogs(40);
        for (int i = l.length - 1; i >= 0; i--) sb.append(l[i]).append('\n');
        logView.setText(sb.length() == 0 ? "(trống)" : sb.toString());
    }
}
