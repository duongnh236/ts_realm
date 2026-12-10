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
    private String host = "45.77.41.161";
    private int port = 6613;
    private boolean polling, wantStart;

    VpnPanel(Activity a) {
        super(a);
        act = a;
        setOrientation(VERTICAL);
        Context c = a;
        int p = Ui.dp(c, 12);
        ScrollView sv = new ScrollView(c);
        LinearLayout body = new LinearLayout(c);
        body.setOrientation(VERTICAL);
        body.setPadding(p, p, p, p + Ui.dp(c, 96));
        sv.addView(body, new ScrollView.LayoutParams(-1, -2));
        addView(sv, new LayoutParams(-1, -1));

        LinearLayout card = Ui.card(c, "📡 Game thật · VPN (chỉ đọc)");
        card.addView(Ui.text(c, "Chơi bằng app TS Legend chính thức. App này bật một VPN chỉ bắt app game tới server "
                + "game và chuyển nguyên gói qua lại, đồng thời đọc gói để hiện nhân vật, trận đánh, võ tướng ra trận và "
                + "ghi file .pcap (khỏi cần PCAPdroid). Bước này KHÔNG gửi / sửa gói nào. Chỉ chạy được 1 VPN một lúc.",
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
        state = Ui.text(c, "", 13, Ui.TEXT);
        state.setPadding(0, Ui.dp(c, 8), 0, 0);
        card.addView(state);
        file = Ui.text(c, "", 11, Ui.DIM);
        card.addView(file);
        body.addView(card);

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

        Py.call(x -> {
            host = x.optString("host", host);
            port = x.optInt("port", port);
        }, "vpn_target");
        refreshButton();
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

    private void openGame() {
        Intent i = act.getPackageManager().getLaunchIntentForPackage(GameVpn.GAME_PKG);
        if (i == null) { toast("Chưa cài app game TS Legend (" + GameVpn.GAME_PKG + ")"); return; }
        if (!GameVpn.running) toast("Nhớ bật VPN trước khi vào game để bot đọc được gói");
        act.startActivity(i);
    }

    // ---------------------------------------------------------------- cập nhật (MainActivity gọi mỗi giây)
    void poll() {
        refreshButton();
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
                + (note.isEmpty() ? "" : "\n⚠ " + note) + (err.isEmpty() ? "" : "\n⚠ " + err));
        state.setTextColor(conn ? Ui.OK : Ui.WARN);
        file.setText("Ghi: " + x.optString("pcap") + "  (" + (x.optLong("pcap_size") / 1024) + " KB)");
        String name = x.optString("char");
        Object sc = x.opt("scene");
        JSONArray pos = x.optJSONArray("pos");
        who.setText((name.isEmpty() ? "(chưa thấy — đăng nhập trong game)" : name)
                + (sc == null || sc == JSONObject.NULL ? "" : "\nMap " + sc + (pos == null ? "" : " @(" + pos.optInt(0) + "," + pos.optInt(1) + ")"))
                + (x.isNull("gold") ? "" : "\nVàng " + x.optLong("gold")));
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
