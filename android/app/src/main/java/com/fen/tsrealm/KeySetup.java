package com.fen.tsrealm;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.Point;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.os.Build;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * 📍 Setup nút đánh: lớp trong suốt phủ cả màn hình, vẽ vòng tròn đúng chỗ bot sẽ chạm trong trận. Người dùng kéo vòng cho
 * khớp nút thật của game rồi Lưu (realm/tap_layout giữ theo cỡ màn hình). Lúc mở thì bot ngưng chạm.
 */
final class KeySetup extends View {
    private static KeySetup open;

    private static final class Mark {
        String key, name;
        float x, y;                                     // tỉ lệ theo màn hình thật
    }

    private final WindowManager wm;
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG), line = new Paint(Paint.ANTI_ALIAS_FLAG), text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final List<Mark> marks = new ArrayList<>();
    private float[] dots = new float[0];
    private final RectF[] btn = {new RectF(), new RectF(), new RectF()};
    private static final String[] BTN = {"✓ Lưu", "↺ Mặc định", "✕ Đóng"};
    private final float dp;
    private Mark held;
    private float lastX, lastY;
    private boolean asking;

    static boolean shown() {
        return open != null;
    }

    static void show(Context c) {
        if (open != null) return;
        KeySetup v = new KeySetup(c);
        int type = Build.VERSION.SDK_INT >= 26 ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY : WindowManager.LayoutParams.TYPE_PHONE;
        Point m = TapService.screen(c);
        WindowManager.LayoutParams l = new WindowManager.LayoutParams(m.x, m.y, type,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN, PixelFormat.TRANSLUCENT);
        l.gravity = Gravity.TOP | Gravity.START;
        if (Build.VERSION.SDK_INT >= 28) l.layoutInDisplayCutoutMode = Build.VERSION.SDK_INT >= 30
                ? WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS : WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        try {
            v.wm.addView(v, l);
            open = v;
            v.ask("open", "");
        } catch (Exception ignored) {}
    }

    private KeySetup(Context c) {
        super(c);
        wm = (WindowManager) c.getSystemService(Context.WINDOW_SERVICE);
        dp = c.getResources().getDisplayMetrics().density;
        line.setStyle(Paint.Style.STROKE);
        text.setTextAlign(Paint.Align.CENTER);
        text.setTypeface(Typeface.DEFAULT_BOLD);
    }

    private void close(String act, String body) {
        Py.call(null, "vpn_layout", act, body);
        try { wm.removeView(this); } catch (Exception ignored) {}
        if (open == this) open = null;
    }

    /** Hỏi Python vị trí các điểm (đang dùng, hoặc tính lại theo mốc đang kéo). */
    private void ask(String act, String body) {
        if (asking) return;
        asking = true;
        Py.call(x -> {
            asking = false;
            JSONArray h = x.optJSONArray("handles"), p = x.optJSONArray("points");
            if (h == null || p == null) return;
            if (held == null || marks.isEmpty()) {
                marks.clear();
                for (int i = 0; i < h.length(); i++) {
                    JSONArray a = h.optJSONArray(i);
                    Mark m = new Mark();
                    m.key = a.optString(0);
                    m.name = a.optString(1);
                    m.x = (float) a.optDouble(2);
                    m.y = (float) a.optDouble(3);
                    marks.add(m);
                }
            }
            float[] d = new float[p.length() * 2];
            for (int i = 0; i < p.length(); i++) {
                d[2 * i] = (float) p.optJSONArray(i).optDouble(0);
                d[2 * i + 1] = (float) p.optJSONArray(i).optDouble(1);
            }
            dots = d;
            invalidate();
        }, "vpn_layout", act, body);
    }

    private String body() {
        JSONObject o = new JSONObject();
        try {
            for (Mark m : marks) o.put(m.key, new JSONArray().put(m.x).put(m.y));
        } catch (Exception ignored) {}
        return o.toString();
    }

    @Override
    protected void onDraw(Canvas c) {
        int[] at = new int[2];
        getLocationOnScreen(at);                        // cửa sổ có thể bị đẩy vào vì tai thỏ: vẽ theo toạ độ màn hình thật
        Point s = TapService.screen(getContext());
        c.drawColor(0x66000000);
        c.save();
        c.translate(-at[0], -at[1]);
        fill.setColor(0xFFFFD54F);
        for (int i = 0; i + 1 < dots.length; i += 2) c.drawCircle(dots[i] * s.x, dots[i + 1] * s.y, 4 * dp, fill);
        for (Mark m : marks) {
            float x = m.x * s.x, y = m.y * s.y;
            line.setStrokeWidth((m == held ? 3 : 2) * dp);
            line.setColor(m == held ? 0xFFFF5252 : 0xFF69F0AE);
            c.drawCircle(x, y, 17 * dp, line);
            c.drawLine(x - 6 * dp, y, x + 6 * dp, y, line);
            c.drawLine(x, y - 6 * dp, x, y + 6 * dp, line);
            text.setTextSize(11 * dp);
            text.setColor(Color.WHITE);
            text.setShadowLayer(3 * dp, 0, 0, Color.BLACK);
            float tx = Math.max(24 * dp, Math.min(s.x - 24 * dp, x));
            c.drawText(m.name, tx, y + 30 * dp > s.y ? y - 21 * dp : y + 29 * dp, text);
        }
        float w = 104 * dp, h = 38 * dp, x0 = 24 * dp, y0 = s.y - h - 20 * dp;
        text.setTextSize(13 * dp);
        text.setTextAlign(Paint.Align.LEFT);
        c.drawText("Vào trận, tới lượt mình thì kéo vòng xanh cho khớp nút của game.", x0, y0 - 30 * dp, text);
        c.drawText("Chấm vàng là chỗ bot sẽ chạm. \"Hủy\" chỉ hiện sau khi chọn skill.", x0, y0 - 11 * dp, text);
        text.setTextAlign(Paint.Align.CENTER);
        for (int i = 0; i < 3; i++) {
            btn[i].set(x0 + i * (w + 8 * dp), y0, x0 + i * (w + 8 * dp) + w, y0 + h);
            fill.setColor(i == 0 ? 0xFF2E7D32 : 0xFF37474F);
            c.drawRoundRect(btn[i], 10 * dp, 10 * dp, fill);
            c.drawText(BTN[i], btn[i].centerX(), btn[i].centerY() + 5 * dp, text);
        }
        c.restore();
    }

    @Override
    public boolean onTouchEvent(MotionEvent e) {
        float x = e.getRawX(), y = e.getRawY();
        Point s = TapService.screen(getContext());
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                held = null;
                for (int i = 0; i < 3; i++) if (btn[i].contains(x, y)) {
                    press(i);
                    return true;
                }
                float near = 60 * dp;
                for (Mark m : marks) {
                    float d = (float) Math.hypot(m.x * s.x - x, m.y * s.y - y);
                    if (d < near) { near = d; held = m; }
                }
                lastX = x;
                lastY = y;
                invalidate();
                return true;
            case MotionEvent.ACTION_MOVE:
                if (held == null) return true;
                held.x = Math.max(0, Math.min(1, held.x + (x - lastX) / s.x));      // kéo tương đối: ngón tay không cần che nút
                held.y = Math.max(0, Math.min(1, held.y + (y - lastY) / s.y));
                lastX = x;
                lastY = y;
                ask("view", body());
                invalidate();
                return true;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                if (held != null) {
                    ask("view", body());
                    held = null;
                    invalidate();
                }
                return true;
        }
        return true;
    }

    private void press(int i) {
        if (i == 0 && !marks.isEmpty()) close("save", body());
        else if (i == 1) ask("view", "{}");
        else if (i == 2) close("close", "");
    }

    /** Máy này chưa setup lần nào thì tự hiện 1 lần lúc vào trận đầu tiên có AUTO; đóng mà không lưu thì lần mở app sau mới hỏi lại. */
    static void offer(Context c, JSONObject x) {
        JSONObject au = x.optJSONObject("auto");
        if (offered || open != null || x.optBoolean("layout_saved", true) || !x.optBoolean("tap_ready") || !x.optBoolean("read_only")
                || x.optJSONObject("battle") == null || au == null || !au.optBoolean("on") || !TapService.gameFront()) return;
        offered = true;
        show(c);
    }

    private static boolean offered;
}
