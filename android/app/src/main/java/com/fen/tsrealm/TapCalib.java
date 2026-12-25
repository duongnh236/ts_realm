package com.fen.tsrealm;

import android.content.Context;
import android.graphics.PixelFormat;
import android.graphics.Point;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * 📍 Chỉ nút: phủ 1 lớp trong suốt lên game, lần lượt nhờ người dùng chạm vào từng nút để nhớ vị trí (tỉ lệ màn hình).
 * Bước cần mở bảng skill / chọn đích thì bot chạm hộ (Trợ năng) đúng điểm vừa chỉ. Hết lượt giữa chừng thì đợi lượt sau
 * rồi mở lại đúng màn đang làm. Xong gửi tap_fight.calib_save.
 */
final class TapCalib {
    interface Done { void on(String msg); }

    /** Bước: tên điểm, câu nhờ, được bỏ qua, chạm hộ sau khi nhớ, màn (0 lệnh, 1 bảng skill, 2 chọn đích). */
    private static final class Step {
        final String key, ask;
        final boolean skip, forward;
        final int screen;

        Step(String key, String ask, boolean skip, boolean forward, int screen) {
            this.key = key; this.ask = ask; this.skip = skip; this.forward = forward; this.screen = screen;
        }
    }

    private static TapCalib inst;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Context c;
    private final Done done;
    private final WindowManager wm;
    private final LinearLayout root;
    private final TextView text, skip;
    private final WindowManager.LayoutParams lp;
    private final List<Step> steps = new ArrayList<>();
    private final JSONObject pts = new JSONObject();
    private int at = -1;
    private boolean busy = true, waiting = true;

    static void start(Context c, Done done) {
        if (inst != null) return;
        inst = new TapCalib(c, done);
    }

