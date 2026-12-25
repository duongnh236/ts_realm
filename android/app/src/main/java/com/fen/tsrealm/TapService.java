package com.fen.tsrealm;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.Context;
import android.content.Intent;
import android.graphics.Path;
import android.provider.Settings;
import android.util.DisplayMetrics;
import android.view.accessibility.AccessibilityEvent;

import java.util.Random;

/**
 * Trợ năng: chạm thật lên màn hình game (hộp thoại nói chuyện UICheck của TS Legend đóng khi chạm vào Image_Mask /
 * Image_BG -> game tự gửi C:014-006 "đi tiếp" như người bấm OK). Người dùng tự bật ở Cài đặt › Trợ năng.
 */
public class TapService extends AccessibilityService {
    private static volatile TapService self;
    private final Random rnd = new Random();

    @Override
    protected void onServiceConnected() {
        self = this;
    }

    @Override
    public void onDestroy() {
        if (self == this) self = null;
        super.onDestroy();
    }

    @Override
    public boolean onUnbind(Intent intent) {
        if (self == this) self = null;
        return super.onUnbind(intent);
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent e) {
        if (e.getEventType() != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED || e.getPackageName() == null) return;
        String p = e.getPackageName().toString();
        if (p.equals("com.android.systemui")) return;
        // bảng nổi của bot nằm trên game: chỉ tính khi mở hẳn app bot
        if (p.equals(getPackageName()) && !String.valueOf(e.getClassName()).endsWith("Activity")) return;
        front = p;
    }

    private static volatile String front = "";

    /** App đang mở phía trước là game (để bot không chạm nhầm vào app khác). */
    public static boolean gameFront() {
        TapService s = self;
        return s != null && (front.equals(GameVpn.GAME_PKG) || front.equals(GameVpn.pkg(s)));
    }

    @Override
    public void onInterrupt() {}

    /** Python / app gọi: đã bật Trợ năng cho TS Realm chưa. */
    public static boolean ready() {
        return self != null;
    }

    /**
     * Chạm 1 lần ở tỉ lệ (fx, fy) của màn hình (lệch ngẫu nhiên vài chục px, giữ 60–140ms như ngón tay).
     * Hộp thoại nói chuyện phủ lớp mặt nạ cả màn hình nên chạm vùng giữa-trái (ngoài bảng nổi của bot) là đóng.
     */
    public static boolean tap(float fx, float fy) {
        TapService s = self;
        if (s == null) return false;
        DisplayMetrics m = s.getResources().getDisplayMetrics();
        float x = m.widthPixels * fx + (s.rnd.nextFloat() - 0.5f) * m.widthPixels * 0.04f;
        float y = m.heightPixels * fy + (s.rnd.nextFloat() - 0.5f) * m.heightPixels * 0.04f;
        Path p = new Path();
        p.moveTo(x, y);
        p.lineTo(x + s.rnd.nextInt(3), y + s.rnd.nextInt(3));
        GestureDescription g = new GestureDescription.Builder()
                .addStroke(new GestureDescription.StrokeDescription(p, 0, 60 + s.rnd.nextInt(80)))
                .build();
        return s.dispatchGesture(g, null, null);
    }

    /** Cỡ màn hình thật (cả vùng tai thỏ / thanh điều hướng) — cùng hệ toạ độ với getRawX và dispatchGesture. */
    public static float ratio() {
        TapService s = self;
        if (s == null) return 2400f / 1080f;
        android.graphics.Point p = screen(s);
        return p.x / (float) p.y;
    }

    static android.graphics.Point screen(Context c) {
        android.graphics.Point p = new android.graphics.Point();
        ((android.view.WindowManager) c.getSystemService(Context.WINDOW_SERVICE)).getDefaultDisplay().getRealSize(p);
        return p;
    }

    /** Chạm đúng điểm (fx, fy) tỉ lệ màn hình thật: nút trong trận, vị trí ở realm/tap_fight.layout. */
    public static boolean tapAt(float fx, float fy) {
        TapService s = self;
        if (s == null) return false;
        android.graphics.Point m = screen(s);
        Path p = new Path();
        p.moveTo(m.x * fx, m.y * fy);
        if (GameOverlay.clearFor(m.x * fx, m.y * fy)) {
            new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(() -> press(s, p), 150);
            return true;
        }
        return press(s, p);
    }

    private static boolean press(TapService s, Path p) {
        return stroke(s, p, 80);
    }

    private static boolean stroke(TapService s, Path p, int ms) {
        return s.dispatchGesture(new GestureDescription.Builder()
                .addStroke(new GestureDescription.StrokeDescription(p, 0, ms)).build(), null, null);
    }

    /** Vuốt thẳng giữa 2 điểm (tỉ lệ màn hình thật): cuộn danh sách trong bảng của game (realm/tap_setup). */
    public static boolean swipe(float x1, float y1, float x2, float y2) {
        TapService s = self;
        if (s == null) return false;
        android.graphics.Point m = screen(s);
        Path p = new Path();
        p.moveTo(m.x * x1, m.y * y1);
        p.lineTo(m.x * x2, m.y * y2);
        if (GameOverlay.clearFor(m.x * x1, m.y * y1)) {
            new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(() -> stroke(s, p, 500), 150);
            return true;
        }
        return stroke(s, p, 500);
    }

    static void openSettings(Context c) {
        Intent i = new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        c.startActivity(i);
    }
}