    private TapCalib(Context c, Done done) {
        this.c = c;
        this.done = done;
        wm = (WindowManager) c.getSystemService(Context.WINDOW_SERVICE);
        root = new LinearLayout(c);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setGravity(Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        root.setBackgroundColor(0x33000000);
        LinearLayout bar = Ui.row(c);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setBackground(Ui.round(c, 0xF2151719, 12));
        int p = Ui.dp(c, 8);
        bar.setPadding(p, p / 2, p, p / 2);
        text = Ui.text(c, "", 14, Ui.TEXT);
        bar.addView(text);
        skip = button("Không có ▸");
        skip.setOnClickListener(v -> { if (!busy) next(); });
        bar.addView(skip);
        TextView x = button("✕");
        x.setOnClickListener(v -> finish("Đã dừng 📍, chưa lưu"));
        bar.addView(x);
        root.addView(bar, new LinearLayout.LayoutParams(-2, -2));
        root.setOnTouchListener((v, e) -> {
            if (e.getActionMasked() == MotionEvent.ACTION_UP && !busy) touched(e.getRawX(), e.getRawY());
            return true;
        });
        lp = new WindowManager.LayoutParams(-1, -1,
                Build.VERSION.SDK_INT >= 26 ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                        : WindowManager.LayoutParams.TYPE_PHONE,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN, PixelFormat.TRANSLUCENT);
        wm.addView(root, lp);
        through(true);
        say("Tắt auto của game, vào 1 trận dễ rồi đợi tới lượt…");
        ui.post(this::watch);
    }

    private TextView button(String s) {
        TextView t = Ui.text(c, s, 14, Ui.TEXT);
        t.setPadding(Ui.dp(c, 10), Ui.dp(c, 6), Ui.dp(c, 10), Ui.dp(c, 6));
        t.setBackground(Ui.round(c, Ui.FIELD, 10));
        LinearLayout.LayoutParams l = new LinearLayout.LayoutParams(-2, -2);
        l.leftMargin = Ui.dp(c, 8);
        t.setLayoutParams(l);
        return t;
    }

    private void say(String s) {
        text.setText("📍 " + s);
        skip.setVisibility(!waiting && at >= 0 && at < steps.size() && steps.get(at).skip ? View.VISIBLE : View.GONE);
    }

    /** true: chạm đi xuyên xuống game (đang đợi lượt / bot chạm hộ). */
    private void through(boolean on) {
        lp.flags = on ? lp.flags | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                : lp.flags & ~WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;
        lp.alpha = on ? 0.7f : 1f;              // Android 12+: phủ đậm hơn 0.8 thì cú chạm xuyên bị chặn
        try { wm.updateViewLayout(root, lp); } catch (Exception ignored) {}
    }

    /** Mỗi giây hỏi bot: còn trong lượt không. */
    private void watch() {
        if (inst != this) return;
        Py.call(x -> {
            if (inst != this) return;
            if (!x.optBoolean("ok")) { finish("❌ " + x.optString("error")); return; }
            boolean turn = x.optBoolean("turn");
            if (turn && waiting) {
                if (steps.isEmpty() && !build(x)) { finish("❌ Trận này không đủ 2 con có tên riêng để chỉ, thử trận khác"); return; }
                waiting = false;
                ui.postDelayed(() -> reopen(), 800);              // đợi game hiện nút
            } else if (!turn && !waiting) {
                waiting = true;
                busy = true;
                through(true);
                say("Hết lượt, đợi lượt sau làm tiếp…");
            }
            ui.postDelayed(this::watch, 700);
        }, "calib_state");
    }

    private boolean build(JSONObject x) {
        JSONArray us = x.optJSONArray("units");
        if (us == null || us.length() < 2) return false;
        steps.add(new Step("attack", "Chạm nút ĐÁNH", false, false, 0));
        for (String[] k : new String[][]{{"hk", "SKILL"}, {"it", "ĐỒ / THUỐC"}}) {
            int n = Math.min(x.optInt(k[0]), 5);                    // đủ 2 điểm để suy ra cả hàng, phím cuối có thể khuất
            if (n < 2) continue;
            steps.add(new Step(k[0] + "1", "Chạm phím tắt " + k[1] + " ĐẦU TIÊN", true, false, 0));
            steps.add(new Step(k[0] + n, "Chạm phím tắt " + k[1] + " THỨ " + n + ", đếm từ trái", true, false, 0));
        }
        steps.add(new Step("skill", "Chạm nút ĐẶC KỸ (mở bảng skill)", false, true, 0));
        String[] el = {"Địa", "Thủy", "Hỏa", "Phong", "Tâm", null, "Quang", "Ám"};
        for (int i = 0; i < 8; i++)
            if (el[i] != null) steps.add(new Step("el" + (i + 1), "Chạm tab hệ " + el[i], true, false, 1));
        steps.add(new Step("many", "Chạm tab hệ có NHIỀU SKILL nhất", false, true, 1));
        for (int i = 1; i <= 8; i++)
            steps.add(new Step("slot" + i, "Chạm Ô SKILL thứ " + i, i > 1, false, 1));
        steps.add(new Step("prev", "Chạm nút TRANG TRƯỚC", true, false, 1));
        steps.add(new Step("next", "Chạm nút TRANG SAU", true, false, 1));
        steps.add(new Step("cancel", "Chạm nút HUỶ (bỏ chọn skill)", true, false, 2));
        for (int i = 0; i < 2; i++) {
            JSONArray u = us.optJSONArray(i);
            steps.add(new Step(u.optString(0), "Chạm giữa thân " + u.optString(1), false, false, 2));
        }
        at = 0;
        return true;
    }

    /** Lượt mới: game đã đóng bảng skill -> mở lại đúng màn của bước đang làm. */
    private void reopen() {
        if (inst != this || waiting) return;
        int s = steps.get(at).screen;
        if (s == 0) ask();
        else if (s == 1) press(new String[]{"skill", "many"}, this::ask);
        else press(new String[]{"attack"}, this::ask);
    }

    private void ask() {
        if (inst != this || waiting) return;
        busy = false;
        through(false);
        say((at + 1) + "/" + steps.size() + " · " + steps.get(at).ask);
    }

    private void touched(float x, float y) {
        Step s = steps.get(at);
        Point m = TapService.screen(c);
        try { pts.put(s.key, new JSONArray().put(x / m.x).put(y / m.y)); } catch (Exception e) { return; }
        if (s.forward) press(new String[]{s.key}, this::next);
        else next();
    }

    private void next() {
        busy = true;
        int from = steps.get(at).screen;
        if (++at >= steps.size()) { save(); return; }
        if (waiting) return;                                       // lượt sau reopen() làm tiếp
        if (from == 1 && steps.get(at).screen == 2) press(new String[]{"slot1"}, this::ask);
        else ask();
    }

    /** Bot chạm hộ các điểm đã chỉ (bỏ điểm chưa có), rồi chạy ``then``. */
    private void press(String[] keys, Runnable then) {
        busy = true;
        through(true);
        press(keys, 0, then);
    }

    private void press(String[] keys, int i, Runnable then) {
        if (inst != this || waiting) return;
        if (i >= keys.length) { then.run(); return; }
        JSONArray p = pts.optJSONArray(keys[i]);
        if (p == null) { press(keys, i + 1, then); return; }
        ui.postDelayed(() -> {
            if (inst != this || waiting) return;
            if (!TapService.gameFront()) { finish("❌ Game không ở phía trước: chuyển sang app khác rồi quay lại game, bấm 📍 lại"); return; }
            TapService.tapAt((float) p.optDouble(0), (float) p.optDouble(1));
            ui.postDelayed(() -> press(keys, i + 1, then), 700);
        }, 200);
    }

    private void save() {
        pts.remove("many");
        Point m = TapService.screen(c);
        Py.call(x -> finish(x.optBoolean("ok") ? "✅ Đã nhớ vị trí nút. Bật 🧠 AUTO là bot đánh" : "❌ " + x.optString("error")),
                "calib_save", pts.toString(), m.x, m.y);
    }

    private void finish(String msg) {
        if (inst != this) return;
        inst = null;
        try { wm.removeView(root); } catch (Exception ignored) {}
        done.on(msg);
    }
}
